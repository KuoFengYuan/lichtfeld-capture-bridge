# Installation and input guide

English · [繁體中文](setup.zh-TW.md) · [Home](../README.md)

## Install

1. Use a [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) build with plugin API v1, panels and capabilities. The tested build was Linux x86-64. For Meta models only, review the [terms](../THIRD_PARTY_NOTICES.md), prepare a separate Python environment below and confirm the selected model's terms in the panel. Confirmation is per engine for the current session.
5. To remove the tab, finish active imports or training, then unload the plugin. Close Studio before replacing files.

## Local models

Use a dedicated CUDA environment outside Studio. The Linux example uses Python 3.12 and [PyTorch](https://pytorch.org/get-started/locally/) for CUDA 12.8. Install only the official model packages you plan to run. The shared dependency list supplies a single headless OpenCV build for both.

```bash
python3.12 -m venv ~/.local/share/lichtfeld-capture-bridge/venv
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'numpy<2' 'scipy<1.16' 'opencv-python-headless<4.12' pillow einops safetensors 'huggingface_hub>=1.0'
python -m pip install --no-deps git+https://github.com/facebookresearch/loopmap.git@551a64e4ec9ec6f1b6e22516589888ed719cee05
python -m pip install --no-deps git+https://github.com/facebookresearch/vggt-omega.git@48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
```

Set `CAPTURE_BRIDGE_PYTHON` to an absolute Python executable before launching Studio if you use another environment. The worker takes local files only. Reduce the frame limit on smaller GPUs. See the job's `model.log` for diagnostics.

### Local checkpoints

Request access to [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately. From the checkout, use your [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) login after approval.

| Official file | Checkout path |
| --- | --- |
| [LoopMap](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/model.safetensors) | `weights/loopmap/model.safetensors` |
| [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/vggt_omega_1b_512.pt) | `weights/vggt-omega/vggt_omega_1b_512.pt` |

```bash
hf auth login
python tools/download_weights.py --model loopmap
export CAPTURE_BRIDGE_WEIGHTS="$PWD/weights"
```

Use `--model vggt-omega` for Omega or omit the flag for both. The downloader preserves existing files. The downloader and bridge check size and SHA-256 against [official file metadata](../worker/checkpoints.py). Git and the ZIP exclude weights and credentials. Launch Studio from the same shell or choose the file under **Checkpoint**. A blank path uses `CAPTURE_BRIDGE_WEIGHTS`, falling back to `weights/` inside the installed plugin.

## Select a range

For example, choose **360 video → LoopMap → Avoid MAX2 seams** with the original MAX2 file. Confirm **Research use**. Set **Start (s)** to 1, **Sample FPS** to 1 and **Frame limit** to 12 for a requested span of 1–12 seconds. That produces up to 96 views. Use 2 fps for faster motion and more overlap. Frame count, sampling rate and remaining footage determine the actual span. For MAX2, reaching a later start time can require decoding earlier frames. Choose another starting time to process a different part of a long recording. Each job has its own coordinates.

**Reconstruct** displays elapsed time, view counts, the current stage and six recent events. The nine steps indicate milestones. GPU inference shows the elapsed time without estimating time remaining. See `model.log` for local worker events and diagnostics. If VRAM runs out, finish other GPU workloads and reduce the frame limit. The bridge switches to a smaller grid above 24 views, so reducing to 24 may increase resolution.

## Inputs

| Source | Requirements |
| --- | --- |
| Photos | At least two overlapping images taken from different positions. Use a consistent lens and number in capture order. JPEG tested. |
| Video | Single-track MP4, MOV, MKV or AVI. H.264 MP4 tested. Use **Track video in Studio Capture** for native playback tracking. Studio manages this separate session and may download depth weights. |
| 360 photos | Upright stitched 2:1 images in numeric order. Studio SLAM needs one extension and uses a video intermediate. |
| 360 video | Upright stitched 2:1 video. Inspect the seam and confirm projection manually. |
| GoPro MAX2 | Select **360 video** and a compatible dual-track `.360`. Set **Start (s)** for either local model. Studio SLAM and custom providers start at the beginning. |
| Insta360 X5 / X6 | Experimental `.insv` with calibration and companion files in place, **Studio SLAM** only. For model inference export a stitched MP4. |
| COLMAP dataset | Select a root with `images/` and nonempty cameras, images and points3D tables in `sparse/0/` or `sparse/`, all text or all binary. |

Choose a separate workspace. Each reconstruction gets a new folder. During import use an empty project. Training requires a separate click. Resolve output conflicts, invalid training options and lens distortion settings in Studio before starting. A failed or cancelled job may leave logs and partial results.

## Media tools

Use `ffprobe` for video inspection and panorama checks. For video sampling install FFmpeg. For Studio SLAM panorama sequences install `ffmpeg` with the image sequence reader, scaling and libx264. Override paths with `CAPTURE_BRIDGE_FFPROBE`, `CAPTURE_BRIDGE_FFMPEG` or `CAPTURE_BRIDGE_STUDIO`. Linux detects the running Studio executable.

MAX2 also requires Vulkan. Check that `ffmpeg -hide_banner -h filter=v360_vulkan` lists `gopromax` and `overlap`. You can place a projection-only build at `~/.local/share/lichtfeld-capture-bridge/ffmpeg` and keep the encoder on PATH. An explicit FFmpeg override must support both stages. If a vendor format fails, export a full stitched 2:1 MP4 from GoPro Player or Insta360 Studio.

## Development

Run `python3 -m unittest discover -s tests -v` and `python3 tools/check_project.py` from the checkout. Generate an 80-image sequence and a four-second H.264 clip locally with `python3 tests/make_fixture.py`. This requires [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) and FFmpeg with libx264. The script refuses to overwrite `test-data/local/synthetic/`. Use `runs/` for private results. Never commit or publish test data.
