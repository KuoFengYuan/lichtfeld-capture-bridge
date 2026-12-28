# SPDX-License-Identifier: GPL-3.0-or-later
"""Check bilingual navigation, source references and the plugin distribution."""

from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from package_plugin import FILES, GUIDES, PREVIEWS, PREVIEW_ROOT, build

PRIVATE = {"test-data", "runs", "weights", "sparse", "local"}


def check_index():
    if not (ROOT / ".git").exists():
        return
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8")
    # Only reviewed media with a known digest may appear in Git.
    reviewed = {**PREVIEWS, **GUIDES}
    if not reviewed.keys() <= set(tracked.split("\0")):
        raise ValueError("A README image is missing from Git.")
    media = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".mov", ".mp4",
             ".avi", ".mkv", ".360", ".insv", ".mcap", ".ply", ".bin", ".npz", ".npy",
             ".safetensors", ".pt", ".pth", ".licht", ".zip", ".jsonl"}
    for entry in tracked.split("\0"):
        if entry in reviewed:
            source = ROOT / entry
            staged = subprocess.check_output(["git", "show", ":" + entry], cwd=ROOT)
            if (source.is_symlink() or sha256(staged).hexdigest() != reviewed[entry]
                    or source.read_bytes() != staged):
                raise ValueError(f"Review the public image before changing its checksum: {entry}")
            continue
        path = Path(entry.lower())
        if (PRIVATE.intersection(path.parts) or path.suffix in media
                or any(part.endswith(".lichtfeld") for part in path.parts)):
            raise ValueError("Remove private inputs, checkpoints and generated data from Git.")


def links(page, counterpart):
    markdown = re.sub(r"```.*?```|`[^`\n]*`", "", page.read_text(encoding="utf-8"), flags=re.S)
    targets = re.findall(r'\]\(([^)]+)\)', markdown)
    targets.extend(re.findall(r'<(?:a|img)\s+(?:href|src)="([^"]+)"', markdown))
    if counterpart.name not in targets:
        raise ValueError(f"{page.name} must link to {counterpart.name}")
    sources = set()
    for target in targets:
        if target.startswith("https://"):
            sources.add(target)
            continue
        filename, _, fragment = target.partition("#")
        local = (page.parent / filename).resolve() if filename else page
        if not local.is_relative_to(ROOT) or not local.is_file():
            raise ValueError(f"Broken link in {page.name}: {target}")
        if fragment and local.suffix == ".md":
            titles = re.findall(r"^#{1,6} (.+)$", local.read_text(encoding="utf-8"), re.M)
            anchors = {re.sub(r"[^\w -]", "", h.lower()).strip().replace(" ", "-") for h in titles}
            if fragment not in anchors:
                raise ValueError(f"Missing heading in {page.name}: {target}")
        if page.name.startswith("AGENTS") or (page.name.startswith("README") and target in PREVIEWS):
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
        for name in ("README.md", "README.zh-TW.md"):
            page = archive.read("lichtfeld_capture_bridge/" + name).decode("utf-8")
            for path in GUIDES:
                same_language = path.endswith(".zh-TW.png") == name.endswith(".zh-TW.md")
                if same_language != (f'src="{path}"' in page):
                    raise ValueError(f"Check the panel guide language in {name}: {path}")
            for path in PREVIEWS:
                if f"]({PREVIEW_ROOT}{path})" not in page or f"]({path})" in page:
                    raise ValueError(f"Missing online preview {path} in packaged {name}")
        for name, digest in GUIDES.items():
            if sha256(archive.read("lichtfeld_capture_bridge/" + name)).hexdigest() != digest:
                raise ValueError(f"Unexpected panel guide: {name}")
        for entry in archive.infolist():
            path = Path(entry.filename)
            if (path.parts[0] != "lichtfeld_capture_bridge" or ".." in path.parts
                    or PRIVATE.intersection(path.parts)
                    or (path.suffix not in (".py", ".toml", ".md", ".rml", ".rcss") and path.name != "LICENSE"
                        and entry.filename.removeprefix("lichtfeld_capture_bridge/") not in GUIDES)):
                raise ValueError(f"Unexpected package entry: {path}")
        print(f"Verified {len(pages)} documentation pairs and {len(archive.infolist())} package files.")


if __name__ == "__main__":
    main()
