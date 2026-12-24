"""Local editor worker. Only accept IDs of generated clips in the library."""

import glob
import hashlib
from types import SimpleNamespace
import io
import base64
import title_overlay
import word_captions as wc
import library as folders
import json
import re
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from datetime import datetime
import math
import shutil
import time
import config
from i18n import t
import models
import upload_private
import replay
import shorts

HERE = Path(__file__).resolve().parent
CHANNELS = {
    "YouTube": "https://studio.youtube.com/",
    "TikTok": "https://www.tiktok.com/tiktokstudio/upload",
}


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as out:
        json.dump(data, out, ensure_ascii=False)
    os.replace(out.name, path)


def caption_defaults(cfg=None):
    return wc.validate((cfg or config.load())["captions"])


def add_fonts(tmp):
    (tmp / "fonts").symlink_to(HERE / "fonts", target_is_directory=True)


def sources():
    result = {}
    for p in config.output().glob("*/*.mp4"):
        if (
            p.parent.is_symlink()
            or p.is_symlink()
            or p.parent.name.startswith("tmp")
            and "-" not in p.parent.name
            or p.stem.endswith("-clean")
            or not (p.parent / "cuts.json").is_file()
        ):
            continue
        key = hashlib.sha256(f"{p}-{p.stat().st_mtime_ns}".encode()).hexdigest()[:20]
        result[key] = p
    return result


def metadata(p, cache):
    for suffix in (shorts.PLAIN_SUFFIX, "-clean.mp4"):
        clean = p.with_name(p.stem + suffix)
        if clean.is_file() and not clean.is_symlink():
            break
    else:
        clean = p
    meta = cache / "source.json"
    if not meta.exists():
        duration = float(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "csv=p=0",
                    clean,
                ]
            )
        )
        sp.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-nostdin",
                "-y",
                "-ss",
                str(min(1, duration / 3)),
                "-i",
                clean,
                "-frames:v",
                "1",
                "-vf",
                "scale=180:320",
                cache / "poster.jpg",
            ],
            check=True,
        )
        text = p.with_suffix(".txt")
        title, _, desc = (
            text.read_text().partition("\n")
            if text.is_file() and not text.is_symlink()
            else ("", "", "")
        )
        write(
            meta,
            dict(
                duration=duration,
                title=title,
                description=desc.strip(),
                start=0,
                end=duration,
                zoom=1,
                pan=50,
                logo="original",
                subtitles=(p.parent / "split.json").is_file(),
                overlay=bool(title),
            ),
        )
    return clean, json.loads(meta.read_text())


def framing(p, cache):
    """Where the clip came from, so its gameplay frame can be chosen again."""
    meta = cache / "framing.json"
    if meta.is_file():
        info = json.loads(meta.read_text())
    else:
        info = {}
        split = p.parent / "split.json"
        cuts = p.parent / "cuts.json"
        match = re.match(r"(\d+)-od-", p.name)
        if split.is_file() and cuts.is_file() and match:
            data = json.loads(split.read_text())
            start, length = json.loads(cuts.read_text())[int(match[1]) - 1]
            source = data.get("source")
            if not source:
                stem = p.parent.name.rsplit("-", 1)[0]
                found = [
                    d / (stem + ext)
                    for d in config.sources()
                    for ext in (".mp4", ".mkv")
                    if (d / (stem + ext)).is_file()
                ]
                source = str(found[0]) if found else None
            side = data.get("side")
            if source and not side:
                side = replay.scene_for(source)[1]
            if source and side in replay.TIGHT_FRAME:
                info = dict(
                    source=source,
                    start=start,
                    length=length,
                    side=side,
                    frame=data.get("frame") or replay.TIGHT_FRAME[side],
                )
                cam = data.get("camera") or {}
                offsets = cam.get("offsets") or []
                index = int(match[1]) - 1
                if index < len(offsets) and offsets[index] is not None:
                    info["camera"] = [cam["path"], offsets[index]]
        write(meta, info)
    return info if info and Path(info["source"]).is_file() else None


def framed(p, cache, frame):
    """The clean clip rendered again from the recording with another gameplay frame."""
    info = framing(p, cache)
    if not info:
        raise ValueError(t("original"))
    if not replay.valid_frame(frame):
        raise ValueError(t("frame"))
    source = metadata(p, cache)[0]
    if frame == info["frame"]:
        return source
    suffix = shorts.PLAIN_SUFFIX if shorts.unbranded(source) else "-clean.mp4"
    dest = p.with_name(f"{p.stem}-kadr-{frame['x']}-{frame['w']}{suffix}")
    if not dest.is_file():
        with tempfile.TemporaryDirectory(dir=p.parent) as work:
            temp = Path(work) / dest.name
            shorts.render(
                Path(info["source"]),
                temp,
                info["start"],
                info["length"],
                False,
                1,
                portrait=True,
                side=info["side"],
                frame=frame,
                titled=False,
                camera=(
                    tuple(info["camera"])
                    if info.get("camera") and Path(info["camera"][0]).is_file()
                    else None
                ),
            )
            temp.rename(dest)
    return dest


def still(p, cache):
    info = framing(p, cache)
    if not info:
        raise ValueError(t("original"))
    image = cache / "still.jpg"
    if not image.is_file():
        sp.run(
            [
                "ffmpeg", "-loglevel", "error", "-nostdin", "-y",
                "-ss", str(info["start"] + min(1, info["length"] / 3)),
                "-i", info["source"], "-frames:v", "1", "-vf", "scale=640:360",
                image,
            ],
            check=True,
            timeout=60,
        )
    return "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode()


def apply_positions(edit, defaults):
    if edit.get("captionY") is None:
        edit["captionY"] = defaults.get("captions", {}).get("y")
    if edit.get("logoPos") is None:
        edit["logoPos"] = defaults.get("logo")
    edit["titleStyle"] = title_overlay.style_for(edit, defaults)


def record(key, p):
    cache = config.output() / "Studio" / key
    cache.mkdir(parents=True, exist_ok=True)
    if cache.resolve() != cache:
        raise ValueError(t("data_folder"))
    clean, initial = metadata(p, cache)
    state = cache / "state.json"
    saved = json.loads(state.read_text()) if state.exists() else {}
    if saved.get("export"):
        file = Path(saved["export"])
        if not (
            file.is_file()
            and file.name == "clip.mp4"
            and file.resolve().is_relative_to(p.parent / "Eksport")
        ):
            saved.update(export="", rendered=None)
    cfg = config.load()
    for item in (initial, saved.get("edit"), saved.get("rendered")):
        if item is not None:
            item.setdefault("frame", None)
            if "captionStyle" not in item:
                item["captionStyle"] = caption_defaults(cfg)
                if item.pop("captionMode", None) == "plain":
                    item["captionStyle"]["effect"] = "plain"
            if "titleStyle" not in item:
                item["titleStyle"] = title_overlay.preset_for(p)
            # A previously exported file cannot inherit a later change.
            apply_positions(item, {} if item is saved.get("rendered") else cfg["defaults"])
    if initial["logoPos"] and not shorts.unbranded(clean):
        initial["logo"] = "left"
    return dict(
        id=key,
        source=str(clean),
        unbranded=shorts.unbranded(clean),
        path=str(p),
        date=p.stat().st_mtime,
        thumb="data:image/jpeg;base64,"
        + base64.b64encode((cache / "poster.jpg").read_bytes()).decode(),
        name=p.parent.name.rsplit("-", 1)[0] + " · " + p.name.split("-")[0],
        initial=initial,
        edit=saved.get("edit", initial),
        history=saved.get("history", []),
        published={c: bool(saved.get("published", {}).get(c)) for c in CHANNELS},
        export=saved.get("export", ""),
        rendered=saved.get("rendered"),
        framing=(
            dict(side=info["side"], frame=info["frame"])
            if (info := framing(p, cache))
            else None
        ),
    ), cache


def settings(request, duration):
    s = request["edit"]
    if "words" in s:
        if not isinstance(s["words"], list) or not all(
            isinstance(w, dict) and isinstance(w.get("word"), str)
            and len(w["word"]) <= 120
            and all(type(w.get(k)) in (int, float) and math.isfinite(w[k]) for k in ("start", "end"))
            and 0 <= w["start"] <= w["end"]
            for w in s["words"]
        ):
            raise ValueError(t("caption_text"))
    cfg = config.load()
    apply_positions(s, cfg["defaults"])
    s["captionStyle"] = wc.validate(s.get("captionStyle", cfg["captions"]))
    s.setdefault("frame", None)
    if s["frame"] is not None and not replay.valid_frame(s["frame"]):
        raise ValueError(t("frame"))
    pos = s["logoPos"]
    if pos is not None and not valid_logo(pos):
        raise ValueError(t("logo_position"))
    if not (
        (s["captionY"] is None or valid_caption_y(s["captionY"]))
        and min(0.09, duration) <= s["end"] - s["start"]
        and 0 <= s["start"] < s["end"] <= duration + 0.001
        and 1 <= s["zoom"] <= 2
        and 0 <= s["pan"] <= 100
        and s["logo"] in ["original", "right", "left", "off"]
        and len(s["title"]) <= 56
        and len(s["description"]) <= 4000
    ):
        raise ValueError(t("edit_range"))
    return s


def transcript(source, cache):
    path = cache / f"speech-{source.stat().st_mtime_ns}.json"
    if not path.exists():
        with tempfile.TemporaryDirectory() as work:
            models.require("whisper")
            dest = Path(work) / "words.json"
            try:
                sp.run([config.python(), HERE / "captions.py", source, dest], check=True, timeout=240)
            except sp.SubprocessError as exc:
                raise ValueError(t("speech_failed")) from exc
            write(path, json.loads(dest.read_text()))
    return json.loads(path.read_text())


def caption_words(edit):
    for w in edit["words"]:
        start = max(w["start"], edit["start"])
        end = min(w["end"], edit["end"])
        if end > start:
            yield SimpleNamespace(word=w["word"], start=start-edit["start"], end=end-edit["start"])


# Logo group added by the editor: 150 px mascot plus the wordmark beside it.
LOGO_W, LOGO_H = 364, 150


def valid_logo(pos):
    return (
        isinstance(pos, dict)
        and pos.keys() == {"x", "y"}
        and type(pos["x"]) is int and 0 <= pos["x"] <= 1080 - LOGO_W
        and type(pos["y"]) is int and 0 <= pos["y"] <= 1920 - LOGO_H
    )


TITLE_LOOK = ("design", "color", "seconds", "autoDesign", "autoColor")


def valid_title_default(pos):
    if not title_overlay.valid_position(pos):
        return False
    try:
        title_overlay.style_for({"titleStyle": pos}, {})
    except ValueError:
        return False
    return True


def valid_caption_y(y):
    return type(y) is int and 100 <= y <= 1770


def logo_pos(edit):
    pos = edit.get("logoPos") or config.load()["defaults"].get("logo")
    if pos:
        return pos["x"], pos["y"]
    return (660 if edit["logo"] == "right" else 40), 64


def caption_y(source, edit):
    if edit.get("captionY") is not None:
        return edit["captionY"]
    pos = config.load()["defaults"].get("captions")
    if pos:
        return pos["y"]
    change = edit["logo"] != "original" and not shorts.unbranded(source)
    scale = math.ceil(540 * max(edit["zoom"], 1.15 if change else 1)) / 540
    center = (
        replay.camera_height(edit.get("frame"))
        if (source.parent / "split.json").is_file()
        else 1350
    )
    return max(100, min(round(center * scale - (scale - 1) * (1920 if change else 960)), 1770))


def caption_preview(source, edit):
    # Render one transparent strip per active word, independent of clip length.
    header, events = wc.layout(caption_words(edit), 120, edit["captionStyle"])
    frames = []
    if events:
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            add_fonts(tmp)
            script = header.replace("PlayResY: 1920", "PlayResY: 240")
            for i, (_, _, line) in enumerate(events):
                script += wc.dialogue(i, i + 1, line)
            (tmp / "subs.ass").write_text(script)
            sp.run([
                "ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                "color=black@0:s=1080x240:r=1,format=rgba",
                "-vf", "settb=1/1000,setpts=PTS+100,ass=subs.ass:fontsdir=fonts:alpha=1",
                "-frames:v", str(len(events)), "%d.png",
            ], cwd=tmp, check=True, timeout=90)
            for i, (start, end, _) in enumerate(events, 1):
                png = (tmp / f"{i}.png").read_bytes()
                frames.append(dict(start=round(start*100)/100, end=round(end*100)/100,
                                   url="data:image/png;base64," + base64.b64encode(png).decode()))
    return dict(y=caption_y(source, edit), frames=frames)


def export(source, edit, tmp):
    start, length = edit["start"], edit["end"] - edit["start"]
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-ss",
        str(start),
        "-t",
        str(length),
        "-i",
        source,
    ]
    # Only legacy sources with a baked logo need their top strip removed.
    change = edit["logo"] != "original" and not shorts.unbranded(source)
    zoom = max(edit["zoom"], 1.15 if change else 1)
    w = math.ceil(540 * zoom) * 2
    y = "ih-oh" if change else "(ih-oh)/2"
    graph = f"[0:v]scale={w}:-2,crop=1080:1920:(iw-ow)*{edit['pan'] / 100}:{y},setsar=1"
    if edit["subtitles"]:
        add_fonts(tmp)
        name = "subs.ass"
        script = wc.captions(caption_words(edit), caption_y(source, edit), edit["captionStyle"])
        if script:
            (tmp / name).write_text(script)
            graph += ",ass=subs.ass:fontsdir=fonts"
    if edit["logo"] != "off" and (change or shorts.unbranded(source)):
        x, y = logo_pos(edit)
        cmd += [
            "-i",
            config.brand("avatar"),
            "-i",
            config.brand("wordmark"),
        ]
        graph += (
            f"[a];[1:v]scale=150:150[b];[2:v]scale=250:-2[c];[a][b]overlay={x}:{y}[d];"
            f"[d][c]overlay={x + 114}:{y + 15}"
        )
    if edit["overlay"] and edit["title"].strip():
        style = title_overlay.style_for(edit)
        image = title_overlay.render(edit)
        image.save(tmp / "title.png")
        index = cmd.count("-i")
        cmd += ["-i", "title.png"]
        x = round((1080 - image.width) * style["x"] / 100)
        y = round((1920 - image.height) * style["y"] / 100)
        gate = f":enable='lt(t,{style['seconds']})'" if style["seconds"] else ""
        graph += f"[base];[base][{index}:v]overlay={x}:{y}{gate}"
    sp.run(
        cmd
        + [
            "-filter_complex",
            graph + "[out]",
            "-map",
            "[out]",
            "-map",
            "0:a:0?",
            "-t",
            str(length),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "4",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            "clip.mp4",
        ],
        cwd=tmp,
        check=True,
        timeout=600,
    )
    (tmp / "clip.txt").write_text(edit["title"] + "\n\n" + edit["description"])
    thumbnail(edit, length, tmp)


def post_text(edit):
    """One caption for TikTok's single field: the description (the title is burnt into the
    video), or the title when there is no description, plus the channel hashtags."""
    tags = config.load()["youtube"]["tags"]

    body = edit["description"].strip() or edit["title"].strip()
    have = {w.lower() for w in re.findall(r"#(\w+)", body)}
    extra = " ".join("#" + t for t in tags if t.lower() not in have)
    if not extra:
        return body
    # extend a closing line of hashtags instead of starting a second one
    last = body.rsplit("\n", 1)[-1]
    if last and all(w.startswith("#") for w in last.split()):
        return body + " " + extra
    return (body + "\n\n" + extra).strip()


def thumbnail(edit, length, tmp):
    """Pick the most typical frame while the title is on screen, as a YouTube thumbnail."""
    seconds = title_overlay.style_for(edit)["seconds"] if edit["overlay"] and edit["title"].strip() else 0
    window = min(length, seconds or 4)
    start = min(0.3, window / 3)
    sp.run([
        "ffmpeg", "-v", "error", "-nostdin", "-ss", str(start), "-t", str(window - start),
        "-i", "clip.mp4", "-vf", "thumbnail=60", "-frames:v", "1", "-q:v", "3",
        "thumbnail.jpg",
    ], cwd=tmp, check=True, timeout=120)


def trash(p, cache):
    """Move a clip to the desktop trash; a folder with one clip goes whole."""
    folder = p.parent
    if folder.parent.resolve() != config.output() or folder.name == "Studio":
        raise ValueError(t("clip"))
    others = [
        m
        for m in folder.glob("*.mp4")
        if m != p and not m.stem.endswith("-clean")
    ]
    if others:
        exports = folder / "Eksport"
        targets = [
            p,
            p.with_name(p.stem + "-clean.mp4"),
            p.with_name(p.stem + shorts.PLAIN_SUFFIX),
            p.with_suffix(".txt"),
            p.with_suffix(".style.json"),
            *p.parent.glob(glob.escape(p.stem) + "-kadr-*-clean.mp4"),
            *(exports.glob(p.stem + "-*") if exports.is_dir() else []),
        ]
        targets = [t for t in targets if t.exists() or t.is_symlink()]
    else:
        folders.forget(config.output(), folder.name)
        targets = [folder]
    done = sp.run(["gio", "trash", "--", *targets], capture_output=True, text=True)
    if done.returncode:
        raise ValueError(t("trash"))
    shutil.rmtree(cache, ignore_errors=True)


def pick_folder(title):
    for cmd in (
        ["kdialog", "--title", title, "--getexistingdirectory", str(config.output())],
        ["zenity", "--file-selection", "--directory", "--title", title],
    ):
        try:
            choice = sp.run(cmd, capture_output=True, text=True)
        except FileNotFoundError:
            continue
        return None if choice.returncode else choice.stdout.rstrip("\n") or None
    raise ValueError(t("missing_tool", tool="kdialog / zenity"))


def clipboard(text):
    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"]):
        try:
            result = sp.run(cmd, input=text.encode(), timeout=5,
                            stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        except FileNotFoundError:
            continue
        if not result.returncode:
            return True
    raise ValueError(t("clipboard"))


def settings_get():
    return dict(config=config.load(), languages=config.LANGUAGES,
                models=models.statuses(), youtube=upload_private.status())


def settings_set(patch):
    if not isinstance(patch, dict):
        raise ValueError(t("invalid_settings"))
    cfg = config.merge(config.load(), patch)

    def check_types(obj, schema):
        for key, default in schema.items():
            value = obj[key]
            if type(value) is not type(default):
                raise ValueError(t("invalid_settings"))
            if isinstance(default, dict):
                check_types(value, default)
            if isinstance(default, list) and not all(isinstance(s, str) and s.strip() for s in value):
                raise ValueError(t("invalid_settings"))

    schema = config.defaults()
    check_types(cfg, schema)
    if "defaults" in patch:
        # Each default is a complete snapshot. Null resets only that element.
        # The title snapshot may also carry its look (style, colour, duration, AI choices).
        fields = {"logo": {"x", "y"}, "captions": {"y"}, "title": {"x", "y", "size"}}
        optional = {"title": set(TITLE_LOOK)}
        for name, pos in patch["defaults"].items():
            if name not in fields:
                raise ValueError(t("invalid_positions"))
            if pos is None:
                cfg["defaults"].pop(name, None)
                continue
            # A snapshot replaces the previous one; the deep config merge must not keep stale keys.
            cfg["defaults"][name] = pos
            if (
                not isinstance(pos, dict)
                or not fields[name] <= pos.keys() <= fields[name] | optional.get(name, set())
                or (name == "logo" and not valid_logo(pos))
                or (name == "captions" and not valid_caption_y(pos["y"]))
                or (name == "title" and not valid_title_default(pos))
            ):
                raise ValueError(t("invalid_positions"))
    if not 5 <= cfg["recentClips"] <= 500:
        raise ValueError(t("invalid_settings"))
    if cfg["language"] not in config.LANGUAGES:
        raise ValueError(t("invalid_language"))
    if not cfg["models"].strip() or not cfg["youtube"]["token"].strip():
        raise ValueError(t("invalid_settings"))
    if not cfg["sources"] or ("sources" in patch and not all(p.is_dir() for p in config.sources(cfg))):
        raise ValueError(t("invalid_sources"))
    if "sources" in patch and config.path("output", cfg).resolve() in config.sources(cfg):
        raise ValueError(t("separate_folder"))
    for name in schema["brand"]:
        if not config.brand(name, cfg).is_file():
            raise ValueError(t("invalid_brand", name=name))
    if "captions" in patch:
        # Like defaults, the caption style is a snapshot; {} restores the factory style.
        cfg["captions"] = patch["captions"] if isinstance(patch["captions"], dict) else cfg["captions"]
        wc.validate(cfg["captions"])
    if "output" in patch:
        if not cfg["output"].strip():
            raise ValueError(t("separate_folder"))
        folders.choose(cfg["output"], cfg)
    else:
        config.save(cfg)
    return settings_get()


def run(q):
    try:
        return dispatch(q)
    except FileNotFoundError as exc:
        raise ValueError(t("missing_tool", tool=exc.filename or "?")) from exc


def dispatch(q):
    op = q["op"]
    if op == "settings_get":
        return settings_get()
    if op == "settings_set":
        return settings_set(q.get("patch"))
    if op == "pick_folder":
        return {"path": pick_folder(q.get("title") or t("pick_folder"))}
    if op == "models_status":
        return models.statuses()
    if op in ("model_download", "model_remove", "model_cancel"):
        return models.manage(op.removeprefix("model_"), q.get("id"))
    if op == "youtube_connect":
        return upload_private.connect()
    if op == "youtube_disconnect":
        return upload_private.disconnect()
    if op == "captionDefaults":
        config.update({"captions": wc.validate(q["style"])})
        return True
    if op == "sample":
        words = [
            SimpleNamespace(word=t, start=i, end=i + 1)
            for i, t in enumerate(["Let's", "play!"])
        ]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            add_fonts(folder)
            (folder / "sample.ass").write_text(wc.captions(words, 960, q["style"]))
            img = sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=0x323640:s=1080x1920:r=5",
                    "-vf",
                    "ass=sample.ass:fontsdir=fonts,crop=1080:240:0:840,scale=600:-2",
                    "-ss",
                    "1.2",
                    "-frames:v",
                    "1",
                    "-c:v",
                    "png",
                    "-f",
                    "image2pipe",
                    "-",
                ],
                cwd=folder,
            )
            return "data:image/png;base64," + base64.b64encode(img).decode()
    if op == "location":
        return str(config.output())
    if op == "choose":
        choice = pick_folder(t("pick_folder"))
        return str(folders.choose(choice)) if choice else None
    if op == "label":
        if len(q["edit"]["title"]) > 56:
            raise ValueError(t("title_length"))
        image = title_overlay.render(q["edit"])
        buf = io.BytesIO()
        image.save(buf, "PNG")
        return {
            "width": image.width,
            "fit": image.info.get("fit"),
            "url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
        }
    library = sources()
    if op == "list":
        rows = []
        for key, p in library.items():
            try:
                rows.append(record(key, p)[0])
            except (OSError, ValueError, sp.SubprocessError):
                continue
        return sorted(rows, key=lambda r: r["date"], reverse=True)
    if op == "folder":
        if not config.output().is_dir():
            raise ValueError(t("folder_unavailable"))
        sp.Popen(["xdg-open", config.output()], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        return True
    p = library.get(q["id"])
    if not p:
        raise ValueError(t("moved"))
    row, cache = record(q["id"], p)
    source = Path(row["source"])
    if op == "still":
        return still(p, cache)
    if op == "media":
        if q["export"]:
            selected = row["export"]
        elif q.get("frame"):
            selected = framed(p, cache, q["frame"])
        else:
            selected = row["source"]
        selected = Path(selected).resolve(strict=True)
        if not selected.is_relative_to(config.output()) or selected.suffix != ".mp4":
            raise ValueError(t("clip"))
        return str(selected)
    if op == "delete":
        trash(p, cache)
        return True
    if op == "transcript":
        return transcript(source, cache)
    edit = settings(q, row["initial"]["duration"])
    if op == "reframe":
        frame = q.get("frame")
        if not replay.valid_frame(frame):
            raise ValueError(t("frame"))
        framed(p, cache, frame)
        return dict(frame=None if frame == row["framing"]["frame"] else frame)
    if op in ("captionPreview", "export") and edit["subtitles"]:
        if "words" not in edit:
            edit["words"] = transcript(source, cache)
        if op == "captionPreview":
            return caption_preview(source, edit)
    row["edit"] = edit
    ready = row["rendered"] == edit and Path(row["export"]).is_file()
    if op == "copy":
        # The description with the channel hashtags; the title has its own field on YouTube.
        return clipboard(post_text(edit))
    if op in ("open", "play"):
        file = Path(row["export"]) if ready else source
        sp.Popen(
            ["xdg-open", file.parent if op == "open" else file],
            stdout=sp.DEVNULL,
            stderr=sp.DEVNULL,
        )
        return True
    if op in ("ai", "color", "design"):
        models.require("qwen", "mmproj", "llama")
        if op == "ai":
            models.require("whisper")
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "title.png"
            try:
                sp.run(
                    [
                        config.python(),
                        HERE / "title.py",
                        source,
                        str(edit["start"]),
                        str(edit["end"] - edit["start"]),
                        target,
                        *(["--color"] if op != "ai" else []),
                    ],
                    check=True,
                    timeout=240,
                )
            except sp.TimeoutExpired as exc:
                raise ValueError(t("ai_timeout")) from exc
            except sp.CalledProcessError as exc:
                raise ValueError(
                    t("ai_error", code=exc.returncode)
                ) from exc
            style = title_overlay.style_for(edit)
            picked = json.loads(target.with_suffix(".style.json").read_text())
            if op == "color" or style["autoColor"]:
                style["color"] = picked["color"]
            if op == "design" or (op == "ai" and style["autoDesign"]):
                style["design"] = picked["design"]
            if op != "ai":
                return dict(titleStyle=style)
            style["split"] = 0  # a new title gets automatic line breaks
            title, _, description = (
                target.with_suffix(".txt").read_text().partition("\n")
            )
            return dict(
                title=title,
                description=description.strip(),
                overlay=True,
                titleStyle=style,
            )
    event = None
    if op == "export":
        with tempfile.TemporaryDirectory(dir=cache) as work:
            video = framed(p, cache, edit["frame"]) if edit["frame"] else source
            export(video, edit, Path(work))
            folder = p.parent / "Eksport" / f"{p.stem}-{time.time_ns()}"
            if folder.resolve().parent != p.parent / "Eksport":
                raise ValueError(t("export_folder"))
            folder.mkdir(parents=True)
            for name in ("clip.mp4", "clip.txt", "thumbnail.jpg"):
                (Path(work) / name).rename(folder / name)
            row.update(export=str(folder / "clip.mp4"), rendered=edit)
            event = t("export")
    elif op in ("YouTube", "TikTok", "upload"):
        if not ready:
            raise ValueError(t("export_first"))
        file = Path(row["export"])
        if op == "upload":
            sent = upload_private.upload(file, edit)
            if not sent:
                raise ValueError(t("upload_cancelled"))
            video_id, cover = sent
            event = t("private", video=video_id, cover=cover)
        else:
            clipboard(post_text(edit))
            for dest in (file.parent, CHANNELS[op]):
                sp.Popen(["xdg-open", dest], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            event = t("opened", channel=op)
    elif op == "published":
        # Where the clip was published, set by hand; the library hides published clips.
        wanted = q.get("channels")
        if not isinstance(wanted, dict) or not wanted or not all(
            c in CHANNELS and type(v) is bool for c, v in wanted.items()
        ):
            raise ValueError(t("unknown_action"))
        for channel, on in wanted.items():
            if on != row["published"][channel]:
                row["published"][channel] = on
                event = t("marked" if on else "unmarked", channel=channel)
                row["history"].insert(
                    0, dict(label=event, date=datetime.now().strftime("%d.%m.%Y %H:%M"))
                )
        event = None
    elif op != "save":
        raise ValueError(t("unknown_action"))
    if event:
        row["history"].insert(
            0, dict(label=event, date=datetime.now().strftime("%d.%m.%Y %H:%M"))
        )
    write(
        cache / "state.json",
        {k: row[k] for k in ("edit", "export", "rendered", "history", "published")},
    )
    return row


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps(run(json.load(sys.stdin))))
    except ValueError as exc:
        print(json.dumps(dict(error=str(exc))))
    except Exception as exc:
        print(
            json.dumps(dict(error=t("failure", kind=type(exc).__name__)))
        )
