# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio capability example for the generated fixture only. No model weights."""

from pathlib import Path

NAME = "capture_bridge.v1.Synthetic wall"


def predict(request, cancel, status):
    """Use the known horizontal motion in tests/make_fixture.py."""
    if request["mode"] != "photos":
        raise ValueError("Select the generated synthetic/photos folder.")
    status("Preparing synthetic camera poses")
    folder = Path(request["source"])
    views = []
    for i in range(min(8, request["limit"])):
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        views.append(dict(image=folder / f"{i:05}.jpg", size=(960, 540),
                          pinhole=(720, 720, 480, 270), qvec=(1, 0, 0, 0),
                          tvec=(-4 * i * 3 / 720, 0, 0)))
    # One fronto-parallel plane at Z=3. Foreground patches are intentionally omitted.
    points = (((x - 480) / 240, (y - 270) / 240, 3, 128, 128, 128)
              for y in range(0, 540, 8) for x in range(0, 960, 8))
    return {"views": views, "points": points}


def register(host):
    host.plugins.register_capability(NAME, lambda args, ctx: {"worker": predict},
                                     description="Synthetic COLMAP handoff test", requires_gui=False)


def unregister(host):
    host.plugins.unregister_capability(NAME)
