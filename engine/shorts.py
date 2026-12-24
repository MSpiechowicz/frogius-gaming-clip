"""Generate local vertical previews from closed OBS recordings."""

import array
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess as sp
import sys
import time
import tempfile

import camera as cameras
import config
from i18n import t
import library
import replay
import models
import title_overlay

HERE = Path(__file__).resolve().parent
# Ordinary recordings shorter than this are false starts, not Shorts.
MIN_RECORDING = 60
SHORTS_PER_RECORDING = 2
PLAIN_SUFFIX = "-plain-clean.mp4"


def unbranded(path):
    return path.name.endswith(PLAIN_SUFFIX)


def highlights(path, duration, side=None):
    if duration <= 180:
        return [(0, duration)]
    # moments.py scores action, speech and a local model's rating.
    try:
        found = sp.run(
            [
                config.python(),
                HERE / "moments.py",
                path,
                side or "none",
                str(SHORTS_PER_RECORDING),
            ],
            check=True,
            stdout=sp.PIPE,
            text=True,
            timeout=1800,
        )
        cuts = [(float(a), float(b)) for a, b in json.loads(found.stdout)]
        if cuts:
            return cuts
    except (OSError, ValueError, sp.SubprocessError) as error:
        print(t("loudness"), error, file=sys.stderr)
    return loudness_highlights(path, duration)


def loudness_highlights(path, duration):
    # Fallback: bursts above the previous 10 seconds of the mix.
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(path),
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "-",
    ]
    levels = []
    with sp.Popen(cmd, stdout=sp.PIPE) as process:
        while samples := process.stdout.read(16000):
            pcm = array.array("h", samples)
            levels.append(10 * math.log10(1 + sum(x * x for x in pcm) / len(pcm)))
        if process.wait():
            raise ValueError(t("decode"))
    scores = []
    for i in range(3, len(levels) - 1):
        previous = levels[max(0, i - 10) : i]
        level = (levels[i] + levels[i + 1]) / 2
        if level > 32:
            scores.append((level - 0.75 * sum(previous) / len(previous), i))
    chosen = []
    for _, i in sorted(scores, reverse=True):
        start = min(duration - 60, max(0, i - 30))
        if all(abs(start - other) >= 60 for other, _ in chosen):
            chosen.append((start, 60))
        if len(chosen) == SHORTS_PER_RECORDING:
            break
    return chosen


def render(
    path,
    dest,
    start,
    length,
    wide,
    tracks,
    portrait=False,
    talking=False,
    side=None,
    frame=None,
    titled=True,
    camera=None,
):
    # camera: (file, offset) of the full-resolution camera (camera.py), or None.
    camera = camera if portrait and side in ("left", "right") else None
    if wide:
        layout = (
            "[0:v]fps=30,split[a][b];[a]crop=iw/2:ih:0:0,scale=1080:608[game];"
            "[b]crop=iw/2:ih:iw/2:0,scale=1080:608[cam];"
            "[cam]pad=1080:1920:0:320:0x18251f[base];"
            "[base][game]overlay=0:940[canvas];"
        )
    else:
        layout = (
            "[0:v]fps=30,split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,"
            "crop=270:480,gblur=sigma=14,eq=brightness=-0.16,scale=1080:1920[base];"
            "[b]scale=1080:1080:force_original_aspect_ratio=decrease:force_divisible_by=2[game];"
            "[base][game]overlay=(W-w)/2:(H-h)/2[canvas];"
        )
    graph = layout + "[canvas]setsar=1[portrait];"
    if portrait and (wide or side):
        graph = replay.split_graph("wide" if wide else side, frame, camera and "camera")
        if camera:
            # A camera file that starts late or ends early holds its first or last frame.
            late = max(0.0, -(start + camera[1]))
            graph = (
                f"[3:v]tpad=start_mode=clone:start_duration={late:.3f}"
                f":stop_mode=clone:stop_duration={cameras.MAX_GAP}[camera];" + graph
            )
    elif portrait:
        # Camera is slightly right of centre in the 1920x1080 scene.
        anchor = 0.56 if talking else 0.5
        graph = (
            "[0:v]fps=30,scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920:(iw-ow)*{anchor}:(ih-oh)/2,setsar=1[portrait];"
        )
    # Reframing must retain the source's branding, independent of later settings.
    logo = None if dest.stem.endswith("-clean") else config.load()["defaults"].get("logo")
    render_clean = None
    if logo:
        # A custom logo may be anywhere, so cropping the top cannot remove it.
        render_clean = dest.with_name(dest.stem + PLAIN_SUFFIX)
        graph += "[portrait]split[original][picture];"
    if unbranded(dest):
        graph += "[portrait]null[v]"
    elif portrait or logo:
        x, y = (logo["x"], logo["y"]) if logo else (40, 64)
        picture = "picture" if logo else "portrait"
        graph += (
            "[1:v]scale=150:150[mascot];[2:v]scale=250:-2[logo];"
            f"[{picture}][mascot]overlay={x}:{y}[branded];"
            f"[branded][logo]overlay={x + 114}:{y + 15}[v]"
        )
    else:
        y = 52 if wide else 285
        graph += (
            "[1:v]scale=210:210[avatar];[2:v]scale=430:-2[logo];"
            f"[portrait][avatar]overlay=205:{y}[frog];[frog][logo]overlay=440:{y + 4}[v]"
        )
    extra = []
    if camera:
        extra = ["-ss", f"{max(0.0, start + camera[1]):.3f}", "-i", str(camera[0])]
    if portrait and titled:
        title = dest.with_suffix(".png")
        try:
            models.require("whisper", "qwen", "mmproj", "llama")
            sp.run(
                [
                    config.python(),
                    HERE / "title.py",
                    path,
                    str(start),
                    str(length),
                    title,
                ],
                check=True,
                timeout=180,
            )
        except (OSError, ValueError, sp.SubprocessError) as error:
            print(t("clean_clip"), error, file=sys.stderr)
        else:
            style = title_overlay.style_for({"titleStyle": title_overlay.preset_for(title)})
            extra += ["-i", str(title)]
            graph = graph.removesuffix("[v]") + "[ready];"
            base = "ready"
            if not render_clean:
                render_clean = dest.with_name(dest.stem + "-clean.mp4")
                graph += "[ready]split[original][titlebase];"
                base = "titlebase"
            gate = f":enable='lt(t,{style['seconds']})'" if style["seconds"] else ""
            graph += f"[{base}][{4 if camera else 3}:v]overlay=(W-w)*{style['x'] / 100}:(H-h)*{style['y'] / 100}{gate}[v]"
    audio = "0:a:0"
    if wide and tracks == 2:
        graph += ";[0:a:0][0:a:1]amix=inputs=2:duration=longest[mix]"
        audio = "[mix]"
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-ss",
        str(start),
        "-i",
        str(path),
        "-i",
        str(config.brand("avatar")),
        "-i",
        str(config.brand("wordmark")),
        *extra,
        "-filter_complex",
        graph,
    ]
    if render_clean and audio == "[mix]":
        cmd[-1] += ";[mix]asplit[mainaudio][cleanaudio]"
        audio = "[mainaudio]"
    options = [
        "-t",
        str(length),
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
    ]
    cmd.extend(["-map", "[v]", "-map", audio, *options, str(dest)])
    if render_clean:
        clean_audio = "[cleanaudio]" if audio == "[mainaudio]" else audio
        cmd.extend(
            ["-map", "[original]", "-map", clean_audio, *options, str(render_clean)]
        )
    sp.run(cmd, check=True)


def signature(path):
    stat = path.stat()
    return hashlib.sha256(
        f"{path}:{stat.st_size}:{stat.st_mtime_ns}".encode()
    ).hexdigest()[:16]


def generate(path, output):
    key = signature(path)
    folder = output / (path.stem[:48] + "-" + key)
    if folder.exists() or folder.name in library.deleted(output):
        return
    info = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    tracks = sum(s["codec_type"] == "audio" for s in info["streams"])
    if not tracks:
        raise ValueError(t("audio"))
    wide = abs(video["width"] / video["height"] - 32 / 9) < 0.02
    obs = config.load()["obs"]
    scenes = obs["scenes"]
    replayed = path.name.startswith(obs["replayPrefix"])
    scene, side = replay.scene_for(path)
    talking = scene == scenes["talking"]
    if scene not in (scenes["gaming"], scenes["coding"]) or (video["width"], video["height"]) != (
        1920,
        1080,
    ):
        side = None
    # Gaming and Coding recordings are vertical too, with the camera on top;
    # the Frogius Shorts profile already records 9:16, so it only gets the logo.
    vertical = video["height"] > video["width"]
    portrait = replayed or side is not None or vertical
    duration = float(info["format"]["duration"])
    if not (replayed or vertical) and duration < MIN_RECORDING:
        # A false start: remember it so the timer does not look at it again.
        library.forget(output, folder.name)
        print(path, t("too_short", seconds=MIN_RECORDING), file=sys.stderr)
        return
    # A saved replay is already the moment to keep: one clip, up to the 3-minute Shorts limit.
    frame = replay.DEFAULT_FRAME.get(side) if portrait and not wide else None
    whole = (replayed or vertical) and duration <= 180
    cuts = [(0, duration)] if whole else highlights(path, duration, side)
    if portrait and not cuts:
        cuts = [(0, min(60, float(info["format"]["duration"])))]
    cam = None
    if portrait and side in ("left", "right") and not wide:
        try:
            cam = cameras.match(path, duration, side, cuts, writing)
        except cameras.Pending:
            # The camera file is still being written; the next scan tries again.
            return
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        for i, (start, length) in enumerate(cuts, 1):
            render(
                path,
                Path(temp) / f"{i}-od-{int(start)}s.mp4",
                start,
                length,
                wide,
                tracks,
                portrait,
                talking,
                side,
                frame,
                camera=(
                    (cam["path"], cam["offsets"][i - 1])
                    if cam and cam["offsets"][i - 1] is not None
                    else None
                ),
            )
        if key != signature(path):
            raise ValueError(t("recording_changed"))
        if portrait and (wide or side):
            (Path(temp) / "split.json").write_text(
                json.dumps(
                    {
                        "scene": scene,
                        "cameraHeight": 608,
                        "side": "wide" if wide else side,
                        "frame": frame,
                        "source": str(path),
                        **({"camera": cam} if cam else {}),
                    }
                )
            )
        (Path(temp) / "cuts.json").write_text(json.dumps(cuts))
        Path(temp).rename(folder)
    print(folder)


def writing(path):
    """True while a program, OBS, has the file open for writing.

    Players such as Haruna only read it, so an open preview no longer
    holds the clip back.
    """
    target = str(path)
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            for fd in (proc / "fd").iterdir():
                try:
                    if os.readlink(fd) != target:
                        continue
                    flags = (proc / "fdinfo" / fd.name).read_text().split("flags:")[1]
                    if int(flags.split()[0], 8) & 0o3:  # O_WRONLY or O_RDWR
                        return True
                except (OSError, IndexError, ValueError):
                    continue
        except OSError:
            continue
    return False


def scan():
    output = library.current()
    prefix = config.load()["obs"]["replayPrefix"]
    since = (output / ".since").stat().st_mtime
    # Source Record's camera files are inputs of other recordings, never Shorts of their own.
    camera_folder = cameras.folder()
    for directory in config.sources():
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if (
                path.suffix.lower() not in (".mkv", ".mp4")
                or path.is_symlink()
                or path.parent == camera_folder
            ):
                continue
            try:
                delay = 5 if path.name.startswith(prefix) else 60
                if (
                    since < path.stat().st_mtime < time.time() - delay
                    and not writing(path)
                ):
                    generate(path, output)
            except Exception as error:
                print(path, error, file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        generate(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
    elif sys.argv[1:] == ["--scan"]:
        scan()
    else:
        sys.exit("shorts.py INPUT OUTPUT_DIR | --scan")
