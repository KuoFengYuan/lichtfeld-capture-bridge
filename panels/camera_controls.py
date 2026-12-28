# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera selection, recording preview and stop control for the capture panel."""

import lichtfeld as lf

from ..camera import CameraList, Recording


class CameraControls:
    def __init__(self):
        self.cameras = CameraList()
        self.camera = self.format = None
        self.fps = 30
        self._frame, self._stamp = (0, 0, 0), None

    @property
    def scanning(self):
        return self.cameras.scanning

    @property
    def name(self):
        return self.camera.name if self.camera else ""

    def settings(self):
        return self.camera, self.format, self.fps

    def layout(self, recording):
        """Studio retains widgets by row, so name every state that adds or removes one."""
        return (self.name, self.scanning, len(self.cameras.items),
                bool(recording and recording.active), bool(recording and recording.path))

    def plan(self, tr):
        if not self.camera or not self.format:
            return tr("Choose a camera.")
        return f"{self.format.width} × {self.format.height} · {self.fps} fps"

    def request(self):
        return Recording(self.camera, self.format, self.fps)

    def fields(self, ui, tr):
        """List cameras without blocking Studio. Return an empty source until one can record."""
        found = self.cameras
        if not found.scanned:
            found.scan()
        if found.scanning:
            ui.text_wrapped(tr("Looking for cameras"))
            return ""
        ready = False
        if found.items:
            ids = [camera.id for camera in found.items]
            index = ids.index(self.camera.id) if self.camera and self.camera.id in ids else 0
            _, index = ui.combo(tr("Camera"), index, [camera.name for camera in found.items])
            self.camera = found.items[index]
            ready = self.format_fields(ui, tr, self.camera.formats)
        else:
            self.camera = self.format = None
            ui.text_wrapped(tr(found.error) if found.error
                            else tr("No camera found. Connect one, then refresh the list."))
        if ui.button(tr("Refresh cameras")):
            found.scan()
        return "Live camera" if ready else ""

    def format_fields(self, ui, tr, formats):
        if not formats:
            self.format = None
            ui.text_wrapped(tr("Cannot read this camera's formats. Check its permissions and close other camera apps."))
            return False
        choice = self.format if self.format in formats else self.camera.default
        _, index = ui.combo(tr("Format"), formats.index(choice), [item.label for item in formats])
        self.format = formats[index]
        fastest = min(60, max(5, round(self.format.max_fps))) if self.format.max_fps else 60
        _, self.fps = ui.slider_int(tr("Camera FPS"), min(self.fps, fastest), min(5, fastest - 1), fastest)
        return True

    def labels(self, tr):
        return dict(submit_label=tr("Record and reconstruct"), preview_label=tr("Record and track"),
                    preview_hint=tr("Record first. Tracking starts in Studio Capture when you stop recording."))

    def recording(self, ui, flow, tr):
        """While the camera runs, show its picture and a stop button that keeps the recording."""
        active = flow.recording
        if flow.state != "working" or not active or not active.active or flow.cancel.is_set():
            self.release_frame()
            return
        if active.preview:
            self.show_frame(ui, active.preview)
        if not active.stop.is_set() and ui.button_styled(tr("Stop recording"), "primary", (-1, 0)):
            active.stop.set()

    def saved(self, ui, flow, tr):
        """A recording cannot be repeated, so offer it again after a failure or a handoff."""
        self.release_frame()
        if not flow.recording or not flow.recording.path:
            return ""
        ui.text_wrapped(tr("The last recording is saved."))
        if not ui.button(tr("Open recording as Video")):
            return ""
        path, flow.recording = str(flow.recording.path), None
        flow.message = "Source or settings changed."
        return path

    def show_frame(self, ui, path):
        """Show the latest preview. A missing or half-written JPEG keeps the previous frame."""
        try:
            stamp = path.stat().st_mtime_ns
            if stamp != self._stamp and path.read_bytes()[-2:] == b"\xff\xd9":
                texture = lf.ui.load_image_texture(str(path))
                if texture[0]:
                    self.release_frame()
                    self._frame = texture
                self._stamp = stamp
            if self._frame[0]:
                ui.image(self._frame[0], (float(self._frame[1]), float(self._frame[2])))
        except (AttributeError, OSError, RuntimeError, TypeError):
            pass  # The picture is optional. The stop button below it must always appear.

    def release_frame(self):
        if self._frame[0]:
            lf.ui.release_texture(self._frame[0])
        self._frame, self._stamp = (0, 0, 0), None
