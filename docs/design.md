# Model adapters and training

English · [繁體中文](design.zh-TW.md) · [Setup](setup.md)

## Studio architecture

The reference is LichtFeld Studio `1080732c8`. The plugin runs inside Studio without patching the host.

| Responsibility | Capture Bridge | Studio reference |
| --- | --- | --- |
| Lifecycle and UI | The [panel](../panels/main_panel.py) combines native controls with an [RML progress card](../panels/main_panel.rml). Studio manages registration and unloading. | [Plugin template](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/templates.py) |
| Model discovery | `models.py` launches our local process. `providers.py` discovers loaded custom plugins. | [Capabilities](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capabilities.py) |
| Capture | [Media preparation](../capture_media.py) and [SLAM export](../slam.py) run off the UI thread. [Interactive preview](../preview.py) hands off to Capture on the UI thread. | [Capture controller](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capture/controller.py) |
| Import | `workflow.py` consumes queued results, requests a new output directory and calls `load_file` with `min_track_length=0` to retain untracked seeds. | [Capture handoff](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capture/handoff.py) |
| Project | Load into the same empty project. Check paths before calling `project_save_as` and register just the new `.licht`. | [Studio Projects](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/asset_manager_panel.py#L3541-L3557) |
| Training | Verify the saved project UUID and path (scene generation for unsaved imports), dataset and output paths, trainer readiness, settings and overwrite conflicts. On request, apply Studio’s supported Undistort setting and reconcile its schedule before a separate start action. Studio handles pause, stop and saving. | [Training panel](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/training_panel.py#L3427-L3474) |

The panel follows [Studio’s UI design language](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/docs/docs/development/ui-design-language.md) and [hybrid panel example](https://github.com/MrNeRF/LichtFeld-Studio/tree/1080732c83ed9340e41ace52ed75515011e94c49/docs/plugins/examples/03_hybrid_plugin). The progress bar follows the current stage using [Studio’s CLI progress](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/app/include/app/slam_cli_progress.hpp) and FFmpeg encoding records. Encoding speed excludes decoder startup. SLAM speed uses rounded terminal counts. Model step numbers mark milestones.

Canceling Studio’s [native file or folder picker](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs/py_ui.cpp#L3487-L3510) keeps the current path. At the end of training, the panel waits for the model to finish saving and reads the [trainer’s finish reason](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs/module.cpp#L1167-L1188) to distinguish completion, a user stop and failure.

The bridge passes [SLAM options](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/core/argument_parser.cpp#L837-L854) to Studio. Studio owns [frame selection](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/colmap_export.cpp#L3409-L3424) and [parallel tracking of regular video clips](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/include/slam/session.hpp#L86-L96). The bridge checks image references in `images.bin`, clip coverage and complete six-face panorama groups, then saves `slam.json`.

## Local inference

The Studio panel starts a cancellable job. The bridge verifies the local checkpoint, samples the selected interval and passes a manifest to [our isolated worker](../worker/predict.py). The worker uses [Meta LoopMapper](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/docs/api.md) for four fixed passes or [Meta VGGTOmega](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/README.md) with the official camera decoder. LoopMap supplies camera-to-world matrices. Omega supplies world-to-camera matrices, which we invert before grouping. The host reads timestamped worker events without loading Torch. An update callback refreshes the panel until the operation finishes.

Closing Studio also ends the job. Studio [exits without finalizing Python](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/runner.cpp#L1583) and doesn't unload plugins first, so the plugin can't stop a worker at that point. Instead, [each command](../commands.py) gets a guard that the operating system triggers when Studio's process ends, including after a crash. On Linux, a small `/bin/sh` process waits on a pipe from Studio, then ends the command's process group. On Windows, a [job object](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) ends the command and its child processes.

[Each running job](../job_files.py) also holds a file lock on a marker in its folder. The operating system releases the lock when Studio’s process ends, but the marker stays. The next job in that workspace treats a marker it can lock as an interrupted run and [removes its temporary files](setup.md#project-layout). A locked marker belongs to a running job.

Perspective frames use EXIF orientation and a common centered crop on a 16-pixel grid. For each output pixel we unproject positive finite Z depth, accounting for COLMAP's half-pixel convention. Omega seeds exclude confidence below the 25th percentile. Deterministic stratified sampling targets 160,000 colored seeds, with at least one per view. [The shared exporter](../providers.py) publishes training PNGs, PINHOLE cameras in COLMAP text, untracked points, matching float TIFFs in `depths/` and `captures.json` together. Depth supervision is optional in Studio.

### Automatic batches for LoopMap and VGGT-Omega

The [panel](../panels/estimate.py) reads the folder count or video duration and available GPU memory in the background. It [estimates](../worker/planning.py) unique views and inference passes, including overlap and anchors. Unknown VRAM uses the best-case batch size. The worker checks free CUDA memory before loading weights. On Windows it also checks device-wide free memory for a single GPU and uses the smaller value.

| Input | LoopMap views per batch | VGGT-Omega views per batch |
| --- | --- | --- |
| 384 px, regular | 24, 48, 64 or 96 at 0, 6, 7 or 10 GiB free | 12, 24, 48 or 96 at 0, 8, 9 or 11 GiB |
| 384 px, panorama | Same limits rounded down to whole panoramas, 96 from 9 GiB | 24 |
| 512 px | 12 or 24 from 6 GiB | 12 or 24 from 9 GiB for regular inputs, 24 for panoramas |

A CUDA allocation failure during inference reduces the budget to about two thirds, down to eight regular views or three complete panoramas where available. A retry replans the sequence and can reuse matching cached predictions.

**All photos** and **Full video** use the complete ordered sequence. **Frame limit** caps the source count independently of the GPU budget. [The sequence helper](../worker/sequence.py) rates sharpness and similarity between adjacent thumbnails, comparing the same direction in neighboring panoramas. The [planner](../worker/batching.py) can move interior anchors to stronger nearby frames. It preserves both endpoints and assumes a continuous capture.

Each multi-batch solve uses global anchors and local windows with at least one third overlap. Beyond eight batch lengths (threshold clamped to 128–576 views), the planner solves overlapping sections first and aligns them in a second pass. Panoramas in batches of at least 60 views need sections only beyond 22 batch lengths, for example 352 six-face panoramas at 96 views. Below that, the anchors already span the recording, and sections would add passes without improving the result. It estimates a similarity transform from shared depth samples and camera centers, blends rotations and positions in overlaps and emits each requested view once. Each VGGT-Omega depth map keeps the intrinsics and confidence of its own prediction. Scale correction applies to depth only. When alignment fails and a denser plan is possible, the worker retries once with more overlap. It stops on persistent disagreement. A panorama stays together in every window. For alignment, the solver samples up to 96 shared views per window pair. All faces of a panorama use the same blend weight and depth source.

The worker uses temporary memory-mapped files for RGB inputs above 96 views, including panoramas, and for merged depth and confidence arrays. The worker saves every completed prediction in the workspace’s `.capture-bridge-cache/`. A single batch and a sequence of windows use the same lookup. The first cache miss loads one model for the rest of the run. A cache key includes the engine, checkpoint digest, array dimensions, data type and ordered hashes of resized RGB pixels. Incomplete writes never become cache entries. Before saving a batch, the [worker](../worker/sequence.py) deletes the least recently used ones if the folder would exceed 20 GB. Within an earlier run it starts from the end, so repeating that run can still use the beginning. It never deletes batches of the current run. If these alone fill the folder, further batches are not saved. [Workspace and cache management](setup.md#select-a-range).

## Panoramas

[Capture Bridge projection](../worker/geometry.py) uses the [SplatRig directions](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/src/splatrig/panorama.py) as a reference. A 104° six-face cube covers the sphere. MAX2 seam avoidance uses four 80° views per lens, skipping the ground and some side and overhead coverage. Both use twice-resolution ray sampling, horizontal wrap and area downsampling. Each source has one capture ID. Relative rotations are fixed. We require a majority of rig orientations within 30° of the medoid, average those rotations and use the median center. This is a single-center approximation even in seam avoidance mode. Lens labels are preserved. A physical lens separation cannot be inserted directly into unknown-scale poses.

### Direct model refinement

For **LoopMap** and **VGGT-Omega**, the bridge passes the model’s own COLMAP export to [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) and COLMAP. No external poses, point cloud or SLAM run are needed. With at least three overlapping panoramas, the [projection stage](../worker/native_refine.py) samples the original panoramas again at up to 1,104 px per face, limited by the source: about 1,104 px for a 104° face of a 4K panorama and 848 px for an 80° face. After validation these images replace the 384 px model input for training, with the intrinsics scaled to match. A second set of up to 768 px, projected in the same pass, serves SIFT, so the poses do not depend on the training size. [Up to four threads](../worker/image_io.py) read and resize the inputs, and up to four write the PNGs. Views keep the capture order.

[Capture checks](../worker/rig.py) verify names, order, projection and all six or eight poses per timestamp against `captures.json` and the request. The [pose filter](../worker/prior.py) below requires at least 60% of faces to pass across the sequence. It rejects median corrections above 1.5° or 20% of the *position scale*. That scale is the median step between captures, or 10% of the median scene depth if the captures are closer together, capped at 5% of the path extent. Pose errors follow scene depth. Limits tied to spacing alone would discard valid corrections from dense captures, while the cap protects an almost stationary camera. Accepted corrections keep the PINHOLE projection and model points. COLMAP runs one triangulation and bundle adjustment round. Extra points serve only for fitting. If feature support or alignment is insufficient, the original export remains available and `fusion.json` records the reason. `eligible` counts qualifying faces. When this count is positive, `median_degrees` and `median_step_fraction` give their median rotation and displacement relative to the median camera step. `limit_steps` is the position scale in the same unit. Depth maps stay with the original cameras in `dataset/`.

### Six-face Studio exports

For Studio SLAM, the [panorama worker](../worker/panorama.py) reads the current [Studio export](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/colmap_export.cpp#L3719-L3728). The [geometry check](../worker/rig.py) groups views by [timestamp and face](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/colmap_export.cpp#L4169-L4171), allowing gaps. Each group must have six coincident centers, fixed relative orientations and one shared square PINHOLE camera. The export keeps the original pixels, intrinsics and SLAM points.

- [Face alignment](../worker/calibration.py) matches [RootSIFT](https://www.robots.ox.ac.uk/~vgg/publications/2012/Arandjelovic12/) features across neighbors and revisits in up to 256 groups. It fits one fixed rotation and translation per face. On roughly one fifth of timestamp pairs reserved for validation, median epipolar error must drop by over 2% and the 90th percentile must stay level or improve. Limits are 1.5° and 15% of the median SLAM step.
- [Pose refinement](../worker/prior.py) uses [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) to select up to 25 covisible neighbors plus three images on either side. COLMAP uses OPENCV intrinsics for triangulation and bundle adjustment. Faces up to 512 px use one round and larger faces use two. Studio SLAM faces use at most 896 px for SIFT. The exported image size determines the round count. Alignment tolerance is 70% of the median nonzero step. An independent correction needs 20 observations and must stay within 3° and 35% of the [position scale](#direct-model-refinement). At least three faces must qualify per timestamp. From 40 to 160 observations, the worker progressively favors the individual solution over shared motion, damping large shifts and rotations. Added SfM points need two observations and reprojection error below 8 px.
- [LoopMap points](../worker/depth_fusion.py) uses up to eight windows of eight timestamps, six 256 px views each. Median ratios of camera distances give a local scale. The worker checks focal length, orientation and position agreement, then back-projects [LoopMap Z-depth](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/loopmap/inference.py#L20-L30) with the original SLAM poses. Each candidate needs support at two other timestamps, less than 7% depth disagreement, mean absolute RGB difference below 22/255 and parallax sine above 0.03. Voxel deduplication precedes a 160,000-point cap.

[Setup and controls](setup.md#360-refinement) · Corrections describe virtual faces. Physical lens separation and metric scale remain unknown. Only validated exports reach import. The displayed SLAM RMSE still describes initial tracking.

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

Custom `capture_bridge.v1` providers keep their numeric frame limit and manage their own batches. For MAX2 the bridge first projects the selected frames, then passes a `panorama` folder. The full-video and time-range controls apply to Studio SLAM and the two built-in models.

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

This section covers regular photos and video. See [panoramas](#panoramas) for the direct model and Studio SLAM paths.

The native adapter on Linux and Windows calls the external helper from [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) and [COLMAP with automatic CUDA selection](setup.md#install-colmap). It starts with six covisible neighbors and two adjacent frames on each side. Views with fewer than 1,500 SIFT features or abrupt camera motion retain connections from a wider 25-neighbor graph. For single-lens inputs, three triangulation and bundle adjustment rounds precede alignment. Frames with fewer than 20 observations keep their aligned prior poses. The adapter merges the prior points with the SfM points and retains distorted RGB for one undistortion in Studio.

Both refinement paths [prepare training images](../worker/native_refine.py) in the isolated worker using up to four CPU threads. Filenames and crop sizes are assigned in input order. The panel counts completed photos. COLMAP sees the image folder only once all PNGs are ready. Cancellation removes the temporary files.

### External executable

The **Pose refinement** option runs [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#3-input) with one OPENCV calibration and fresh SfM points. The alignment tolerance is 30% of the median nonzero step between successive cameras. The result retains relative scale. For a metric workflow, use the following external steps.

1. Preserve the export. Use overlapping images with parallax from one lens. Determine scale from a known baseline or measured distance. Multiply camera translations and 3D positions by that same scale. Binary conversion preserves the units.
2. Run the following on the metric copy. This example uses a conventional perspective lens, SfM seed points and no depth supervision. Skip this step for unknown scale or virtual 360° rigs.

```bash
mkdir -p run/prior
colmap model_converter --input_path metric/sparse/0 --output_path run/prior --output_type BIN
prior-pose-refine metric run/refined --prior-model run/prior --camera-model OPENCV --init-points sfm --no-depth
```

3. Import `run/refined/dataset` as **COLMAP dataset**. Check registered images and outlier poses. Compare both pipelines with the same held-out images and training budget. Refinement also changes the seed points.

## Capture constraints

MAX2 inspection requires two 5888 × 1920 full-range 8-bit GoPro H.265 streams with matching packet timestamps. Projection uses actual stream indices and 64 pixels of overlap. Local models use 4096 × 2048 JPEG panoramas directly and record frame indices, PTS and time base in `sample/capture.json`. Studio SLAM streams raw projected frames into one H.264 encode. It converts full range to video levels and downsamples the 4K projection for the 2K preset. Custom providers receive the panorama folder. Check seams manually. For INSV, [host calibration](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/recording_calibration.cpp#L364-L418) depends on lens metadata and stream layout.

## Benchmark

The [README table](../README.md#results) comes from this test. Every scene used [Capture Bridge cca4798](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/cca4798) reconstruction code, [Studio 1080732c8](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49), an RTX 5070 12 GB, a Core Ultra 7 265K, 64 GB RAM and Ubuntu 24.04.

| Scene | Views | Batches | Reconstruct | of which refinement | Train | Peak GPU | PSNR | SSIM | LPIPS ↓ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Seating area | 100 | 3 | 75.8 s | 20.6 s | 158.0 s | 7,124 MiB | 33.01 dB | 0.960 | 0.081 |
| Corridor | 881 | 44 | 541.1 s | 198.2 s | 138.9 s | 5,984 MiB | 28.70 dB | 0.892 | 0.196 |
| Quarry, aerial | 48 | 1 | 45.9 s | 18.4 s | 120.5 s | 9,765 MiB | 26.34 dB | 0.698 | 0.290 |
| Office, 360° photos | 1,080 | 19 | 276.5 s | 81.8 s | 132.3 s | 8,313 MiB | 27.79 dB | 0.923 | 0.216 |
| Office, 360° video | 2,088 | 36 | 559.5 s | 171.1 s | 127.9 s | 8,304 MiB | 23.93 dB | 0.886 | 0.277 |

- **Inputs** · 100, 881 and 48 real photos. The 180 panoramas are 4096 × 2048 JPEGs taken from the first 12 s of a private MAX2 recording at 15 fps. The video row is the full 173.7 s recording at 2 fps, or 348 panoramas. Each panorama gives six views.
- **Reconstruction** · One run per scene, empty cache, LoopMap with pose refinement on the GPU. Times include input checks, weight verification and export. Free GPU memory set the batch size: 96 views, or 64 for the corridor, because another program was using the GPU. The quarry fits in one batch. Peak GPU is the total in use, including 1.2–1.5 GB for the desktop.
- **Training time** · One run on all views with seed 42, including loading and saving. MRNF, linear schedule, 15,000 steps, 1.4 million Gaussian cap, calibration correction off. Photos train at 1536 × 1152 with undistortion, 360° views at 1104 × 1104.
- **Scores** · Separate runs with seeds 42–44, or 42 and 43 for the video. We held out one in eight photos, nine panoramas or twelve video timestamps, taken from the middle of each group. Each held-out 360° timestamp includes all six views. Their initial points were removed. PSNR averages the held-out images and seeds. Photos use a 1408 × 1024 center crop to leave out undistortion borders. SSIM and LPIPS come from Studio on valid pixels. The seeds of one scene differ by at most 0.38 dB. The camera operator walks along in every video timestamp and is not masked, which lowers the video score.
- **Refinement, photos** · The two models of the [seating area animation](#readme-animation) used the same images and split and seed 42. LoopMap poses alone scored 29.44 dB / 0.930 / 0.106 (PSNR / SSIM / LPIPS) and refined poses scored 33.15 dB / 0.960 / 0.081, a gain of 3.71 dB. The gain combines better poses, lens calibration and added SfM points.
- **Refinement, 360° video** · The two models of the [opening animation](#readme-animation) used the same video images and split, seed 42 and a mask over the camera operator. LoopMap poses alone scored 25.66 dB / 0.890 / 0.264 (PSNR / SSIM / LPIPS) and refined poses scored 26.81 dB / 0.908 / 0.246, a gain of 1.15 dB.
- **Edges are harder** · The quarry was flown in six strips of eight photos. With the first photo of each strip held out instead, every test photo sits at a strip end. One run with that split scored 17.8 dB.
- **Limits** · All images, including the held-out ones, informed camera poses. The scores measure how well views are reproduced, not metric accuracy. The panoramas are 0.07 s apart and the video samples 0.5 s apart, so their scores do not rank photos against video.

The sections below used earlier versions, other image sizes and other splits. Do not compare their numbers with this table.

## README animation

**Office, 360° video, at the top** · The animation uses the full 173.7 s MAX2 recording. The first part plays a few seconds from near its end. The second shows model depth as colored points in capture order with the refined camera path. The walk uses a new camera path through the trained scene. The comparison shows three held-out views, each model from its own camera pose. We picked them from the views that gained most. Over all 145 scored held-out views, mean PSNR of these two models rose from 25.66 to 26.81 dB.

The two office models were trained for 15,000 steps on the 1,914 training views with seed 42. A fixed mask hides the camera operator and the grip, so these models differ from the ones in other tests. The name signs in the office are blurred in every part. [Credits](../THIRD_PARTY_NOTICES.md#office-360-video)

**Seating area, in Results** · The first part shows model depth as colored points in capture order with the refined camera path. The walk follows a smoothed path close to the photo positions, because views far from them show artifacts. The comparison shows close-ups of three held-out photos, each model from its own camera pose and turned level. We picked them from the seven photos that gained most. Refinement improved 12 of the 13 held-out photos and raised their mean PSNR from 29.44 to 33.15 dB. Both models trained on the other 87 photos for 15,000 steps with seed 42. The reconstruction is a repeat of the one in the table, which averages three seeds. [Credits](../THIRD_PARTY_NOTICES.md#seating-area)

## Studio SLAM benchmark

**One private GoPro MAX2 recording** · 173.7 s · two 5888 × 1920 streams at 29.97 fps · 1,737 panoramas at 10 fps. The bridge used video only. No external poses or points were supplied.

**Hardware and software** · RTX 5070 12 GB · Core Ultra 7 265K · 64 GB RAM · Ubuntu 24.04.4 · [Studio 1080732c8](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) · [FFmpeg](../THIRD_PARTY_NOTICES.md#media-tools-and-data) 9.1.git for Vulkan projection and 6.1.1 for H.264 (veryfast, CRF 15).

### Full recording at 2K

We raised the [0.2.1 sampler](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/blob/4542b982285d20f53c153d98d01a2aec3fb378b8/bridge.py#L168-L200) limit to 1,800 outside its panel to cover the same recording. Both paths used the same Studio settings for this comparison. SLAM tracked the 2K video at up to 30 fps without dense depth. Export used 80% of median sharpness and 70% maximum overlap. Each selected panorama yielded six views.

Three runs per path, alternating the order. Times and storage are medians. View counts show the range. Direct encoding cut time to a validated dataset by **23.5%** and intermediate storage by **78.5%**. Storage counts JPEG and MP4 intermediates only.

| Path | Media | SLAM and export | Total incl. checks | Intermediates | Exported views |
| --- | ---: | ---: | ---: | ---: | ---: |
| JPEG → MP4 | 58.93 s | 29.14 s | 88.09 s | 1,625 MB | 1,470–1,476 |
| Direct to MP4 | 39.46 s | 27.94 s | 67.42 s | 349 MB | 1,512–1,518 |

In a separate quality run, 0.3.0 tracked 1,733 frames, exported 253 panoramas (1,518 views) and reported 1.10 px RMSE. The two pipelines shared 19 held-out timestamps. The 114 matching views scored as follows.

| 2K input | Train / test views | Dataset | 3DGS | PSNR | SSIM | LPIPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4K JPEGs → 2K video | 1,440 / 120 | 89.26 s | 67.09 s | 22.882 dB | 0.837 | 0.270 |
| Direct 2K video | 1,380 / 138 | 66.37 s | 66.61 s | 22.887 dB | 0.838 | 0.267 |

### 2K or 4K

A second split compared the same 138 views from 23 timestamps. We scored each render against both inputs at 512 × 512 using [Studio’s saved evaluation images](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/training/metrics/metrics.cpp#L2655-L2710). We averaged 2 × 2 blocks for 1024 px faces. **2K** was faster and scored highest on this recording. The 4K map contained more points (94,281 vs 55,196).

| Input · training face | Train / test views | Dataset | 3DGS | PSNR vs 2K | PSNR vs 4K |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2K · 512 px | 1,380 / 138 | 67.71 s | 65.21 s | 23.41 dB | 23.25 dB |
| 4K · 512 px | 1,296 / 162 | 112.34 s | 73.87 s | 23.11 dB | 22.98 dB |
| 4K · 1024 px | 1,296 / 162 | 112.34 s | 127.51 s | 23.19 dB | 23.06 dB |

**Method and limits** · Each 3DGS run used MRNF, a linear schedule, 15,000 iterations, seed 42, a 1.4M cap and calibration correction off. Times include evaluation and saving. Temporary copies used reordered filenames so all six faces of each test timestamp stayed out of training. We averaged per-view scores over shared timestamps only. SLAM estimated geometry from the full recording. Training sets and encoded pixels differed. Each model ran once, so the small PSNR difference in the first comparison is inconclusive. These tests measure view reproduction without surveyed ground truth.

**Additional checks** · On a 12 s stitched excerpt, automatic selection exported 114 views, all keyframes gave 138, an eight-keyframe request gave 48 and 1 fps gave 72. Two overlapping regular clips from a real recording contributed 36 views in 2.63 s. For 180 derived 4K panoramas, four parallel header checks cut median inspection time from 5.61 s to 1.50 s over three runs per setting. These times exclude training.

The Linux panel was checked in nine Studio themes and a 1366 × 780 window. With two unrelated clips, Studio exported views from only one clip and the panel showed **Partial reconstruction**. Training checks covered a 2,500-step run with pause and resume, plus a separate early stop.

### 360° refinement benchmark

Same MAX2 video and RTX 5070 system as above. Capture Bridge 0.4.0 reused the 1,518-view SLAM export. **Pose refinement** improved PSNR by 0.46 dB on average and helped 22/23 timestamps. Adding LoopMap after refinement changed PSNR by +0.06 dB and cost another 28.4 s in preparation.

| 2K · 15,000 steps | PSNR | SSIM | LPIPS ↓ | Extra prep | 3DGS | Est. total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| SLAM only | 23.39 dB | 0.8463 | 0.2601 | — | 69.8 s | 136.2 s |
| Face alignment | 23.59 dB | 0.8519 | 0.2547 | 9.3 s | 69.4 s | 145.1 s |
| Faces + LoopMap | 23.69 dB | 0.8537 | 0.2453 | 37.5 s | 83.5 s | 187.4 s |
| Pose refinement | 23.85 dB | 0.8565 | 0.2478 | 40.8 s | 76.8 s | 184.0 s |
| Poses + LoopMap | 23.91 dB | 0.8572 | 0.2423 | 69.2 s | 85.0 s | 220.5 s |

- **Split** · We held out all six faces at 23 timestamps, trained on 1,380 views and scored all 138 test views at 512 px. MRNF settings as above, seeds 42–44. We averaged full-frame scores across views and seeds. Pose gains ranged from +0.45 to +0.47 dB. Geometry and 55,196 original SLAM points used the whole capture. Added SfM points needed two training observations and training colors. LoopMap used training views only. One scene, no surveyed ground truth.
- **Cost** · Totals add the same 66.37 s SLAM preparation, one timed enhancement and median training with evaluation and saving. Device-wide peaks for pose refinement, poses with LoopMap and training were 1,637 / 4,172 / 2,714 MiB, sampled every 200 ms including desktop usage.
- **What helped** · With [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) and [COLMAP CUDA](https://github.com/colmap/colmap/commit/6b5b1a855fcfe4ef809d20c1f8c6466172d38fa2), in a separate three-round trial with seed 42, replacing just the poses gave +0.39 dB and adding just SfM points gave +0.05 dB. A separate check with the original OPENCV solution used matching 480 px crops to exclude undistortion borders (23.39 → 23.90 dB). The plugin keeps PINHOLE views and limits pose changes.
- **People** · A separate [Mask R-CNN](../THIRD_PARTY_NOTICES.md#optional-enhancements) diagnostic kept 93.0% of pixels (25.83 → 26.30 dB). We used no masks for training or the table above.
- **4K input** · With seeds 42–44, mean PSNR for SLAM → pose refinement was 22.98 → 23.62 dB. We trained at 512 px using 1,296 views and evaluated 162 views at 27 timestamps. On just the 138 directions and timestamps shared with 2K, 4K pose refinement scored 22.967 → 23.618 dB (+0.651 dB). Each export uses its own reference images.
- **SIFT size** · On those 4K faces we tested 1,024 / 896 / 768 / 512 px for feature extraction only. Extra preparation took 127.5 / 117.0 / 92.5 / 54.8 s (one run each). Mean PSNR across the same three seeds was 23.627 / 23.614 / 23.591 / 23.534 dB. A fresh run with the 896 px cap took 118.9 s and produced the 4K result above.
- **Rounds** · Reusing the matches within each split, one, two and three rounds scored 23.842 / 23.867 / 23.849 dB at 2K and 23.541 / 23.609 / 23.637 dB at 4K. The last two rounds took 23.7 s and 31.8 s respectively.
- **30,000 steps** · Same 2K split and seed 42, SLAM → pose refinement scored 23.51 → 24.01 dB.

## LoopMap 360° benchmark

Same [MAX2 recording and RTX 5070](#studio-slam-benchmark), images only. At 2 fps, [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05) processed 348 panoramas in six sections and 60 overlapping passes of 96 views. It exported all 2,088 views once. [Pose refinement](#panoramas) matched 49,577 pairs at 768 px. Mean PSNR improved by **0.67 dB** across three seeds, with gains at 29/29 held-out timestamps. The current planner solves this input in one section and 36 passes.

| Pipeline | PSNR | SSIM | LPIPS ↓ | Prep | 3DGS | Est. total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| LoopMap | 23.385 dB | 0.8289 | 0.2456 | 629.0 s | 46.5 s | 675.5 s |
| + Pose refinement | 24.056 dB | 0.8482 | 0.2299 | 781.7 s | 46.2 s | 827.9 s |

- **Evaluation** · Four prediction passes per batch. We held out all six faces at every twelfth timestamp starting at the sixth. Studio trained on 1,914 views and evaluated 174 at 384 px, without masks. MRNF, linear schedule, 15,000 steps, 600,000 cap, calibration correction off, seeds 42–44. All inputs informed camera estimation. Both runs used the same intrinsics, RGB and 145,464 training-view seeds. Only the poses changed. The SLAM comparison above uses a different split and resolution.
- **Time** · One cold reconstruction. The LoopMap time ends at model export. The next row includes dependency checks, [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c), validation and export. Totals add median training, evaluation and save time. Peak device usage including the desktop was 8,367.0 MiB for preparation and 2,166 MiB for training, sampled every 200 ms.
- **One round** · In a separate trial with the same matches, one and three triangulation and bundle adjustment rounds scored 24.06 and 24.08 dB. The extra rounds took 73.4 s. One round improved PSNR over LoopMap alone at 29/29 held-out timestamps.
- **Repeatability** · Reusing the same 60 predictions reproduced all 4,180 export files byte for byte. Two cold runs produced identical training images but 14 predictions differed. Each comparison uses a common prediction. The bundle adjustment cost fell from 0.86 to 0.66 px and reached the iteration limit.
- **Time range** · For the first 8 s at 2 fps, [stopping both tracks after the last selected pair](../bridge.py) cut median extraction from 30.48 s to 2.87 s over three trials each. All 16 JPEGs matched the full decode byte for byte. This excludes inference and training.
- **Unseen timestamps** · In a separate test, 29 additional frames were absent from reconstruction, refinement and training. We trained on all 2,088 original views. For each new frame, we interpolated centers linearly and rotations with SLERP between the neighboring predictions using presentation timestamps. On 174 new views the same three seeds scored 19.804 → 19.764 dB (-0.040 dB). This includes trajectory interpolation error.

## Verification

### Capture Bridge 0.4.0

We installed the ZIP in isolated [Studio 1080732c8](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) sessions on Ubuntu 24.04, RTX 5070 12 GB, Core Ultra 7 265K and 64 GB RAM. In the panel, we chose LoopMap and clicked **Reconstruct**, then **Start training** for 15,000 MRNF steps on all views. Pose refinement was on unless marked off.

| Input | Views | Cache | Prep | Import | Train | Total | Peak GiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phone JPGs | 100 | 0/3 | 60.4 | 0.5 | 155.7 | 216.6 | 5.79 |
| Regular MP4 | 20 | 0/1 | 23.4 | 0.4 | 144.3 | 168.2 | 5.20 |
| 360° JPGs | 1,080 | 0/40 | 471.9 | 0.6 | 40.4 | 513.0 | 8.13 |
| 360° MP4 | 144 | 0/3 | 56.0 | 0.5 | 74.2 | 130.7 | 8.10 |
| MAX2 original | 2,088 | 0/60 | 776.3 | 0.7 | 37.0 | 814.1 | 8.13 |
| MAX2 replay | 2,088 | 60/60 | 233.5 | 0.8 | 34.2 | 268.5 | 2.58 |
| Replay · refine off | 2,088 | 60/60 | 76.3 | 0.9 | 34.1 | 111.3 | 2.12 |
| MAX2 · avoid seams | 2,784 | 0/80 | 1,066.1 | 0.9 | 32.2 | 1,099.2 | 8.14 |

One run per row, times in seconds. Cache shows reused batches / total batches. Preparation includes sampling, reconstruction and pose refinement. Import includes the first save and project listing. Training includes the final save. Totals exclude launch and review. We sampled peak GPU memory every 0.2 s across the device, including desktop use.

The regular MP4 was encoded from the 100 original phone photos and sampled at 3 fps. We derived 180 4K JPGs at 15 fps and a stitched 2K MP4 from the first 12 s of the MAX2 recording. The stitched clip and the full dual-track runs used 2 fps. Each replay linked the 60 predictions from the original run into a fresh workspace.

Training used 1,536 × 1,152 images for phone photos and regular video, 384 × 384 panorama faces and a 1.4M Gaussian cap. Studio recorded 1.00× (163) for phone photos and both MP4s, 3.60× (587) for 360° stills, 6.96× (1,134) for six faces, 9.28× (1,513) for eight views. Parentheses show the Gaussian refinement interval in steps. Compare times within each source.

**Studio schedules** · In this full six-face session, Studio reported 6.96× after we selected a linear schedule through its settings API. We varied `steps_scaler` in separate MRNF runs with 15,000 steps, the same 1.4M cap and three seeds. Only the 3DGS training split excluded the 174 test views.

| Scale | Refine every (steps) | Gaussians | Mean PSNR | Train + evaluate + save |
| ---: | ---: | ---: | ---: | ---: |
| 6.96 | 1,134 | 369,519 | 23.948 dB | 33.5 s |
| 1.00 | 163 | 1,400,000 | 24.100 dB | 70.3 s |
| 0.50 | 82 | 1,400,000 | 24.347 dB | 84.7 s |

We report the median CLI [`Final splats`](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/training/trainer.cpp#L17113-L17116) count and time. The count can include [pruned slots](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/training/strategies/mrnf.cpp#L1654-L1663). Changing the scale affects several intervals at once. Capture Bridge keeps your Studio settings. [Studio panel](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/training_panel.py#L2682-L2700) · [Command line](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/core/argument_parser.cpp#L2198-L2213) · [Step scaling](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/core/parameters.cpp#L661-L674)

On 29 unseen timestamps with interpolated poses, scale 6.96 scored 19.808 dB and 0.50 scored 19.782 dB (-0.026 dB). Scale 0.50 had higher PSNR at 13/29 timestamps. Mean LPIPS went from 0.303 to 0.291 (lower is better). Both used 2,088 training views. The same 174 test images were excluded from reconstruction and training.

We also tested reconstruction alone on the stitched clip. With three batches, an empty cache took 38.0 s, two hits took 19.5 s and three hits took 5.4 s. Reusing all 60 batches of the full MAX2 export reproduced all 4,180 files byte for byte. With identical cached predictions and exports, pose refinement added 157.2 s to the replay. GPU training ran again in both cases.

**Seam avoidance** · At the same 29 unseen timestamps, we compared 58 matching 80° front and rear views at 384 px. Six faces with pose refinement scored 19.849 dB and eight scored 19.680 dB. LPIPS was 0.295 and 0.275, respectively (lower is better). Eight views had higher PSNR at 4/29 timestamps. Same held-out protocol and three training seeds as the [LoopMap evaluation](#loopmap-360-benchmark). The test excludes the ground and other missing directions.

<details>
<summary>Short clips · pose refinement and RoMa v2</summary>

We tested the two 12 s exports above separately. All images informed reconstruction. Within each row, only camera poses changed. Training excluded whole timestamps. MRNF used 384 px faces, 15,000 steps, a linear schedule and a 600,000 Gaussian cap. We averaged PSNR over seeds 42–44. The splits differ between rows.

| Source | Train / test | Updated poses | LoopMap | With refinement | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2K MP4 · 2 fps | 126 / 18 | 144/144 | 24.275 dB | 24.656 dB | +0.382 dB |
| 4K JPG · 15 fps | 960 / 120 | 900/1,080 | 27.556 dB | 27.812 dB | +0.256 dB |

An independent 4K panel run updated 976 poses. Each reconstruction can produce different matches. Both kept all 1,080 views.

[RoMa v2](setup.md#enhancements) · On the first 8 s of the MAX2 original at 2 fps with six faces, plain LoopMap, RoMa points and pose refinement scored 23.456 / 23.416 / 23.848 dB respectively at 6,000 steps. RoMa added 5,151 points in 10.3 s. Only the 3,147 points from training-only pairs entered the comparison. It covered 12 test views at two timestamps and three seeds.

</details>

### Earlier compatibility checks

Linux x86-64, RTX 5070, Studio `2de8f4f49`, Python 3.12, PyTorch 2.9.1+cu128. Local files stayed private. PyCOLMAP checked camera centers, image references and depth correspondence.

| Real input | Verified result |
| --- | --- |
| MAX2 original, LoopMap, 1–12 seconds at 1 fps, seam avoidance | The panel produced 96 views at 384 px, 96 depth maps and 159,936 seeds. Imported and trained for 6,000 MRNF iterations with a 600,000 cap. |
| Same recording, first three captures at 2 fps | LoopMap and Omega each produced 24 seam-safe views at 512 px and reached 500 headless training steps. The LoopMap route also completed 3,000 steps in the GUI. |
| Phone photos, single perspective sequence | 24 LoopMap and 12 Omega views, each trained for 500 headless steps. |
| Native Studio SLAM and custom providers | Earlier checks covered phone photos, derived videos, stitched panoramas, MAX2 and a synthetic wall provider. |

The tests establish handoff and training, with no survey ground truth. Long 360° runs can use Studio SLAM or automatic model batches. Live input, sustained realtime speed and original X5/X6 footage remain unverified.

## Corridor

[Source and software versions](../THIRD_PARTY_NOTICES.md#corridor) · LoopMap registered all 881 real 1920 × 1440 JPEGs in four sections and 32 overlapping batches. The only inputs were the photos in capture order. No camera poses, depth maps or point clouds from the capture were imported. The 26-second walkthrough shows LoopMap from 0 to 3.5 s, pose refinement from 3.5 to 6 s, and 3DGS from 6 to 26 s. Each bar tracks playback within its stage. The inset follows the virtual camera down the corridor and through the blue door into the office.

### Time to train on 881 photos

One run per setting on Ubuntu 24.04, RTX 5070 12 GB, Core Ultra 7 265K and 64 GB RAM. Studio used MRNF for 15,000 steps with a 1.4 million Gaussian cap, seed 42, undistortion on and calibration correction off.

| Pipeline | Training size | Enhancement | Train + save | Est. total |
| --- | ---: | ---: | ---: | ---: |
| LoopMap | 384 × 288 | — | 44.3 s | 557.8 s |
| LoopMap + GPU pose refinement | 1536 × 1152 | 258.9 s | 152.3 s | **924.7 s** |
| LoopMap + RoMa v2 | 384 × 288 | 150.6 s | 46.6 s | 710.7 s |

Each total includes the same LoopMap run (about 513.5 s from log timestamps, with a 27.9 s monitoring gap) and excludes scoring, validation and rendering. GPU refinement includes 84.7 s measured separately for preparing the images. CUDA accelerated SIFT extraction and matching. Refinement took **28.0% less time** than the earlier CPU run (359.8 s).

Of 5,328 image pairs, 4,758 retained at least 20 verified matches. All three bundle adjustments reduced cost but reached the iteration limit. The final model combined 241,229 SfM points and 159,461 LoopMap points. RoMa kept the LoopMap cameras fixed and added 84,321 points in a separate run.

**Image preparation benchmark** · On the same machine, [serial preparation](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/blob/8d8bafce071ac00b93bf3fc98b00dec12d39bc9f/worker/native_refine.py#L143-L159) took 84.15 s and four threads took **25.57 s** (3.29× faster). Both produced 881 byte-identical 1536 × 1152 PNGs. We timed one worker process per configuration, serial first, with Python 3.12.13 and Pillow 13.0.0. Disk caching may affect the comparison. The totals above retain the original serial timing.

**Model input benchmark** · We compared [serial reading](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/blob/ea5490f64f21d20bc6fc4a6886d40bde748422d0/worker/geometry.py#L61-L101) with up to four threads on the same machine. The 881 photos resized to 384 px took 19.5 → **9.9 s**. For the 348 panoramas sampled from the [MAX2 recording](#loopmap-360-benchmark), six 384 px faces each took 13.4 → **6.3 s**, and writing the 768 px matching faces took 27.2 → **15.6 s**. All outputs were byte-identical. Peak memory rose by 110–330 MiB. One full run per setting with files already in the disk cache, Python 3.12.13, Pillow 13.0.0 and OpenCV 4.11.0. The reconstruction times on this page predate this change.

### Validation on 111 views

We trained three separate models at 1536 × 1152 on the same 770 images, holding out every eighth image starting with the first. All 881 images informed geometry. We excluded the held-out views from 3DGS training and initial point colors. The two runs without refinement scaled the LoopMap intrinsics by four.

| Pipeline | Mean PSNR | Gain over LoopMap | Views improved |
| --- | ---: | ---: | ---: |
| LoopMap | 26.45 dB | — | — |
| LoopMap + GPU pose refinement | **29.80 dB** | **+3.35 dB** | 109 / 111 |
| LoopMap + RoMa v2 | 26.48 dB | +0.02 dB | 62 / 111 |

We averaged per-view RGB8 PSNR on identical 1408 × 1024 center crops to avoid undistortion borders. Gains use unrounded scores. CPU refinement scored 29.74 dB on the same views. The 0.06 dB difference is too small to establish a quality advantage from one run. The animation model's 29.99 dB is a separate score on valid pixels across all 881 training views in the original lens projection.

## Indoor scan

[Capture Bridge 75aba0b](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/75aba0bc3d945e172098a58a5bdb08825a8bcc24) processed 405 real photos of one room in capture order. We timed one reconstruction with an empty batch cache and one training run on all 405 views.

**Training hardware** · NVIDIA GeForce RTX 5070 Ti with 16 GB of VRAM, Intel Core i7-14700F, and 96 GB of RAM.

| Stage | Result | Time |
| --- | --- | ---: |
| LoopMap | 384 × 288 pixels, 405 cameras, 159,975 initial points | 166.4 s |
| 3DGS training | MRNF, 15,000 steps, 1,400,000 Gaussians | 137.5 s |

LoopMap ran one anchor batch and six overlapping windows of 96 views each. The worker wrote each photo once. Reconstruction time includes weight verification, image preparation, inference, alignment, and COLMAP export.

The CPU refinement step matched 3,759 image pairs and ran three rounds of triangulation and bundle adjustment. It kept all 405 cameras. The merged cloud contains 82,454 SfM points and the 159,975 original LoopMap points. Studio trained on all views with **Undistort** enabled and seed 42. The training time comes from Studio's completion log. The table excludes CPU refinement, video rendering, and encoding.

The [16-second replay](../THIRD_PARTY_NOTICES.md#indoor-scan) traces the camera positions, shows the merged 242,429-point cloud, and follows a virtual camera through the trained scene. The replay keeps computer screens out of view and avoids close-ups of personal items. The dataset has no verified metric scale.

### PSNR on the indoor scan

Peak signal-to-noise ratio (PSNR) measures how closely the rendered pixels match the reference photo. Higher values in decibels mean less pixel error under the same evaluation settings. PSNR does not measure camera position error or physical scale.

| Run | 3DGS training views | Scored views | Mean PSNR |
| --- | ---: | ---: | ---: |
| Separate validation run | 354 | 51 held out from 3DGS training | **32.26 dB** |
| Model shown in the animation | 405 | All 405 training views | 33.36 dB |

Both runs used the same refined cameras and initial point cloud, which came from all 405 photos. Only the 3DGS training split changed. For validation, Studio sorted the filenames, held out the first image and every eighth image after it, and trained on the remaining 354 views. This tests how the splats render views withheld from training. The earlier pose and point estimates still had access to those photos.

The input photos were 1920 × 1440. Studio trained on the refined 1536 × 1152 dataset with MRNF, 15,000 steps, a 1.4 million Gaussian cap, seed 42, and **Undistort** enabled. Studio mapped each render back to the original lens projection and scored valid pixels at 1536 × 1152. On average, 98.74% of each image was valid. The table averages the per-image scores in dB. Both evaluations used `--eval-space distorted` and `--no-calibration-correction`. The validation run used `--eval --test-every 8`. The animation model was evaluated after training with `eval --eval-all`.

The 137.5 s training time belongs to the 405-view run. It excludes both PSNR evaluations and the separate validation run.

## Seating area

[Source and software versions](../THIRD_PARTY_NOTICES.md#seating-area) · 100 real 1920 × 1440 photos, in capture order. One uncached LoopMap run processed three overlapping batches of 96 views and registered all 100 cameras. CPU pose refinement matched 522 pairs, ran three rounds of triangulation and bundle adjustment, and added 25,312 SfM points to 160,000 LoopMap points.

### Time to a saved model

One run per setting on Ubuntu 24.04, RTX 5070 12 GB, Core Ultra 7 265K and 64 GB RAM. Studio used MRNF, 15,000 steps, 1,400,000 Gaussians, seed 42 and undistortion. Calibration correction was off. The 15,000-step budget matches the indoor scan and ends before MRNF’s default refinement cutoff.

| All 100 training views | Input size | Train + save | Total time | Training PSNR |
| --- | ---: | ---: | ---: | ---: |
| LoopMap | 384 × 288 | 46.42 s | **103.52 s** | 34.65 dB |
| LoopMap with rescaled intrinsics | 1536 × 1152 | 151.44 s | — | 32.61 dB |
| LoopMap + pose refinement | 1536 × 1152 | 165.20 s | **254.09 s** | 36.70 dB |

Both totals include the same 57.10 s LoopMap reconstruction. The refined run added 31.79 s for image preparation and CPU refinement, plus 118.78 s of additional training and saving at 16 times the pixel count. The middle row reuses the prepared higher-resolution photos with the original LoopMap poses and points, so only training and saving were timed. Each model was scored separately with `eval --eval-all` in distorted image space. Timings exclude evaluation, validation runs and video rendering.

### Matched validation

We trained two more models on the same 87 photos at 1536 × 1152, holding out every eighth image starting with the first. The LoopMap control scaled its intrinsics by four. Both runs retained 139,200 LoopMap seeds from training views. Refinement also used 25,214 SfM points observed and recolored from at least two training views.

We averaged per-view RGB8 PSNR on identical 1408 × 1024 center crops to avoid undistortion borders. At 15,000 steps, the mean rose from **27.70 to 34.07 dB** (+6.37 dB). All 13 views improved. All 100 photos informed geometry. This comparison measures the combined effect of poses, lens calibration and initial points on rendering quality in one scene. It cannot establish physical camera accuracy.

## Wietrznia

* [Tomasz Nycz’s Wietrznia quarry](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763/images) supplied real DJI frames 6–13, 26–33, 53–60, 74–81, 100–107 and 118–125. We rotated alternate strips 180°, resized to 1536 × 1152 and removed metadata. The maximum horizontal GPS separation was about 309 m.
* The [offline replay and credits](../THIRD_PARTY_NOTICES.md#wietrznia) cover 48 views. LoopMap produced 159,984 seeds at 384 × 288. External OPENCV refinement rebuilt 19,838 SfM points. We trained MRNF for 15,000 steps to 1.4 million Gaussians.
* Core Ultra 7 265K, 64 GB, RTX 5070 12 GB. One run took 17.8 s for reconstruction, 11.5 s for refinement and 127.8 s for training. Each timer excludes prior file conversion. Rendering and encoding took another 9.9 s.

| Aerial, 12,000 steps | PSNR | Train + eval | Peak VRAM |
| --- | ---: | ---: | ---: |
| LoopMap | 24.66 dB | 35.79 s | 2038 MiB |
| Refine extrinsics only | 18.11 dB | 35.58 s | 2055 MiB |
| Refine cameras, keep points | 22.65 dB | 37.95 s | 2200 MiB |
| Rebuild points, GPS scale | 30.40 dB | 34.67 s | 2202 MiB |
| Rebuild points, relative scale | **30.40 dB** | 34.49 s | 2015 MiB |

We trained on 42 photos, holding out the fourth in each strip. All runs used the same high-resolution images scaled to 768 × 576. We averaged six RGB8 PSNRs on identical 704 × 512 center crops to exclude rectification borders. Long GPS baselines set the scale for the first four runs. The last used the plugin’s relative scale. Evaluation used OPENCV cameras. The plugin imports rectified images. Its image preparation and refinement took 18.75 s in a separate run.

### MAX2 experiment

| 12 timestamps | PSNR at 6,000 steps | Reconstruction | Peak VRAM |
| --- | ---: | ---: | ---: |
| Full sphere, six faces | 19.50 dB | 25.05 s | 6613 MiB |
| Seam-safe six (control) | 20.05 dB | 24.51 s | 6608 MiB |
| Seam-safe eight | 20.58 dB | 21.10 s | 7917 MiB |
| Eight plus RoMa | 20.62 dB | +18.08 s | 4203 MiB for matching |

We held out eight 80° views at seconds 3 and 9 and trained on 60 or 80 views. The eight-view layout covers less of the sphere and already scored 20.97 dB at 3,000 steps. RoMa added 11,697 points and defaults to off. Independent camera refinement scored 20.78 dB, dropping to 19.72 dB after restoring shared centers. Both remain experiments for 360° inputs.

Projection through LoopMap export uses medians of three runs in rotating order. Other stages ran once. VRAM samples include the desktop at 200 ms intervals. Both scenes used seed 42 and a 600,000 cap. Pose estimation used all images. Only training images supplied seed colors. This measures view reproduction without survey ground truth.

RoMa compares adjacent captures in the same direction when a view’s best neighbor has fewer than 20 geometrically consistent SIFT matches. Bidirectional matches need confidence ≥0.5, round-trip error ≤2 px, parallax >1°, reprojection error ≤1.5 px per view, positive depth and agreement within 15% of both depth predictions. Only pairs with at least 20 survivors contribute points.
