"""Shared configuration for the editor, timer and standalone tools."""

from functools import lru_cache
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ENGINE = Path(__file__).resolve().parent
ROOT = ENGINE.parent
LANGUAGES = ["en", "pl"]


def filename():
    home = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return Path(os.getenv("FROGIUS_CLIPS_CONFIG") or home / "frogius-clips/config.json").expanduser().absolute()


@lru_cache(maxsize=8)
def _videos(home, xdg):
    try:
        value = subprocess.check_output(
            ["xdg-user-dir", "VIDEOS"], text=True, stderr=subprocess.DEVNULL
        ).strip()
        if Path(value).is_absolute():
            return Path(value)
    except (OSError, subprocess.SubprocessError):
        pass
    return home / "Videos"


def defaults():
    videos = _videos(Path.home(), os.getenv("XDG_CONFIG_HOME"))
    return {
        "language": "en",
        "sources": [str(videos / "OBS")],
        "output": str(videos / "FrogiusClips"),
        "models": "~/.local/share/frogius-clips/models",
        "python": "",
        "llama": "",
        "brand": {
            "avatar": "assets/brand/avatar-bandana-transparent-2048.png",
            "wordmark": "assets/brand/frogius-wordmark-orange.svg",
            "titleFont": "assets/brand/Fredoka-600.ttf",
        },
        "obs": {
            "config": "~/.config/obs-studio",
            "rightSuffix": "Right",
            "scenes": {"talking": "Just Talking", "gaming": "Gaming", "coding": "Coding"},
            "replayPrefix": "Replay ",
            # Source Record writes the full-resolution camera here (camera.py); "" turns it off.
            "camera": str(videos / "OBS" / "Camera"),
        },
        "youtube": {
            "clientSecrets": "",
            "token": str(filename().with_name("youtube-token.json")),
            "tags": ["FrogiusGaming", "StreamHighlights"],
            "language": "en",
            "categoryId": "20",
            "madeForKids": False,
            "syntheticMedia": False,
        },
        "captions": {},
        "defaults": {},
        # How many of the newest clips the library lists; search always covers every clip.
        "recentClips": 30,
        # Clips marked as published stay out of the library, search included.
        "hidePublished": True,
    }


def merge(base, patch):
    result = base.copy()
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            value = merge(base[key], value)
        result[key] = value
    return result


def write_json(dest, data):
    dest.parent.mkdir(parents=True, exist_ok=True)
    out = tempfile.NamedTemporaryFile(dir=dest.parent, mode="w", delete=False)
    try:
        with out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")
        os.replace(out.name, dest)
    finally:
        Path(out.name).unlink(missing_ok=True)


def load():
    dest = filename()
    cfg = defaults()
    if dest.exists():
        return merge(cfg, json.loads(dest.read_text()))
    old = dest.with_name("library.json")
    if old.is_file():
        cfg["output"] = json.loads(old.read_text()).get("output", cfg["output"])
    captions = dest.with_name("captions.json")
    if captions.is_file():
        cfg["captions"] = json.loads(captions.read_text())
    save(cfg)
    return cfg


def save(cfg):
    write_json(filename(), cfg)


def update(patch):
    cfg = merge(load(), patch)
    save(cfg)
    return cfg


def expand(value):
    return ROOT / Path(value).expanduser()


def path(key, cfg=None):
    value = load() if cfg is None else cfg
    for part in key.split("."):
        value = value[part]
    return expand(value)


def sources(cfg=None):
    return [expand(s).resolve() for s in (cfg or load())["sources"]]


def output():
    return path("output").resolve()


def models_dir():
    return path("models").resolve()


def brand(name, cfg=None):
    return path("brand." + name, cfg)


def _command(key, fallback, candidates, cfg):
    if cfg[key]:
        return path(key, cfg)
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return Path(shutil.which(fallback) or fallback)


def python():
    return _command("python", "python3", [
        ENGINE / ".venv/bin/python", ENGINE / ".local/venv/bin/python"
    ], load())


def llama():
    cfg = load()
    return _command("llama", "llama-cli", [
        path("models", cfg) / "llama/llama-cli", ENGINE / ".local/llama/llama-cli"
    ], cfg)


if __name__ == "__main__":
    print({"python": python, "models": models_dir, "output": output, "file": filename}[sys.argv[1]]())
