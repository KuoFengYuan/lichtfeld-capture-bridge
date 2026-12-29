# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the plugin and its illustrated guides without inspecting local capture folders."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
PREVIEW_ROOT = "https://raw.githubusercontent.com/KuoFengYuan/lichtfeld-capture-bridge/main/"
PREVIEWS = {
    "docs/media/corridor-881.webp": "85cc24d74ac319f7c0f6cdab4fa7cd952298a81d5357bbc3b58534fea3f0a771",
    "docs/media/demo-360.webp": "a53cc23e28c62580cc70a1fad0218a6d18f012fb58ae35beb2807ec759f9cad5",
    "docs/media/indoor-405.webp": "635a37d97e91f43a8be5155958d24d8c2a3bc7733b4d02e799ffed048c0c0564",
    "docs/media/seating-100.webp": "2ead520bb6cb5f04afed3fd07c7dbbf2993dbed07f1e32d122762479acf08f9d",
    "docs/media/wietrznia.webp": "43007b4319b09a489926faf733fb9f2b2e52ac262c980156bc87630797eaadc5",
}
GUIDES = {
    "docs/media/panel-photos.png": "b8162c56d9b2386df54910dad20796978be8aabf83a548230fa9792915bf6cf4",
    "docs/media/panel-photos.zh-TW.png": "068d4fe41bcfc8ca681cdac2fdc00230194710733a0697f164409a02f020b6b4",
    "docs/media/panel-video.png": "aa8e86977c5f3a4d86dcd36f9f7bef4c0b2283f46a02e5b20ae1a8b1ae15ea86",
    "docs/media/panel-video.zh-TW.png": "8fcb3c95d53631415dde5337fb053e37d587b6a24e080a972b520e488c6d38ff",
    "docs/media/panel-360-photos.png": "1f9179c6d33e39bf3e31db1f01575340377c3f74776dba3eed6a394dbb47ca2d",
    "docs/media/panel-360-photos.zh-TW.png": "3cfec8fd9f7d8249b8ca7cc1c2f0827bb9b994b9e140ae48ef927cfa1dd60707",
    "docs/media/panel-360-video.png": "b67e9dccf245a9486650cad425b143be771d4115c61496756df6be8d3b0467a5",
    "docs/media/panel-360-video.zh-TW.png": "b0d206ce1834e5a28c390de25aee9064e4cc7d6a59d6ae27cae917fba9590d83",
    "docs/media/panel-progress.png": "c270cb3c6f8f5b17857a19487eebec71143871041607db2086c56099c60c6097",
    "docs/media/panel-progress.zh-TW.png": "8dc315e27e0913c28e982edf5cad390b55d8fdf4234745d97c38fd80052cf861",
    "docs/media/panel-ready.png": "b6ba7685c362c94306f050d8bd967cb8622a89e65247ec12e1300d419c2abc45",
    "docs/media/panel-ready.zh-TW.png": "421c175b22b95fd07b356d3765cd1a9e9eed93e3c2decc59538a664bc0f08a6b",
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
    "install.py", "models.py", "providers.py", "LICENSE", "package_plugin.py",
    "tests/test_geometry.py", "tests/test_batching.py", "tests/test_bridge.py", "tests/test_slam.py",
    "tests/test_panorama.py", "tests/test_panel.py", "tests/test_install.py", "tests/demo_provider.py", "tests/make_fixture.py",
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
