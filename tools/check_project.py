# SPDX-License-Identifier: GPL-3.0-or-later
"""Check bilingual navigation, source references and the plugin distribution."""

from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from package_plugin import FILES, build

PRIVATE = {"test-data", "runs", "weights", "sparse", "local"}


def check_index():
    if not (ROOT / ".git").exists():
        return
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8")
    media = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".mov", ".mp4",
             ".avi", ".mkv", ".360", ".insv", ".mcap", ".ply", ".bin", ".npz", ".npy",
             ".safetensors", ".pt", ".pth", ".licht", ".zip", ".jsonl"}
    for entry in tracked.split("\0"):
        path = Path(entry.lower())
        if PRIVATE.intersection(path.parts) or path.suffix in media:
            raise ValueError("Remove private inputs, checkpoints and generated data from Git.")


def links(page, counterpart):
    markdown = re.sub(r"```.*?```|`[^`\n]*`", "", page.read_text(encoding="utf-8"), flags=re.S)
    targets = re.findall(r'\]\(([^)]+)\)', markdown)
    if counterpart.name not in targets:
        raise ValueError(f"{page.name} must link to {counterpart.name}")
    sources = set()
    for target in targets:
        if target.startswith("https://"):
            sources.add(target)
            continue
        local = (page.parent / target.split("#")[0]).resolve()
        if not local.is_relative_to(ROOT) or not local.is_file():
            raise ValueError(f"Broken link in {page.name}: {target}")
        if page.name.startswith("AGENTS"):
            continue
        if local.relative_to(ROOT).as_posix() not in FILES:
            raise ValueError(f"Missing archive target: {target}")
    return sources


def main():
    check_index()
    pages = ("README", "AGENTS", "THIRD_PARTY_NOTICES", "docs/design", "docs/setup")
    for name in pages:
        english, chinese = ROOT / f"{name}.md", ROOT / f"{name}.zh-TW.md"
        difference = links(english, chinese) ^ links(chinese, english)
        if difference:
            raise ValueError(f"{name} source links differ: {sorted(difference)}")
    with ZipFile(build()) as archive:
        for entry in archive.infolist():
            path = Path(entry.filename)
            if (path.parts[0] != "lichtfeld_capture_bridge" or ".." in path.parts
                    or PRIVATE.intersection(path.parts)
                    or (path.suffix not in (".py", ".toml", ".md") and path.name != "LICENSE")):
                raise ValueError(f"Unexpected package entry: {path}")
        print(f"Verified {len(pages)} documentation pairs and {len(archive.infolist())} package files.")


if __name__ == "__main__":
    main()
