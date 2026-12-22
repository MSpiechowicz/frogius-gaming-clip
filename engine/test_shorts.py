from test_support import IsolatedTest
import tempfile
import unittest
from pathlib import Path

import numpy as np

import moments
import shorts


class TestWriting(IsolatedTest):
    def test_reader_does_not_block_writer_does(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "Replay.mp4"
            path.write_bytes(b"x")
            with path.open("rb"):
                self.assertFalse(shorts.writing(path))  # a player only reads
            with path.open("ab"):
                self.assertTrue(shorts.writing(path))  # OBS still writing
            self.assertFalse(shorts.writing(path))


class TestMoments(IsolatedTest):
    def test_quiet_stretches_get_cut_points(self):
        starts, ends = moments.boundaries([(10.0, 14.0, "hi")], 40)
        self.assertIn(9.7, starts)
        self.assertIn(14.5, ends)
        self.assertNotIn(10.0, starts)  # inside the sentence
        self.assertIn(30.0, starts)

    def test_action_beats_menus(self):
        n = 600
        action = np.full(n, -1.0)
        action[300:420] = 2.0  # a fight
        static = np.zeros(n)
        static[0:200] = 1.0  # inventory
        talk = np.zeros(n)
        loud = np.zeros(n)
        starts, ends = moments.boundaries([], n)
        found = moments.candidates(action, loud, talk, static, starts, ends, n)
        _, start, length = found[0]
        self.assertTrue(300 <= start and start + length <= 420)
        self.assertTrue(moments.MIN_LEN <= length <= moments.MAX_LEN)

    def test_lengths_stay_within_shorts_limits(self):
        n = 1000
        ones = np.ones(n)
        starts, ends = moments.boundaries([], n)
        found = moments.candidates(ones, ones, ones, 0 * ones, starts, ends, n)
        self.assertTrue(all(60 <= length <= 180 for _, _, length in found))

    def test_spread_skips_overlaps(self):
        found = [(3, 100, 60), (2, 120, 60), (1, 400, 90)]
        self.assertEqual(
            [a for _, a, _ in moments.spread(found, 2)], [100, 400]
        )


class TestConfiguredScan(IsolatedTest):
    def test_scans_configured_folders_with_custom_replay_prefix(self):
        import os
        from unittest.mock import patch
        import config

        first = self.root / "source-a"
        second = self.root / "source-b"
        out = self.root / "library"
        for folder in (first, second, out):
            folder.mkdir()
        config.update({"sources": [str(first), str(second)], "output": str(out),
                       "obs": {"replayPrefix": "Highlight "}})
        marker = out / ".since"
        marker.touch()
        os.utime(marker, (1, 1))
        recent = second / "Highlight 1.mp4"
        old = first / "recording.mkv"
        for file in (recent, old, second / "Replay 1.mp4"):
            file.touch()
            stamp = 10 if file == old else 95
            os.utime(file, (stamp, stamp))
        with patch("shorts.time.time", return_value=105), patch("shorts.generate") as generate:
            shorts.scan()
        self.assertEqual([call.args for call in generate.call_args_list], [(old, out), (recent, out)])


if __name__ == "__main__":
    unittest.main()
