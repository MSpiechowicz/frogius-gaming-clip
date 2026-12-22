import io
import json
import os
from unittest.mock import patch

import config
import models
import studio
from test_support import IsolatedTest


class ModelTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(config, "ENGINE", self.root / "engine"))
        self.base = config.models_dir()
        self.prefix = models._safe(self.base, "qwen")
        self.dest = self.base / models.QWEN

    def test_status_progress_and_fallback(self):
        items = studio.run(dict(op="models_status"))
        self.assertEqual([item["id"] for item in items], ["whisper", "qwen", "mmproj", "llama"])
        self.assertFalse(items[-1]["downloadable"])
        self.assertIn("--llama", items[-1]["hint"])
        self.assertFalse(items[1]["installed"])
        with self.assertRaisesRegex(ValueError, "Settings → Local models"):
            models.require("qwen")
        progress = self.prefix.with_suffix(".json")
        for raw in ("{", "[]", '{"bytes": -1,"state":"downloading"}'):
            progress.write_text(raw)
            self.assertEqual(models.status("qwen")["state"], "idle")
        progress.write_text(json.dumps(dict(state="downloading", bytes=11, total=55, error=None)))
        item = models.status("qwen")
        self.assertEqual((item["state"], item["bytes"], item["total"]), ("downloading", 11, 55))
        for filename in models.CATALOGUE["whisper"][2].values():
            path = config.ENGINE / ".local" / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"a")
        self.assertTrue(models.status("whisper")["installed"])
        models.manage("remove", "whisper")
        self.assertTrue(path.exists())

    def test_range_and_restart(self):
        for status in (206, 200):
            part = models._part(self.dest)
            part.write_bytes(b"abc")
            response = io.BytesIO(b"def" if status == 206 else b"abcdef")
            response.status = status
            response.headers = {"Content-Range": "bytes 3-5/6", "Content-Length": "6"}
            with patch("models.request.urlopen", return_value=response) as urlopen:
                self.assertTrue(models._download(self.base, "qwen", self.prefix))
                self.assertEqual(urlopen.call_args.args[0].get_header("Range"), "bytes=3-")
            self.assertEqual(self.dest.read_bytes(), b"abcdef")
            self.assertFalse(part.exists())
            self.assertEqual(models.status("qwen")["state"], "done")
            self.assertEqual(models.status("qwen")["bytes"], 6)
            models.manage("remove", "qwen")

    def test_incomplete_download(self):
        response = io.BytesIO(b"test")
        response.status = 200
        response.headers = {"Content-Length": "5"}
        with patch("models.request.urlopen", return_value=response):
            self.assertFalse(models._download(self.base, "qwen", self.prefix))
        self.assertFalse(self.dest.exists())
        self.assertTrue(models._part(self.dest).exists())
        self.assertEqual(models.status("qwen")["state"], "error")

    def test_lock_cancel_and_safe_remove(self):
        with patch("models.sp.Popen") as launch:
            studio.run(dict(op="model_download", id="qwen"))
            self.assertTrue(launch.call_args.kwargs["start_new_session"])
        fd = models._lock(self.prefix)
        try:
            with self.assertRaises(ValueError):
                models.manage("download", "qwen")
            models.manage("cancel", "qwen")
            self.assertTrue(self.prefix.with_suffix(".cancel").is_file())
        finally:
            os.close(fd)
        other = self.base / "other"
        other.write_bytes(b"other")
        self.dest.write_bytes(b"test")
        models.manage("remove", "qwen")
        self.assertFalse(self.dest.exists())
        self.assertTrue(other.is_file())
        (self.base / "whisper").symlink_to(self.root, target_is_directory=True)
        for key in ("../other", "llama", "whisper"):
            with self.assertRaises(ValueError):
                models.manage("remove", key)
