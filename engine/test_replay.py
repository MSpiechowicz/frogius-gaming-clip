from test_support import IsolatedTest
import json
from pathlib import Path
import tempfile
import os
from unittest.mock import patch
from types import SimpleNamespace
import subprocess as sp
import library, replay, studio, word_captions


class ReplayTests(IsolatedTest):
    def test_folder(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "Klipy i skróty"
            folder.mkdir()
            config = Path(work) / "settings.json"
            with patch.dict(os.environ, FROGIUS_CLIPS_CONFIG=str(config)):
                library.current()
                with patch(
                    "studio.sp.run",
                    return_value=SimpleNamespace(
                        returncode=0, stdout=str(folder) + "\n"
                    ),
                ):
                    self.assertEqual(studio.run({"op": "choose"}), str(folder))
                self.assertEqual(library.current(), folder)
                marker = folder / ".since"
                initial = marker.stat().st_mtime_ns
                library.choose(folder)
                self.assertEqual(marker.stat().st_mtime_ns, initial)
                self.assertEqual(json.loads(config.read_text())["output"], str(folder))

    def test_scene(self):
        with tempfile.TemporaryDirectory() as work:
            obs = Path(work)
            (obs / "logs").mkdir()
            (obs / "user.ini").write_text(
                "[Basic]\nSceneCollection=Frogius Gaming Left\n"
            )
            (obs / "logs/1.txt").write_text(
                "Switched to scene 'Coding'\nWrote replay buffer to '/a.mp4'\nSwitched to scene collection 'Frogius Gaming Right'\nUser switched to scene 'Gaming'\nWrote replay buffer to '/b.mp4'\n"
            )
            self.assertEqual(replay.scene_for("/a.mp4", obs), ("Coding", "left"))
            self.assertEqual(replay.scene_for("/b.mp4", obs), ("Gaming", "right"))
            (obs / "logs/2.txt").write_text(
                "User switched to scene 'Gaming'\n[mp4 output: 'adv_file_output'] Writing Hybrid MP4/MOV file '/c.mp4'...\n"
            )
            self.assertEqual(replay.scene_for("/c.mp4", obs), ("Gaming", "left"))

    def test_pixels(self):
        for side, x in [("left", 72), ("right", 1368)]:
            graph = replay.split_graph(side) + "[portrait]scale=108:192[out]"
            data = sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=blue:s=1920x1080:r=30,drawbox=x={x}:y=738:w=480:h=270:c=red:t=fill",
                    "-filter_complex",
                    graph,
                    "-map",
                    "[out]",
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            self.assertEqual(len(data), 108 * 192 * 3)
            self.assertGreater(data[54 * 3], 200)
            self.assertTrue(all(b > 200 for b in data[108 * 63 * 3 + 2 :: 3]))

    def test_wide_frame(self):
        # A wider frame fills the width; the camera grows into the rest, the camera box stays out.
        for side, x, frame in [
            ("left", 72, dict(x=570, w=1300)),
            ("right", 1368, dict(x=50, w=1300)),
        ]:
            graph = replay.split_graph(side, frame) + "[portrait]scale=108:192[out]"
            data = sp.check_output(
                [
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    f"color=blue:s=1920x1080:r=30,drawbox=x={x}:y=738:w=480:h=270:c=red:t=fill",
                    "-filter_complex", graph, "-map", "[out]", "-frames:v", "1",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ]
            )
            self.assertEqual(len(data), 108 * 192 * 3)
            split = replay.camera_height(frame) // 10
            self.assertEqual(split, 102)
            self.assertGreater(data[(108 * (split // 2) + 54) * 3], 200)
            self.assertTrue(all(r < 60 for r in data[108 * (split + 1) * 3 :: 3]))
        self.assertEqual(replay.camera_height(replay.DEFAULT_FRAME["left"]), 608)
        self.assertEqual(replay.camera_height(dict(x=0, w=1920)), 1312)
        self.assertFalse(replay.valid_frame(dict(x=1000, w=1000)))
        self.assertFalse(replay.valid_frame(dict(x=0, w=887)))

    def test_caption_style(self):
        settings = dict(
            font="Bangers", effect="pop", size=93, color="#112233", accent="#ff4400"
        )
        studio.run(dict(op="captionDefaults", style=settings))
        s = studio.caption_defaults()
        result = word_captions.captions(
            [SimpleNamespace(word="hello", start=0, end=0.5)], 608, s
        )
        self.assertIn("Bangers,93", result)
        self.assertIn("0044ff", result)
        self.assertIn("332211", result)
        self.assertIn("540,608", result)
        self.assertIn("fscx90", result)
        for effect in ("plain", "box", "single", "glow", "pop", "words"):
            sample = studio.run(dict(op="sample", style=dict(s, effect=effect)))
            self.assertTrue(sample.startswith("data:image/png;base64,"))
