# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the plugin and its illustrated guides without inspecting local capture folders."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
PREVIEW_ROOT = "https://raw.githubusercontent.com/KuoFengYuan/lichtfeld-capture-bridge/main/"
PREVIEWS = {
    "docs/media/corridor-881.webp": "85cc24d74ac319f7c0f6cdab4fa7cd952298a81d5357bbc3b58534fea3f0a771",
    "docs/media/indoor-405.webp": "635a37d97e91f43a8be5155958d24d8c2a3bc7733b4d02e799ffed048c0c0564",
    "docs/media/seating-100.webp": "832761c1437cf5fa795b6605a3c5cc7d63d70059a09d7c9c90568894d207539d",
    "docs/media/wietrznia.webp": "43007b4319b09a489926faf733fb9f2b2e52ac262c980156bc87630797eaadc5",
}
GUIDES = {
    "docs/media/panel-guide.png": "6ebd43ea520909a1482b73cefb1fcde64a57a4e9bcdef0819a0d95c9fd39e8d8",
    "docs/media/panel-guide.zh-TW.png": "b89791f841dc3347761af2960ac19813992ef1c348101235c6e63de75462a217",
    "docs/media/panel-video.png": "cf357994a281c9c476b69846c7b4f95088e62b9003dcfffb1e2548f75f9a4cd1",
    "docs/media/panel-video.zh-TW.png": "25d3c799118f70e5b0ece2d0816f973b451533eb8639080d3d4a794226ffeaf9",
    "docs/media/panel-slam.png": "06a5908ae467ace5e82738301dbcd96c1fd24a99c1f4ffa8e2c39789906f3385",
    "docs/media/panel-slam.zh-TW.png": "30724777d63053d381bf4ba92be2ca412f64f5bd597a65d94a2f76649e76f69e",
}
FILES = (
    *GUIDES,
    "pyproject.toml", "__init__.py", "bridge.py", "reconstruction.py", "workflow.py",
    "commands.py", "job_files.py", "capture_media.py", "slam.py", "slam_progress.py", "preview.py",
    "panels/main_panel.rml", "panels/main_panel.rcss", "panels/main_panel.theme.rcss",
    "panels/__init__.py", "panels/main_panel.py", "panels/estimate.py", "panels/summary.py", "panels/localization.py",
    "worker/__init__.py", "worker/checkpoints.py", "worker/predict.py", "worker/image_io.py",
    "worker/planning.py", "worker/batching.py", "worker/sequence.py", "worker/geometry.py",
    "worker/enhance.py", "worker/native_refine.py", "worker/panorama.py", "worker/rig.py",
    "worker/calibration.py", "worker/depth_fusion.py", "worker/prior.py", "worker/progress.py",
    "models.py", "providers.py", "LICENSE", "package_plugin.py",
    "tests/test_geometry.py", "tests/test_batching.py", "tests/test_bridge.py", "tests/test_slam.py",
    "tests/test_panorama.py", "tests/test_panel.py", "tests/demo_provider.py", "tests/make_fixture.py",
    "README.md", "README.zh-TW.md", "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.zh-TW.md",
    "docs/design.md", "docs/design.zh-TW.md", "docs/setup.md", "docs/setup.zh-TW.md",
)


def build():
    destination = ROOT / "dist/lichtfeld_capture_bridge.zip"
    destination.parent.mkdir(exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as out:
        for name in FILES:
            source = ROOT / name
            if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
                raise ValueError(name)
            entry = "lichtfeld_capture_bridge/" + name
            if name in GUIDES:
                data = source.read_bytes()
                if sha256(data).hexdigest() != GUIDES[name]:
                    raise ValueError(f"Review the panel guide before updating its checksum: {name}")
                out.writestr(entry, data)
            elif name in ("README.md", "README.zh-TW.md"):
                # Keep animations out of the plugin archive.
                text = source.read_text(encoding="utf-8")
                for path in PREVIEWS:
                    text = text.replace(f"]({path})", f"]({PREVIEW_ROOT}{path})")
                out.writestr(entry, text)
            else:
                out.write(source, entry)
    with ZipFile(destination) as check:
        if check.testzip() is not None:
            raise RuntimeError("Archive failed CRC verification")
    return destination


if __name__ == "__main__":
    print(build())
