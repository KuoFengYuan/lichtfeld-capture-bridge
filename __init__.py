# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio owns registration. Each load starts a fresh workflow."""

import lichtfeld as lf

from .panels.main_panel import CapturePanel
from .workflow import Workflow

flow = None


def _advance():
    # Studio can hide the tab while a reconstruction is running.
    if flow is not None and flow.busy:
        flow.tick(lf)
        if flow.state in ("working", "opening", "finishing"):
            # Keep polling worker progress when the panel is hidden and Studio is idle.
            lf.ui.request_redraw(CapturePanel.update_interval_ms / 1000)


def on_load():
    global flow
    flow = Workflow()
    lf.register_class(CapturePanel)
    lf.ui.add_tick_callback(_advance)


def on_unload():
    global flow
    if flow is not None:
        lf.ui.remove_tick_callback(_advance)
        flow.close()
        flow = None
    lf.unregister_class(CapturePanel)
