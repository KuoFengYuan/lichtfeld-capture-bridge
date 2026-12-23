# SPDX-License-Identifier: GPL-3.0-or-later
"""Local downloader tests. No network, credentials or model files required."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import download_weights as weights


class LocalWeights(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.target = self.folder / "example/test.pt"
        spec = ("example/repo", "revision", "test.pt", 3, hashlib.sha256(b"abc").hexdigest())
        for context in (patch.object(weights, "ROOT", self.folder),
                        patch.dict(weights.MODELS, {"example": spec})):
            context.start()
            self.addCleanup(context.stop)

    def test_pinned_download_and_reuse(self):
        def fetch(**kwargs):
            self.assertEqual(kwargs["revision"], "revision")
            self.assertTrue(kwargs["token"])
            self.assertEqual(kwargs["endpoint"], "https://huggingface.co")
            kwargs["local_dir"].mkdir()
            (kwargs["local_dir"] / kwargs["filename"]).write_bytes(b"abc")

        request = Mock(side_effect=fetch)
        with patch("builtins.print"):
            weights.download("example", request)
            weights.download("example", request)
        request.assert_called_once()

    def test_existing_mismatch_is_preserved(self):
        self.target.parent.mkdir()
        request = Mock()
        for data in (b"abcx", b"bad"):
            self.target.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                weights.download("example", request)
            self.assertEqual(self.target.read_bytes(), data)
        request.assert_not_called()
