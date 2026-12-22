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
            {"recentClips": 2}, {"recentClips": 900}, {"recentClips": "30"}, {"recentClips": True},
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

    def test_default_positions_validate_and_reset_independently(self):
        logo = dict(x=1080 - studio.LOGO_W, y=1920 - studio.LOGO_H)
        title = dict(x=0, y=100, size=112)
        defaults = dict(logo=logo, captions=dict(y=100), title=title)
        studio.settings_set({"defaults": defaults})
        self.assertEqual(json.loads(self.cfg.read_text())["defaults"], defaults)
        for invalid in [
            None, [], {"other": None},
            {"logo": {}}, {"logo": dict(logo, x=-1)}, {"logo": dict(logo, y=-1)},
            {"logo": dict(logo, x=717)}, {"logo": dict(logo, y=1771)},
            {"logo": dict(logo, x=True)}, {"logo": dict(logo, y=1.5)},
            {"captions": 100}, {"captions": {"y": 99}}, {"captions": {"y": 1771}},
            {"captions": {"y": 150.5}}, {"captions": {"y": "900"}},
            {"title": dict(title, x=-1)}, {"title": dict(title, y=101)},
            {"title": dict(title, size=35)}, {"title": dict(title, size=113)},
            {"title": dict(title, x=False)}, {"title": dict(title, y=float("nan"))},
            {"title": dict(title, color="red")}, {"title": dict(title, design="nope")},
            {"title": dict(title, seconds=-1)}, {"title": dict(title, other=1)},
            {"title": {"size": 80}},
        ]:
            with self.subTest(defaults=invalid), self.assertRaises(ValueError):
                studio.settings_set({"defaults": invalid})
            self.assertEqual(config.load()["defaults"], defaults)

        # The title default may carry its whole look.
        look = dict(title, design="neon", color="#ffffff", seconds=0, autoDesign=False, autoColor=False)
        studio.settings_set({"defaults": {"title": look}})
        self.assertEqual(title_overlay.style_for({})["design"], "neon")
        self.assertEqual(title_overlay.style_for({})["color"], "#ffffff")
        studio.settings_set({"defaults": {"title": title}})

        studio.settings_set({"captions": {"effect": "box", "size": 90}})
        self.assertEqual(studio.caption_defaults()["effect"], "box")
        studio.settings_set({"captions": {}})
        self.assertEqual(studio.caption_defaults(), studio.wc.validate({}))

        result = studio.settings_set({"defaults": {"logo": None, "captions": {"y": 1770}}})
        self.assertEqual(result["config"]["defaults"], dict(captions=dict(y=1770), title=title))
        self.assertEqual(studio.logo_pos({"logo": "right"}), (660, 64))
        self.assertEqual(studio.logo_pos({"logo": "left"}), (40, 64))
        studio.settings_set({"defaults": {"title": None, "captions": None}})
        self.assertEqual(config.load()["defaults"], {})
        self.assertEqual(title_overlay.style_for({}), title_overlay.DEFAULT)

    def test_title_position_fills_only_missing_fields(self):
        position = dict(x=50.5, y=0, size=36)
        studio.settings_set({"defaults": {"title": position}})
        self.assertEqual(title_overlay.style_for({}), {**title_overlay.DEFAULT, **position})
        style = title_overlay.style_for({"titleStyle": {"x": 0, "design": "classic"}})
        self.assertEqual((style["x"], style["y"], style["size"], style["design"]),
                         (0, 0, 36, "classic"))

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
