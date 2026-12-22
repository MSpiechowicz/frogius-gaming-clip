"""Isolate editor settings and all user paths before the first config read."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class IsolatedTest(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cfg = self.root / "settings/config.json"
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.root),
            "XDG_CONFIG_HOME": str(self.root / ".config"),
            "FROGIUS_CLIPS_CONFIG": str(self.cfg),
        }))
