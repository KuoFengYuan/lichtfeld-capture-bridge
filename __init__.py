# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio owns registration. Each load starts a fresh workflow."""

import lichtfeld as lf

from .panels.main_panel import CapturePanel
from .workflow import Workflow

flow = None


def on_load():
    global flow
    flow = Workflow()
    lf.register_class(CapturePanel)


def on_unload():
    global flow
    if flow is not None:
        flow.close()
        flow = None
    lf.unregister_class(CapturePanel)
