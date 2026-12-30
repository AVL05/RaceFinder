from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from app import performance
from app.bibs import BibConfig, BibReader
from app.performance import (
    ResourcePlan,
    StageSession,
    detect_boxes,
    local_detector,
    resource_plan,
)
from PIL import Image, ImageOps


def test_resource_plan_matches_both_target_classes_and_low_headroom():
    assert resource_plan("cuda", 16, 11_000, 3600) == ResourcePlan("cuda", 5, 2, 768)
    assert resource_plan("cuda", 12, 24_000, 7500) == ResourcePlan("cuda", 4, 2, 768)
    assert resource_plan("cuda", 16, 3100, 1600) == ResourcePlan("cuda", 1, 2, 192)
    assert resource_plan("cuda", 16, 3100, 1155) == ResourcePlan("cpu", 1, 16)


class MockSession:
    def __init__(self, value=None, error=None):
        self.value = value
        self.error = error

    def get_inputs(self):
        return [SimpleNamespace(name="x")]

    def get_outputs(self):
        return [SimpleNamespace(name="y")]

    def run(self, names, feed):
        assert names == ["y"] and list(feed) == ["x"]
        if self.error is not None:
            raise self.error
        return [self.value]


@pytest.mark.parametrize("strict", [False, True])
def test_gpu_oom_retry_is_bounded_and_stays_on_cpu(monkeypatch, strict):
    seen = []

    def make(path, plan):
        seen.append((path, plan.device))
        if plan.device == "cuda":
            return MockSession(error=RuntimeError("BFCArena: out of memory"))
        return MockSession("cpu")

    monkeypatch.setattr(performance, "make_session", make)
    wrapper = StageSession("det.onnx", ResourcePlan("cuda", 3, 2, 768), strict=strict)
    if strict:
        with pytest.raises(RuntimeError, match="out of memory"):
            wrapper(np.zeros(1, np.float32))
        assert seen == [("det.onnx", "cuda")]
    else:
        assert wrapper(np.zeros(1, np.float32)) == ["cpu"]
        assert wrapper(np.zeros(1, np.float32)) == ["cpu"]
        assert seen == [("det.onnx", "cuda"), ("det.onnx", "cpu")]


def test_invalid_input_is_not_retried(monkeypatch):
    monkeypatch.setattr(performance, "make_session", lambda *_: MockSession(error=ValueError("Invalid input shape")))
    wrapper = StageSession("det.onnx", ResourcePlan("cuda", 3, 2, 768))
    with pytest.raises(ValueError, match="Invalid input"):
        wrapper(np.zeros(1, np.float32))
    assert wrapper.plan.device == "cuda"


def test_accelerator_admits_one_call_at_a_time(monkeypatch):
    entered = Event()
    release = Event()
    second_started = Event()
    invocations = []

    class BlockingSession(MockSession):
        def run(self, names, feed):
            invocations.append(feed["x"])
            entered.set()
            assert release.wait(5)
            return super().run(names, feed)

    monkeypatch.setattr(performance, "make_session", lambda *_: BlockingSession("result"))
    wrapper = StageSession("det.onnx", ResourcePlan("dml", 3, 2))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(wrapper, "first")
        try:
            assert entered.wait(5)

            def second_call():
                second_started.set()
                return wrapper("second")

            second = pool.submit(second_call)
            assert second_started.wait(5)
            assert invocations == ["first"]
        finally:
            release.set()
        assert first.result() == second.result() == ["result"]
    assert invocations == ["first", "second"]


def test_reader_initializes_shared_ocr_once(monkeypatch):
    from app import bibs

    start = Event()
    release = Event()
    calls = []

    def build(plan, *, lut):
        assert lut is False
        calls.append(plan)
        start.set()
        assert release.wait(5)
        return object()

    monkeypatch.setattr(bibs, "open_ocr", build)
    plan = ResourcePlan("cpu", 1, 2)
    reader = BibReader(plan=plan, optimized=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(lambda: reader.ocr)
        assert start.wait(5)
        second = pool.submit(lambda: reader.ocr)
        release.set()
        assert first.result() is second.result()
    assert calls == [plan]
    assert reader.with_config(BibConfig()).ocr is reader.ocr


def test_detector_copy_has_private_preprocessing_and_shared_weights():
    ocr = SimpleNamespace(text_det=SimpleNamespace(preprocess_op=None, infer=object()))
    first = local_detector(ocr)
    second = local_detector(ocr)
    first.text_det.preprocess_op = object()
    assert second.text_det.preprocess_op is None
    assert first.text_det.infer is second.text_det.infer


def test_detector_lookup_matches_upstream_float32_bits():
    from rapidocr_onnxruntime.ch_ppocr_det.utils import DetPreProcess

    original = DetPreProcess()
    detector = SimpleNamespace(get_preprocess=lambda _: original)
    pixels = np.tile(np.arange(256, dtype=np.uint8)[None, :, None], (736, 4, 3))
    actual = performance.fast_preprocess(original, pixels, performance.detector_table(detector))
    assert actual.flags.c_contiguous
    np.testing.assert_array_equal(actual.view(np.uint32), original(pixels).view(np.uint32))


def test_derivative_copy_avoidance_preserves_bytes_for_supported_image_modes(tmp_path):
    from tools.performance_derivatives import derivative_bytes

    exif = Image.Exif()
    exif[274] = 8
    for suffix, mode in ((".jpg", "RGB"), (".png", "RGBA"), (".webp", "RGB")):
        image = tmp_path / ("image" + suffix)
        Image.new(mode, (873, 341), (11, 99, 34)).save(image, exif=exif)
        assert derivative_bytes(image, 480, 82) == derivative_bytes(image, 480, 82, optimized=True)


def test_detection_shortcut_matches_upstream_with_rotation_and_tile_inputs(tmp_path, monkeypatch):
    import cv2
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR(intra_op_num_threads=2)
    image = np.full((480, 720, 3), 255, np.uint8)
    cv2.putText(image, "0184", (100, 260), cv2.FONT_HERSHEY_SIMPLEX, 5, (0, 0, 0), 8)
    for array in (image, image[190:220], image[:, 50:680]):
        expected, _ = engine(array, use_det=True, use_cls=False, use_rec=False)
        assert detect_boxes(engine, array) == (expected or [])

    path = tmp_path / "rotation.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.fromarray(image).save(path, exif=exif)
    with Image.open(path) as raw:
        expected = np.asarray(ImageOps.exif_transpose(raw).convert("RGB"))
    plan = ResourcePlan("cpu", 1, 2)
    reader = BibReader(ocr=engine, plan=plan, optimized=True)
    seen = []
    monkeypatch.setattr(reader, "_run2", lambda pixels, *_: seen.append(pixels) or [])
    reader.read(path)
    np.testing.assert_array_equal(seen[0], expected)
