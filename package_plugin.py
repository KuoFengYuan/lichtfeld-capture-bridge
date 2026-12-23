# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the plugin and its illustrated guides without inspecting local capture folders."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
PREVIEW = "docs/media/wietrznia.webp"
PREVIEW_URL = "https://raw.githubusercontent.com/KuoFengYuan/lichtfeld-capture-bridge/main/" + PREVIEW
GUIDES = {
    "docs/media/panel-guide.png": "e08ea42c5e4872fb8835ed429965d287e6e658ecb18e42a927788e506a770c51",
    "docs/media/panel-guide.zh-TW.png": "c79d69ccc0272d0350d5ae98a7cba61b0e58510b30d7cceaeed8ee4d258ef7bb",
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
                # Keep the larger public animation online.
                text = source.read_text(encoding="utf-8")
                out.writestr(entry, text.replace(f"]({PREVIEW})", f"]({PREVIEW_URL})"))
            else:
                out.write(source, entry)
    with ZipFile(destination) as check:
        if check.testzip() is not None:
            raise RuntimeError("Archive failed CRC verification")
    return destination


if __name__ == "__main__":
    print(build())
