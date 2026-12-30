# ADR · Opt-in Python performance profile for RaceFinder

The existing application already uses RapidOCR and ONNX Runtime. Keep its three PP-OCR models, floating-point inputs, recognition batch policy, photo geometry, OCR thresholds and storage contract. The experimental Rust and Burn executors remain on `feature/native-engine`.

The Python profile starts from the isolated CUDA configuration previously exercised with 5,000 photos. It sets an intra-op thread count, uses heuristic CUDA convolution selection, disables session spinning and gives each CUDA session an arena budget. One call at a time enters each accelerator session. Photo workers can still overlap decoding, resizing, crop processing and different model stages. The SQLite queue retains at most one claimed photo per worker.

The resource policy derives photo concurrency from logical CPUs and available RAM. It reserves 2 GiB and uses a 1 GiB allowance per active worker. The CUDA arena limit leaves 1 GiB of reported free VRAM outside the three arena budgets. The budget limits arena allocations. The driver, workspaces and other applications can use additional memory. CUDA is selected only when the runtime exposes it and the available VRAM can be associated with an unambiguous single adapter. DirectML has a serialized model admission policy and relies on provider-managed device memory.

When an accelerator fails to initialize, the profile keeps the CPU session for that model. A recognized accelerator or allocation failure during inference releases the failing session, opens the same model on CPU and retries the call once. Later calls use the replacement session. Invalid inputs and other model errors follow the existing worker retry policy. Explicit benchmark runs require the requested provider throughout, so a CPU recovery cannot contribute to a CUDA result.

RapidOCR 1.4.4 keeps per-invocation preparation state on its detector. The profile uses a local copy of that detector object and shares its model session. The shortcut for the default two-stage path preserves RapidOCR’s ordering, padding, projection and confidence filters. It skips perspective crops made by the upstream detection-only call and discarded before RaceFinder performs its own filtered crops. The JPEG decoder and Lanczos geometry stay the same. In-place EXIF handling removes redundant copies for images already in RGB.

Detector normalization uses an immutable 256-entry table per channel, generated with RapidOCR's own arithmetic. OpenCV applies it directly to the resized uint8 image, avoiding the intermediate float64 arrays. Tensor tests verify the resulting float32 bits.

Keep cross-photo detector batching, larger recognition batches, CPU-output I/O Binding and OpenCV thread changes behind the benchmark until they pass recognition and resource gates. Device-resident I/O needs a different dataflow because Pillow preprocessing and RapidOCR postprocessing currently consume CPU arrays. Evaluate TensorRT and reduced precision against separate calibration and validation data before any production change. A port of the image path to Rust needs a head-to-head against the current native Pillow and OpenCV kernels. The earlier SQLite measurements make a storage change low priority.

## Enable and roll back

Set `RACEFINDER_PERFORMANCE_V2=1` before starting the backend. The existing `RACEFINDER_DEVICE` and `RACEFINDER_WORKERS` controls still apply. The automatic worker count prioritizes headroom. An explicit worker override retains its existing semantics and should be validated on the target machine.

Remove `RACEFINDER_PERFORMANCE_V2` and restart the backend to return to the original path. The current queue and manual reviews remain available. There is no data migration or reindexing step for rollback.
