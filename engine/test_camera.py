import os
import subprocess as sp
from unittest.mock import patch

from test_support import IsolatedTest
import camera
import config
import replay
import shorts


def ffmpeg(*args):
    sp.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


class TestCamera(IsolatedTest):
    def setUp(self):
        super().setUp()
        self.folder = self.root / "OBS" / "Camera"
        self.folder.mkdir(parents=True)
        config.update({"obs": {"camera": str(self.folder)}})
        self.cam = self.folder / "cam.mkv"
        self.camera_file(self.cam, seed=1)

    def camera_file(self, path, seed, vf="null"):
        ffmpeg(
            "-f", "lavfi", "-i",
            f"life=s=240x135:r=30:seed={seed}:ratio=0.3:mold=10,scale=1920:1080:flags=neighbor,{vf},format=yuv420p",
            "-t", 20, "-c:v", "libx264", "-preset", "ultrafast", path,
        )

    def recording(self, cam, side="left", delay=0.7):
        """A 1920x1080 scene with the camera overlay, delay seconds into the camera."""
        main = self.root / f"main-{side}.mp4"
        x = 72 if side == "left" else 1368
        ffmpeg(
            "-f", "lavfi", "-i", "color=blue:s=1920x1080:r=30:d=12", "-i", cam,
            "-f", "lavfi", "-i", "anullsrc", "-filter_complex",
            f"[1:v]trim=start={delay},setpts=PTS-STARTPTS,scale=480:270[c];[0][c]overlay={x}:738[v]",
            "-map", "[v]", "-map", "2:a", "-t", 12, "-c:v", "libx264", "-preset", "ultrafast", main,
        )
        # The camera ends 7.3 s after the recording, give or take a second of file-time noise.
        end = 1_800_000_000
        os.utime(cam, (end, end))
        os.utime(main, (end - 20 + delay + 12 + 0.8,) * 2)
        return main

    def match(self, main, side="left", cuts=((1, 8),)):
        return camera.match(main, 12, side, list(cuts), lambda p: False)

    def test_finds_offset_on_both_sides(self):
        for side in ("left", "right"):
            found = self.match(self.recording(self.cam, side), side)
            self.assertEqual(found["path"], str(self.cam))
            self.assertAlmostEqual(found["offsets"][0], 0.7, delta=1 / 30)

    def test_cut_past_the_camera_end_keeps_the_overlay(self):
        found = self.match(self.recording(self.cam), cuts=[(1, 8), (0, 30)])
        self.assertIsNone(found["offsets"][1])

    def test_unrelated_mirrored_and_still_cameras_are_rejected(self):
        main = self.recording(self.cam)
        for name, seed, vf in (("other", 7, "null"), ("mirror", 1, "hflip")):
            self.cam.unlink()
            self.camera_file(self.cam, seed, vf)
            os.utime(self.cam, (1_800_000_000,) * 2)
            self.assertIsNone(self.match(main), name)

    def test_far_or_busy_files_are_skipped(self):
        main = self.recording(self.cam)
        os.utime(self.cam, (1_800_000_000 + 600,) * 2)
        with patch.object(camera, "probe") as probe:
            self.assertIsNone(self.match(main))
        probe.assert_not_called()
        os.utime(self.cam, (1_800_000_000,) * 2)
        os.utime(main, None)
        os.utime(self.cam, None)
        with self.assertRaises(camera.Pending):
            camera.match(main, 12, "left", [(1, 8)], lambda p: True)

    def test_no_folder(self):
        config.update({"obs": {"camera": ""}})
        self.assertIsNone(camera.folder())
        self.assertIsNone(self.match(self.recording(self.cam)))

    def test_render_takes_the_camera_with_the_overlay_view(self):
        # The camera: red inside the region the overlay shows, green at its edges.
        cam = self.root / "red.mkv"
        ffmpeg(
            "-f", "lavfi", "-i", "color=green:s=1920x1080:r=30:d=1", "-f", "lavfi",
            "-i", "color=red:s=1792x1008:r=30:d=1", "-filter_complex", "[0][1]overlay=64:16",
            "-c:v", "libx264", "-preset", "ultrafast", cam,
        )
        main = self.recording(self.cam)
        for frame in (None, dict(x=570, w=1300)):
            out = self.root / "out.mp4"
            graph = replay.split_graph("left", frame, "1:v") + "[portrait]scale=108:192[o]"
            ffmpeg("-i", main, "-i", cam, "-filter_complex", graph, "-map", "[o]",
                   "-frames:v", 1, "-f", "rawvideo", "-pix_fmt", "rgb24", out)
            pixels = out.read_bytes()
            split = replay.camera_height(frame) // 10
            for row in (0, split - 1):
                for col in (0, 107):
                    r, g, b = pixels[(row * 108 + col) * 3 : (row * 108 + col) * 3 + 3]
                    self.assertGreater(r, 150, (frame, row, col))
                    self.assertLess(g, 100, (frame, row, col))
            r, g, b = pixels[((split + 5) * 108 + 54) * 3 : ((split + 5) * 108 + 54) * 3 + 3]
            self.assertGreater(b, 150)
        self.assertEqual(
            replay.split_graph("left"),
            replay.split_graph("left", None, None),
        )

    def test_render_with_camera_and_title(self):
        main = self.recording(self.cam)
        title = self.root / "title.png"
        ffmpeg("-f", "lavfi", "-i", "color=white:s=200x100", "-frames:v", 1, title)
        dest = self.root / "clip.mp4"
        calls = []
        real = sp.run

        def fake(cmd, *a, **k):
            if cmd[0] != "ffmpeg":
                return sp.CompletedProcess(cmd, 0)
            calls.append(cmd)
            return real(cmd, *a, **k)

        def title_png(*a, **k):
            dest.with_suffix(".png").write_bytes(title.read_bytes())
            return sp.CompletedProcess([], 0)

        with patch.object(shorts.models, "require"), patch.object(
            shorts.sp, "run", side_effect=lambda cmd, *a, **k: title_png() if "title.py" in str(cmd) else fake(cmd, *a, **k)
        ):
            shorts.render(main, dest, 1, 2, False, 1, portrait=True, side="left",
                          frame=replay.TIGHT_FRAME["left"], camera=(self.cam, 0.7))
            graph = calls[-1][calls[-1].index("-filter_complex") + 1]
            self.assertIn("[3:v]tpad=start_mode=clone:start_duration=0.000", graph)
            self.assertIn("[camera]fps=30,scale=1920:1080", graph)
            self.assertIn("[4:v]overlay", graph)
            self.assertTrue(dest.is_file())
            # A camera that started 1.5 s after the recording: its first frame is held.
            dest = self.root / "late.mp4"
            shorts.render(main, dest, 1, 2, False, 1, portrait=True, side="left",
                          frame=replay.TIGHT_FRAME["left"], camera=(self.cam, -1.5))
            cmd = calls[-1]
            self.assertEqual(cmd[cmd.index(str(self.cam)) - 2], "0.000")
            self.assertIn("start_duration=0.500", cmd[cmd.index("-filter_complex") + 1])
            self.assertTrue(dest.is_file())
