import json
import os
import subprocess as sp
from unittest.mock import patch

import config
import i18n
import library
import replay
import studio
import title_overlay
from test_support import IsolatedTest


class ConfigTests(IsolatedTest):
    def test_defaults(self):
        with patch("config.subprocess.check_output", side_effect=FileNotFoundError):
            cfg = config.load()
        self.assertEqual(cfg["language"], "en")
        self.assertEqual(config.sources(), [self.root / "Videos/OBS"])
        self.assertEqual(config.output(), self.root / "Videos/FrogiusClips")
        self.assertTrue(config.brand("wordmark").is_file())
        self.assertEqual(config.models_dir(), self.root / ".local/share/frogius-clips/models")
        self.assertEqual(json.loads(self.cfg.read_text()), cfg)

    def test_xdg(self):
        del os.environ["FROGIUS_CLIPS_CONFIG"]
        with patch("config.subprocess.check_output", return_value=f"{self.root}/Film\n"):
            self.assertEqual(config.sources(), [self.root / "Film/OBS"])
        self.assertEqual(config.filename(), self.root / ".config/frogius-clips/config.json")

    def test_migration_and_nested_update(self):
        self.cfg.parent.mkdir()
        old = self.cfg.with_name("library.json")
        old.write_text('{"output":"~/old"}')
        captions = self.cfg.with_name("captions.json")
        captions.write_text('{"size": 80}')
        self.assertEqual(config.output(), self.root / "old")
        self.assertEqual(studio.caption_defaults()["size"], 80)
        config.update({"youtube": {"extra": True}, "future": {"option": 1}})
        config.update({"youtube": {"tags": ["Test"]}})
        cfg = config.load()
        self.assertTrue(cfg["youtube"]["extra"])
        self.assertEqual(cfg["youtube"]["categoryId"], "20")
        self.assertEqual(cfg["future"], {"option": 1})
        self.assertTrue(old.is_file() and captions.is_file())

    def test_partial_config_and_paths(self):
        config.write_json(self.cfg, {"obs": {"rightSuffix": "R"}, "brand": {"avatar": "~/test.png"}})
        self.assertEqual(config.brand("avatar"), self.root / "test.png")
        self.assertEqual(config.load()["obs"]["scenes"]["gaming"], "Gaming")
        logfile = self.root / "logs/obs.txt"
        logfile.parent.mkdir()
        logfile.write_text("Switched to scene collection 'Camera R'\nWrote replay buffer to '/clip.mp4'")
        self.assertEqual(replay.scene_for("/clip.mp4", self.root)[1], "right")
        config.update({"python": "~/runtime", "llama": "~/llama"})
        self.assertEqual(config.python(), self.root / "runtime")
        self.assertEqual(config.llama(), self.root / "llama")

    def test_settings_validate_before_writing(self):
        src = self.root / "recordings"
        out = self.root / "clips"
        src.mkdir()
        out.mkdir()
        initial = studio.settings_get()
        self.assertEqual(initial["languages"], ["en", "pl"])
        self.assertEqual(initial["youtube"], {"connected": False, "source": None})
        for patch_data in [
            {"language": "fr"}, {"sources": []}, {"sources": ["~/missing"]},
            {"sources": [1]}, {"sources": "x"}, {"brand": {"avatar": "~/missing"}},
            {"brand": None}, {"output": "/"}, {"output": "~"}, {"output": "~/missing"},
            {"output": str(src), "sources": [str(src)]},
            {"output": str(out), "language": None},
        ]:
            with self.subTest(patch=patch_data), self.assertRaises(ValueError):
                studio.run({"op": "settings_set", "patch": patch_data})
            self.assertEqual(config.load(), initial["config"])
            self.assertFalse((out / ".since").exists())
        result = studio.run(dict(op="settings_set", patch={
            "language": "pl", "sources": [str(src)], "output": str(out),
            "youtube": {"tags": ["Shorts"]},
        }))
        self.assertEqual(result, studio.run({"op": "settings_get"}))
        self.assertEqual(library.current(), out)
        self.assertTrue((out / ".since").is_file())
        self.assertEqual(studio.post_text({"title": "Game", "description": ""}), "Game\n\n#Shorts")
        with self.assertRaises(ValueError):
            studio.settings_set({"sources": [str(out)]})
        with self.assertRaises(ValueError):
            library.choose(src)

    def test_i18n(self):
        self.assertEqual(i18n.t("export"), "MP4 export")
        config.update({"language": "pl"})
        self.assertEqual(i18n.t("export"), "Eksport MP4")
        with patch.dict(i18n.CATALOGUES["pl"], clear=True):
            self.assertEqual(i18n.t("export"), "MP4 export")
        with self.assertRaisesRegex(ValueError, "Wpisz tytuł"):
            title_overlay.render({"title": ""})
        self.assertEqual(i18n.CATALOGUES["en"].keys(), i18n.CATALOGUES["pl"].keys())

    def test_picker_and_clipboard_fallback(self):
        config.load()
        with patch("studio.sp.run", side_effect=[FileNotFoundError(), sp.CompletedProcess([], 1)]) as run:
            self.assertEqual(studio.run(dict(op="pick_folder", title="Select")), {"path": None})
            self.assertEqual(run.call_args.args[0][0], "zenity")
        with patch("studio.sp.run", side_effect=[FileNotFoundError(), sp.CompletedProcess([], 0)]) as run:
            studio.clipboard("clip")
            self.assertEqual(run.call_args.args[0], ["xclip", "-selection", "clipboard"])
        with patch("studio.sp.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError, "kdialog / zenity"):
                studio.run({"op": "choose"})
