# Model adapters and training

English · [繁體中文](design.zh-TW.md) · [Setup](setup.md)

## Studio architecture

The reference is LichtFeld Studio `2de8f4f49`. The plugin runs inside Studio without patching the host.

| Responsibility | Capture Bridge | Studio reference |
| --- | --- | --- |
| Lifecycle and UI | `__init__.py` registers `panels/main_panel.py` on load and removes it on unload. | [Plugin template](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/templates.py) |
| Model discovery | `models.py` handles [FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/tree/c537fd1cc013056eecde43034dd99f284b770300). `providers.py` discovers compatible loaded plugins. | [Capabilities](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capabilities.py) |
| Capture | `bridge.py` inspects media. `reconstruction.py` prepares a new dataset off the UI thread. The playback button delegates tracking to Studio. | [Capture controller](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capture/controller.py) |
| Import | `workflow.py` consumes queued results, requests a new output directory and calls `load_file` with `min_track_length=0` to retain untracked seeds. | [Capture handoff](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capture/handoff.py) |
| Training | Require the same scene generation, data and output paths, a ready trainer, compatible settings and no overwrite conflict. Studio handles pause, stop and saving. | [Training panel](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/training_panel.py) |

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

[FeedForward defaults to relative scale](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py#L47) and its [exporter](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/colmap.py) writes text. [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#3-input) expects a binary model in meters, filenames in capture order and one shared camera calibration. Run this optional step outside the plugin.

1. Preserve the export. Use overlapping images with parallax from one lens. Determine scale from a known baseline or measured distance. Multiply camera translations and 3D positions by that same scale. Binary conversion preserves the units.
2. Run the following on the metric copy. This example uses a conventional perspective lens, SfM seed points and no depth supervision. Skip this step for unknown scale or virtual 360° rigs.

```bash
mkdir -p run/prior
colmap model_converter --input_path metric/sparse/0 --output_path run/prior --output_type BIN
prior-pose-refine metric run/refined --prior-model run/prior --camera-model OPENCV --init-points sfm --no-depth
```

3. Import `run/refined/dataset` as **COLMAP dataset**. Check registered images and outlier poses. Compare both pipelines with the same held-out images and training budget. Refinement also changes the seed points.

## Capture constraints

MAX2 inspection requires two 5888 × 1920 full-range 8-bit GoPro H.265 streams with matching packet timestamps. Projection uses actual stream indices and 64 pixels of overlap. Built-in engines convert 4096 × 2048 JPEG frames to a 2048 × 1024 H.264 intermediate. Custom providers receive the panorama folder. Check seams manually. For INSV, [host calibration](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/slam/recording_calibration.cpp#L359-L416) depends on lens metadata and stream layout.

## Verification

Local tests on Linux, Studio `2de8f4f49`, RTX 5070. Each in-panel training check ended at 12 iterations. These checks establish data transfer and training startup only. The bridge checks for nonempty model tables and images. Studio performs the full import.

| Source and method | Observed result |
| --- | --- |
| Synthetic wall adapter with known horizontal motion | 8 views and 8,160 points. PyCOLMAP read the exported model and confirmed the last camera center. |
| Synthetic cameras and depths passed through the pinned FeedForward exporter with each Fast preset | 8 views, 8 depth maps and 300,000 points per export. Neither checkpoint ran. |
| Private phone scan processed by [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine), existing COLMAP input | 620 images and 292,886 points imported. |
| Native sparse SLAM on 100 phone photos, two derived videos, stitched panoramas and a MAX2 excerpt | All routes reached training. The perspective videos were encoded from stills or projected from MAX2. |
| Studio Capture replay of a 12-second perspective clip | 101 poses and 52 keyframes. This separate check exercised tracking only. |

A separate check used three real phone sequences of 48 photos each. [Solv3R](https://github.com/ubc-vision/solv3r/tree/c3851d30fa5c8574352d6b2e1144b5b25143640d) ran offline with 16 calls. Phone baselines supplied metric scale before FeedForward export and the optional refinement above. Studio completed 3,000 headless 3DGS steps per sequence with each input. Solv3R was an external test model and requires a separate adapter for panel inference.

No private inputs ship with this plugin. Live sensor input, sustained realtime speed, gated inference, X5/X6 footage and final image quality remain unverified.
