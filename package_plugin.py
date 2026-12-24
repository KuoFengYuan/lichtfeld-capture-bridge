# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the plugin and its illustrated guides without inspecting local capture folders."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
PREVIEW_ROOT = "https://raw.githubusercontent.com/KuoFengYuan/lichtfeld-capture-bridge/main/"
PREVIEWS = {
    "docs/media/corridor-881.webp": "6d3ff336c89ec33306ef42c50fc63224898ec77b38a6581cdb5e2feae62baf50",
    "docs/media/indoor-405.webp": "635a37d97e91f43a8be5155958d24d8c2a3bc7733b4d02e799ffed048c0c0564",
    "docs/media/seating-100.webp": "832761c1437cf5fa795b6605a3c5cc7d63d70059a09d7c9c90568894d207539d",
    "docs/media/wietrznia.webp": "43007b4319b09a489926faf733fb9f2b2e52ac262c980156bc87630797eaadc5",
}
GUIDES = {
    "docs/media/panel-guide.png": "d2233a159b94cd2ae8125e11ba84f388c7db52160a37e07f6227399172f10705",
    "docs/media/panel-guide.zh-TW.png": "60c81dac8d8645fab1126e764aeb7ae879974efdb6afa9159587b23637ef3f75",
    "docs/media/panel-video.png": "eb0fc40bf507631791259a44d6dfd59cdb40db4a901a4dbc77c38efaa4b7c553",
    "docs/media/panel-video.zh-TW.png": "813647211f8420446de3c5d2126dfd3524d4b8a621a3a698edb41cc440d7ddc3",
}
FILES = (
    *GUIDES,
    "pyproject.toml", "__init__.py", "bridge.py", "reconstruction.py", "workflow.py",
    "panels/__init__.py", "panels/main_panel.py", "panels/localization.py",
    "worker/__init__.py", "worker/checkpoints.py", "worker/predict.py", "worker/batching.py", "worker/sequence.py", "worker/geometry.py",
    "worker/enhance.py", "worker/native_refine.py",
    "models.py", "providers.py", "LICENSE", "package_plugin.py",
    "tests/test_geometry.py", "tests/test_batching.py", "tests/test_bridge.py", "tests/test_panel.py", "tests/demo_provider.py", "tests/make_fixture.py",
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
