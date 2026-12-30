"""Opt-in resource policy and ONNX session adapter for the existing OCR."""

import ctypes
import logging
import os
import subprocess
import threading
from copy import copy
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from .device import DML_LOCK
from .hardware import MAX_WORKERS, auto_workers

log = logging.getLogger("racefinder.performance")
MIB = 2**20
PROVIDERS = {"cpu": "CPUExecutionProvider", "cuda": "CUDAExecutionProvider", "dml": "DmlExecutionProvider"}
STAGES = (("text_det", "infer"), ("text_rec", "session"), ("text_cls", "infer"))


@dataclass(frozen=True)
class ResourcePlan:
    device: str
    workers: int
    threads: int
    arena_mib: int = 0


def available_ram_mib():
    try:
        if os.name == "nt":
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                            ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                            ("other", ctypes.c_uint64 * 5)]

            memory = MemoryStatus()
            memory.length = ctypes.sizeof(memory)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
                return memory.available // MIB
        elif Path("/proc/meminfo").is_file():
            lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
            return next(int(line.split()[1]) // 1024 for line in lines if line.startswith("MemAvailable:"))
    except (OSError, ValueError, StopIteration):
        pass
    return None


def cuda_free_mib():
    # Match ORT's device 0 only when the physical adapter mapping is unambiguous.
    if os.environ.get("CUDA_VISIBLE_DEVICES", "0") != "0":
        return None
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True, timeout=3, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        only_gpu, = output.splitlines()
        return int(only_gpu.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def resource_plan(device, cores, ram_mib, vram_mib=None):
    arena = min(768, (vram_mib - 1024) // 3) if vram_mib is not None else 0
    if device == "cuda" and arena < 128:
        device = "cpu"
    workers = min(5, max(1, cores // 3)) if device != "cpu" else auto_workers("cpu", cores=cores)
    if ram_mib is not None:
        workers = min(workers, max(1, (ram_mib - 2048) // 1024))
    threads = min(2, max(1, cores // workers)) if device != "cpu" else max(1, cores // workers)
    return ResourcePlan(device, min(workers, MAX_WORKERS), threads, arena if device == "cuda" else 0)


def detect_plan(device):
    plan = resource_plan(device, os.cpu_count() or 2, available_ram_mib(),
                         cuda_free_mib() if device == "cuda" else None)
    if plan.device != device:
        log.warning("CUDA headroom could not be established. Using CPU for OCR.")
    return plan


def profile_enabled():
    return os.environ.get("RACEFINDER_PERFORMANCE_V2", "").strip() == "1"


def make_session(path, plan):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = plan.threads
    options.enable_mem_pattern = False
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    provider = PROVIDERS[plan.device]
    providers = [provider]
    if plan.device == "cuda":
        providers = [(provider, {"gpu_mem_limit": str(plan.arena_mib * MIB),
                                 "cudnn_conv_algo_search": "HEURISTIC"})]
    if plan.device != "cpu":
        providers.append(PROVIDERS["cpu"])
    session = ort.InferenceSession(path, options, providers=providers)
    if session.get_providers()[0] != provider:
        raise RuntimeError(f"ORT did not activate {provider}")
    session.disable_fallback()
    return session


def accelerator_error(error):
    message = str(error).casefold()
    return any(marker in message for marker in (
        "out of memory", "failed to allocate", "bfc_arena", "cuda failure", "cudnn failure",
        "cublas failure", "device removed", "device hung", "dxgi_error_device", "epfail",
    ))


class StageSession:
    """Keep admission and fallback scoped to the expensive model call."""

    def __init__(self, path, plan, *, strict=False):
        self.path = path
        self.plan = plan
        self.strict = strict
        self.lock = DML_LOCK if plan.device == "dml" else threading.Lock() if plan.device == "cuda" else None
        self.session = make_session(path, plan)
        self.input_name = self.session.get_inputs()[0].name
        self.output_names = [output.name for output in self.session.get_outputs()]

    def _infer(self, array):
        if self.session is None:
            self.session = make_session(self.path, self.plan)
        return self.session.run(self.output_names, {self.input_name: array})

    def __call__(self, array):
        if self.lock is None:
            return self._infer(array)
        with self.lock:
            try:
                return self._infer(array)
            except Exception as error:
                if self.strict or self.plan.device == "cpu" or not accelerator_error(error):
                    raise
                log.warning("OCR accelerator failed for %s. Retrying this model on CPU.", Path(self.path).name)
            # Drop the failing session before allocating the CPU replacement.
            self.session = None
            self.plan = ResourcePlan("cpu", self.plan.workers, self.plan.threads)
            return self._infer(array)


def open_ocr(plan, *, strict=False, session_type=StageSession, lut=False):
    from rapidocr_onnxruntime import RapidOCR

    if version("rapidocr-onnxruntime") != "1.4.4":
        if strict:
            raise RuntimeError("The performance profile requires RapidOCR 1.4.4")
        log.warning("Using the original OCR configuration for this RapidOCR version.")
        return RapidOCR()
    from rapidocr_onnxruntime.main import DEFAULT_CFG_PATH
    from rapidocr_onnxruntime.utils import read_yaml, update_model_path

    # Use upstream construction for preprocessing, CTC metadata and model paths.
    # Build bootstrap sessions on CPU so no uncapped CUDA arena is ever created.
    config = update_model_path(read_yaml(DEFAULT_CFG_PATH))
    ocr = RapidOCR(intra_op_num_threads=plan.threads)
    for (component, attr), section in zip(STAGES, ("Det", "Rec", "Cls"), strict=True):
        stage = getattr(ocr, component)
        path = config[section]["model_path"]
        try:
            setattr(stage, attr, session_type(path, plan, strict=strict))
        except Exception:
            if strict or plan.device == "cpu":
                raise
            log.warning("OCR accelerator could not open %s. Keeping its CPU session.", Path(path).name)
    ocr.rf_detection_shortcut = True
    if lut:
        ocr.rf_input_table = detector_table(ocr.text_det)
    return ocr


def detector_table(detector):
    import numpy as np

    # Derive all possible values using the upstream arithmetic, including its rounding.
    rgb = np.broadcast_to(np.arange(256, dtype=np.uint8)[:, None, None], (256, 1, 3))
    return detector.get_preprocess(0).normalize(rgb).astype(np.float32)


def fast_preprocess(preprocess, image, table):
    import cv2
    import numpy as np

    resized = preprocess.resize(image)
    if resized is None:
        return None
    return np.ascontiguousarray(cv2.LUT(resized, table).transpose(2, 0, 1)[None])


def local_detector(ocr):
    # RapidOCR 1.4.4 stores preprocessing state on TextDetector per invocation.
    # Share the model and postprocessor while keeping that mutable state local.
    local = copy(ocr)
    local.text_det = copy(ocr.text_det)
    if (table := getattr(ocr, "rf_input_table", None)) is not None:
        factory = local.text_det.get_preprocess

        def make_preprocess(max_side):
            preprocess = factory(max_side)
            return lambda image: fast_preprocess(preprocess, image, table)

        local.text_det.get_preprocess = make_preprocess
    return local


def detect_boxes(ocr, image):
    """Run RapidOCR's detection-only path, without its discarded perspective crops."""
    ocr = local_detector(ocr)
    image = ocr.load_img(image)
    height, width = image.shape[:2]
    image, ratio_h, ratio_w = ocr.preprocess(image)
    image, operations = ocr.maybe_add_letterbox(
        image, {"preprocess": {"ratio_h": ratio_h, "ratio_w": ratio_w}}
    )
    boxes, _ = ocr.auto_text_det(image)
    if boxes is None:
        return []
    return ocr._get_origin_points(boxes, operations, height, width).tolist()
