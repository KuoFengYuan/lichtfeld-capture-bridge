# Installation and input guide

English · [繁體中文](setup.zh-TW.md) · [Home](../README.md)

## Install

1. Use a [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) build with plugin API v1, panels and capabilities. The tested build was Linux x86-64. The native reconstruction route additionally uses `--slam`, `--slam-no-dense` and `--slam-equirectangular`.
2. From the repository root run `python3 package_plugin.py`. Extract the resulting ZIP under `~/.lichtfeld/plugins/`. Check for `lichtfeld_capture_bridge/pyproject.toml` directly inside that directory. On Windows use `%USERPROFILE%` as your home folder. Windows is untested.
3. Refresh **Plugin Marketplace** or restart Studio. Load **Capture Bridge**. The tab exists only while the plugin is loaded. Chinese language settings select Traditional Chinese controls, with English as the fallback. Tool diagnostics may remain in English.
4. For the Meta models, install and load [FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/SETUP.md). Review [terms](../THIRD_PARTY_NOTICES.md), obtain access and prepare the selected checkpoint. Keep it loaded. The bridge requests offline inference and never accepts agreements on your behalf.
5. To remove the tab, finish active imports or training, then unload the plugin. Close Studio before replacing files.

## Local checkpoints

Request access to [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately. After approval, download the matching revision. Select the file under **Local checkpoint (optional)** or leave the field empty to use the FeedForward cache. The panel keeps a separate path for each engine during the session.

| Engine | Suggested project path for the [pinned revision and SHA-256](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py) |
| --- | --- |
| LoopMap | `weights/loopmap/model.safetensors` |
| VGGT-Omega | `weights/vggt-omega/vggt_omega_1b_512.pt` |

Run these commands from the checkout. The downloader uses your [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) session, verifies file size and SHA-256 and preserves existing files. Add `--model loopmap` or `--model vggt-omega` to fetch one model.

```bash
python3 -m pip install 'huggingface_hub>=1.0'
hf auth login
python3 tools/download_weights.py
```

FeedForward validates local checkpoints. Git and the plugin ZIP exclude `weights/`. Keep authentication credentials in the Hugging Face credential store.

## Inputs

| Source | Requirements |
| --- | --- |
| Photos | At least two overlapping images taken from different positions. Use a consistent lens and number in capture order. JPEG tested. |
| Video | Single-track MP4, MOV, MKV or AVI. H.264 MP4 tested. Use **Track video in Studio Capture** for native playback tracking. Studio manages this separate session and may download depth weights. |
| 360 photos | Upright stitched 2:1 sequence, one extension, numeric order. Built-in engines use a 2048 × 1024 video intermediate. |
| 360 video | Upright stitched 2:1 video. Inspect the seam and confirm projection manually. |
| GoPro MAX2 | Select **360 video** and a compatible dual-track `.360`. Sampling starts at the beginning. |
| Insta360 X5 / X6 | Experimental `.insv` with calibration and companion files in place, **Studio SLAM** only. For model inference export a stitched MP4. |
| COLMAP dataset | Select a root with `images/` and nonempty cameras, images and points3D tables in `sparse/0/` or `sparse/`, all text or all binary. |

Choose a separate workspace. Each reconstruction gets a new folder. During import use an empty project. Training requires a separate click. Resolve output conflicts, invalid training options and lens distortion settings in Studio before starting. A failed or cancelled job may leave logs and partial results.

## Media tools

Use `ffprobe` for video inspection and panorama checks. For panorama sequences install `ffmpeg` with the image sequence reader, scaling and libx264. Override paths with `CAPTURE_BRIDGE_FFPROBE`, `CAPTURE_BRIDGE_FFMPEG` or `CAPTURE_BRIDGE_STUDIO`. Linux detects the running Studio executable.

MAX2 also requires Vulkan. Check that `ffmpeg -hide_banner -h filter=v360_vulkan` lists `gopromax` and `overlap`. You can place a projection-only build at `~/.local/share/lichtfeld-capture-bridge/ffmpeg` and keep the encoder on PATH. An explicit FFmpeg override must support both stages. If a vendor format fails, export a full stitched 2:1 MP4 from GoPro Player or Insta360 Studio.

## Development

Run `python3 -m unittest discover -s tests -v` and `python3 tools/check_project.py` from the checkout. Generate an 80-image sequence and a four-second H.264 clip locally with `python3 tests/make_fixture.py`. This requires [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) and FFmpeg with libx264. The script refuses to overwrite `test-data/local/synthetic/`. Use `runs/` for private results. Never commit or publish test data.
