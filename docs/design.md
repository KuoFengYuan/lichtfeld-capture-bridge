# Model adapters and training

English · [繁體中文](design.zh-TW.md) · [Setup](setup.md)

## Studio architecture

The reference is LichtFeld Studio `2de8f4f49`. The plugin runs inside Studio without patching the host.

| Responsibility | Capture Bridge | Studio reference |
| --- | --- | --- |
| Lifecycle and UI | `__init__.py` registers `panels/main_panel.py` on load and removes it on unload. | [Plugin template](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/templates.py) |
| Model discovery | `models.py` launches our local process. `providers.py` discovers loaded custom plugins. | [Capabilities](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capabilities.py) |
| Capture | `bridge.py` inspects media. `reconstruction.py` prepares a new dataset off the UI thread. The playback button delegates tracking to Studio. | [Capture controller](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capture/controller.py) |
| Import | `workflow.py` consumes queued results, requests a new output directory and calls `load_file` with `min_track_length=0` to retain untracked seeds. | [Capture handoff](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capture/handoff.py) |
| Training | Require the same scene generation, data and output paths, a ready trainer, compatible settings and no overwrite conflict. Studio handles pause, stop and saving. | [Training panel](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/training_panel.py) |

## Local inference

The Studio panel starts a cancellable job. The bridge verifies the local checkpoint, samples the selected interval and passes a manifest to [our isolated worker](../worker/predict.py). The worker uses [Meta LoopMapper](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/docs/api.md) for four fixed passes or [Meta VGGTOmega](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/README.md) with the official camera decoder. LoopMap supplies camera-to-world matrices. Omega supplies world-to-camera matrices, which we invert before grouping. The host reads timestamped worker events without loading Torch. An update callback refreshes the panel until the operation finishes.

Perspective frames use EXIF orientation and a common centered crop on a 16-pixel grid. For each output pixel we unproject positive finite Z depth, accounting for COLMAP's half-pixel convention. Omega seeds exclude confidence below the 25th percentile. Deterministic stratified sampling limits the cloud to 160,000 colored seeds. [The shared exporter](../providers.py) publishes training PNGs, PINHOLE cameras in COLMAP text, untracked points, matching float TIFFs in `depths/` and `captures.json` together. Depth supervision is optional in Studio.

## Panoramas

[Capture Bridge projection](../worker/geometry.py) uses the [SplatRig directions](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/src/splatrig/panorama.py) as a reference. A 104° six-face cube covers the sphere. MAX2 seam avoidance uses four 80° views per lens, skipping the ground and some side and overhead coverage. Both use twice-resolution ray sampling, horizontal wrap and area downsampling. Each source has one capture ID. Relative rotations are fixed. We require a majority of rig orientations within 30° of the medoid, average those rotations and use the median center. This is a single-center approximation even in seam avoidance mode. Lens labels are preserved. A physical lens separation cannot be inserted directly into unknown-scale poses.

## Connect a model

Already exporting [COLMAP](https://colmap.github.io/format.html)? Use **COLMAP dataset** directly. For an engine in the dropdown, register a capability from your installed plugin. Use your own plugin name and a unique engine suffix.

```python
import lichtfeld as lf
from .backend import reconstruct

NAME = "capture_bridge.v1.MyModel"

def on_load():
    lf.plugins.register_capability(
        NAME, lambda args, ctx: {"worker": reconstruct},
        plugin_name="my_plugin", requires_gui=False,
    )

def on_unload():
    lf.plugins.unregister_capability(NAME)
```

The factory runs on Studio's UI thread. Return promptly. The bridge calls `reconstruct(request, cancel, status)` on a background thread. Keep Studio APIs out of the worker. Use a separate process for model dependencies. Check `cancel.is_set()`, report progress with `status(text)` and enforce model terms in the provider. Keep the provider loaded until completion.

| Request key | Meaning |
| --- | --- |
| `source`, `mode` | Absolute input path and `photos`, `video`, `panorama` (2:1 folder) or `spherical` (2:1 video). Reject unsupported modes. |
| `workspace` | Fresh job folder. Preserve the original capture. |
| `fps`, `limit` | Requested frame rate and source frame cap. |

Return a dataset path inside the job folder, or a dictionary with two iterables, `views` and `points`. The latter route writes a text sparse model and copies the images. The provider must convert model coordinates and intrinsics to the following convention. For a camera-to-world pose with rotation R and center C, use the transpose of R and translation −RᵀC.

| Prediction | Required values |
| --- | --- |
| `views` | At least two dictionaries. Each has `image` (undistorted file path), `size` (width, height), `pinhole` (fx, fy, cx, cy in pixels), `qvec` (unit world-to-camera quaternion, wxyz) and `tvec` (tx, ty, tz). |
| `points` | Nonempty sequence of (X, Y, Z, R, G, B). Positions use the same world frame and scale as the cameras. Colors are integers from 0 to 255. |

For a working example generate the [synthetic sequence](setup.md#development). In Studio's Python editor run the following with the actual path to [demo_provider.py](../tests/demo_provider.py), then select **Photos → Synthetic wall** and the generated `photos/` folder. Call `demo["unregister"](lf)` when done.

```python
import lichtfeld as lf
import runpy
demo = runpy.run_path("tests/demo_provider.py")
demo["register"](lf)
```

## Optional pose refinement

The bridge exports relative-scale COLMAP text. [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#3-input) expects a binary model in meters, filenames in capture order and one shared camera calibration. Run this optional step outside the plugin.

1. Preserve the export. Use overlapping images with parallax from one lens. Determine scale from a known baseline or measured distance. Multiply camera translations and 3D positions by that same scale. Binary conversion preserves the units.
2. Run the following on the metric copy. This example uses a conventional perspective lens, SfM seed points and no depth supervision. Skip this step for unknown scale or virtual 360° rigs.

```bash
mkdir -p run/prior
colmap model_converter --input_path metric/sparse/0 --output_path run/prior --output_type BIN
prior-pose-refine metric run/refined --prior-model run/prior --camera-model OPENCV --init-points sfm --no-depth
```

3. Import `run/refined/dataset` as **COLMAP dataset**. Check registered images and outlier poses. Compare both pipelines with the same held-out images and training budget. Refinement also changes the seed points.

## Capture constraints

MAX2 inspection requires two 5888 × 1920 full-range 8-bit GoPro H.265 streams with matching packet timestamps. Projection uses actual stream indices and 64 pixels of overlap. Local models use 4096 × 2048 JPEG panoramas directly and record frame indices, PTS and time base in `sample/capture.json`. Studio SLAM uses a 2048 × 1024 H.264 intermediate. Custom providers receive the panorama folder. Check seams manually. For INSV, [host calibration](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/slam/recording_calibration.cpp#L359-L416) depends on lens metadata and stream layout.

## Verification

Linux x86-64, RTX 5070, Studio `2de8f4f49`, Python 3.12, PyTorch 2.9.1+cu128. Local files stayed private. PyCOLMAP checked camera centers, image references and depth correspondence.

| Real input | Verified result |
| --- | --- |
| MAX2 original, LoopMap, 1–12 seconds at 1 fps, seam avoidance | The panel produced 96 views at 384 px, 96 depth maps and 159,936 seeds. Imported and trained for 6,000 MRNF iterations with a 600,000 cap. |
| Same recording, first three captures at 2 fps | LoopMap and Omega each produced 24 seam-safe views at 512 px and reached 500 headless training steps. The LoopMap route also completed 3,000 steps in the GUI. |
| Phone photos, single perspective sequence | 24 LoopMap and 12 Omega views, each trained for 500 headless steps. |
| Native Studio SLAM and custom providers | Earlier checks covered phone photos, derived videos, stitched panoramas, MAX2 and a synthetic wall provider. |

The tests establish handoff and training, with no survey ground truth. Long recordings still require separate jobs. Live input, sustained realtime speed and original X5/X6 footage remain unverified.
