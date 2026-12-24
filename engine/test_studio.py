from test_support import IsolatedTest
import tempfile
from unittest.mock import patch
from pathlib import Path
import subprocess as sp
import studio
import config
import models


class TestStudio(IsolatedTest):
    def setUp(self):
        super().setUp()
        config.update({"output": str(self.root)})
        folder = self.root / "Replay test"
        folder.mkdir()
        (folder / "cuts.json").write_text("[]")
        self.p = folder / "1-od-0s.mp4"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=blue:s=180x320:r=10",
                "-f",
                "lavfi",
                "-i",
                "sine",
                "-t",
                "1",
                "-c:v",
                "libx264",
                self.p,
            ],
            check=True,
        )
        self.row = studio.run({"op": "list"})[0]
        self.req = dict(
            id=self.row["id"],
            edit=dict(self.row["edit"], start=0.1, end=0.8, logo="right"),
        )

    def test_publication_marks(self):
        self.assertEqual(self.row["published"], {"YouTube": False, "TikTok": False})
        self.assertTrue(config.load()["hidePublished"])
        row = studio.run(dict(self.req, op="published", channels={"YouTube": True, "TikTok": True}))
        self.assertEqual(row["published"], {"YouTube": True, "TikTok": True})
        self.assertEqual(len(row["history"]), 2)
        row = studio.run(dict(self.req, op="published", channels={"TikTok": False}))
        self.assertEqual(studio.run({"op": "list"})[0]["published"], {"YouTube": True, "TikTok": False})
        self.assertEqual(len(row["history"]), 3)
        for bad in ({}, {"Vimeo": True}, {"YouTube": 1}, None):
            with self.assertRaises(ValueError):
                studio.run(dict(self.req, op="published", channels=bad))
        studio.settings_set({"hidePublished": False})
        self.assertFalse(config.load()["hidePublished"])
        with self.assertRaises(ValueError):
            studio.settings_set({"hidePublished": "no"})

    def test_default_positions_on_new_and_saved_clips(self):
        defaults = dict(logo=dict(x=0, y=1400), captions=dict(y=900),
                        title=dict(x=70, y=42, size=80))
        studio.settings_set({"defaults": defaults})
        self.assertEqual(studio.logo_pos(dict(logo="right", logoPos=None)), (0, 1400))
        self.assertEqual(studio.caption_y(self.p, dict(captionY=None)), 900)
        row = studio.run({"op": "list"})[0]
        edit = row["edit"]
        self.assertEqual(row["initial"], edit)
        self.assertEqual(edit["captionY"], 900)
        self.assertEqual(edit["logoPos"], defaults["logo"])
        self.assertEqual(edit["titleStyle"], {**studio.title_overlay.DEFAULT, **defaults["title"]})

        studio.run(dict(self.req, op="save", edit=edit))
        studio.settings_set({"defaults": dict(logo=dict(x=100, y=10), captions=dict(y=440),
                                              title=dict(x=50, y=67, size=92))})
        self.assertEqual(studio.run({"op": "list"})[0]["edit"], edit)
        self.assertEqual(studio.logo_pos(edit), (0, 1400))
        self.assertEqual(studio.caption_y(self.p, edit), 900)
        self.assertEqual(studio.title_overlay.style_for(edit), edit["titleStyle"])

    def test_generated_custom_logo_can_be_moved_without_duplication(self):
        studio.settings_set({"defaults": {"logo": dict(x=100, y=1200)}})
        dest = self.p.with_name("2-od-0s.mp4")
        studio.shorts.render(self.p, dest, 0, 0.4, False, 1, portrait=True, titled=False)
        rows = studio.run({"op": "list"})
        self.assertEqual(len(rows), 2)
        row = next(r for r in rows if r["path"] == str(dest))
        self.assertTrue(row["unbranded"])
        edit = dict(row["edit"], logoPos=dict(x=100, y=600))
        result = studio.run(dict(op="export", id=row["id"], edit=edit))

        def logo_pixels(path, y):
            rgb = sp.check_output([
                "ffmpeg", "-v", "error", "-i", path, "-frames:v", "1",
                "-vf", f"crop=150:150:100:{y}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
            ])
            return sum(g > 100 for g in rgb[1::3])

        self.assertGreater(logo_pixels(dest, 1200), 500)
        self.assertEqual(logo_pixels(result["export"], 1200), 0)
        self.assertGreater(logo_pixels(result["export"], 600), 500)

    def test_export_with_subtitles(self):
        if not models.installed("whisper"):
            self.skipTest("Requires a local Whisper model")
        edit = dict(self.req["edit"], subtitles=True, overlay=True, title="Test")
        row = studio.run(dict(self.req, op="export", edit=edit))
        self.assertGreater(Path(row["export"]).stat().st_size, 0)

    def test_corrected_captions_after_trim(self):
        words = [
            dict(word="Przed", start=0, end=0.1),
            dict(word="Żaba", start=0.1, end=0.3),
            dict(word="", start=0.3, end=0.4),
            dict(word="Gra", start=0.4, end=1),
        ]
        edit = dict(self.req["edit"], subtitles=True, words=words)
        studio.run(dict(self.req, op="save", edit=edit))
        saved = studio.run({"op": "list"})[0]["edit"]
        self.assertEqual(saved["words"], words)
        data = studio.run(dict(self.req, op="captionPreview", edit=saved))
        frames = data["frames"]
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0]["start"], 0)
        self.assertEqual(frames[-1]["end"], 0.7)
        self.assertNotEqual(frames[0]["url"], frames[1]["url"])
        work = self.root / "render"
        work.mkdir()
        studio.export(self.p, saved, work)
        script = (work / "subs.ass").read_text()
        self.assertIn("ŻABA", script)
        self.assertNotIn("PRZED", script)
        self.assertIn("0:00:00.70", script)

    def test_deleted_words_stay_deleted(self):
        word = dict(word="Gra", start=0.1, end=0.4)
        for words in ([word], []):
            edit = dict(self.req["edit"], subtitles=True, words=words)
            studio.run(dict(self.req, op="save", edit=edit))
            saved = studio.run({"op": "list"})[0]["edit"]
            self.assertEqual(saved["words"], words)
            preview = studio.run(dict(self.req, op="captionPreview", edit=saved))
            self.assertEqual(len(preview["frames"]), len(words))

    def test_roundtrip(self):
        before = self.p.read_bytes()
        studio.run(dict(self.req, op="save"))
        row = studio.run({"op": "list"})[0]
        self.assertEqual(row["edit"], self.req["edit"])
        export = studio.run(dict(self.req, op="export"))
        self.assertEqual(self.p.read_bytes(), before)
        self.assertTrue(Path(export["export"]).with_suffix(".txt").exists())
        self.assertEqual(len(studio.run({"op": "list"})), 1)
        self.assertEqual(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v",
                    "-of",
                    "csv=p=0",
                    "-show_entries",
                    "stream=width,height",
                    export["export"],
                ]
            ).strip(),
            b"1080,1920",
        )
        Path(export["export"]).unlink()
        self.assertFalse(studio.run({"op": "list"})[0]["export"])

    def test_title(self):
        edit = dict(self.req["edit"], title="Praca i czekanie", overlay=True)
        edit["titleStyle"] = dict(
            studio.title_overlay.DEFAULT,
            x=50,
            y=73,
            size=70,
            color="#ffdf58",
            seconds=0.3,
            design="block",
        )
        info = studio.run(dict(op="label", edit=edit))
        self.assertLessEqual(info["width"], 1080)
        row = studio.run(dict(self.req, op="export", edit=edit))
        self.assertEqual(
            studio.run({"op": "list"})[0]["edit"]["titleStyle"], edit["titleStyle"]
        )

        def yellow(time):
            rgb = sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-ss",
                    time,
                    "-i",
                    row["export"],
                    "-frames:v",
                    "1",
                    "-vf",
                    "crop=1080:400:0:1200,scale=270:100",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            return sum(
                r > 150 and g > 120 and b < 150
                for r, g, b in zip(rgb[0::3], rgb[1::3], rgb[2::3])
            )

        self.assertGreater(yellow("0.1"), 80)
        self.assertEqual(yellow("0.5"), 0)
        with self.assertRaises(ValueError):
            studio.run(
                dict(self.req, op="save", edit=dict(edit, titleStyle={"x": 110}))
            )

    def test_designs(self):
        for name in studio.title_overlay.DESIGNS:
            for title in ["Frogius Gaming", "Zażółć gęślą jaźń", "W" * 56]:
                with self.subTest(name=name, title=title):
                    image = studio.title_overlay.render(
                        {"title": title, "titleStyle": {"design": name}}
                    )
                    self.assertLessEqual(image.width, 1080)
                    self.assertGreater(image.height, 10)

    def test_invalid_requests(self):
        for bad in [
            dict(op="upload"),
            dict(op="save", id="../test"),
            dict(op="save", edit=dict(self.req["edit"], end=5)),
        ]:
            with self.assertRaises(ValueError):
                studio.run({**self.req, **bad})

    def test_delete(self):
        folder = self.p.parent
        second = folder / "2-od-30s.mp4"
        second.write_bytes(self.p.read_bytes())
        (folder / "2-od-30s.txt").write_text("Tytuł\n\nOpis")
        (folder / "Eksport" / "2-od-30s-1").mkdir(parents=True)
        (folder / "Eksport" / "1-od-0s-1").mkdir()
        rows = {r["path"]: r["id"] for r in studio.run({"op": "list"})}
        moved = []

        def gio(cmd, **_):
            moved.extend(cmd[3:])
            return sp.CompletedProcess(cmd, 0)

        with patch.object(studio.sp, "run", gio):
            studio.run(dict(op="delete", id=rows[str(second)]))
        self.assertEqual(
            sorted(Path(m).name for m in moved),
            ["2-od-30s-1", "2-od-30s.mp4", "2-od-30s.txt"],
        )
        self.assertFalse((self.root / "Studio" / rows[str(second)]).exists())
        self.assertEqual(studio.folders.deleted(self.root), set())
        moved.clear()
        second.unlink()
        with patch.object(studio.sp, "run", gio):
            studio.run(dict(op="delete", id=rows[str(self.p)]))
        self.assertEqual(moved, [folder])
        self.assertEqual(studio.folders.deleted(self.root), {folder.name})
