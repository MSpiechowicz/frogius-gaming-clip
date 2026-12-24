"""Pair a recording with the full-resolution camera file from OBS Source Record.

The Source Record filter on the Webcam source writes the camera alone, at its
native resolution, to its own folder whenever OBS records or saves a replay.
The pair is found by time (file end and duration), then the exact offset is
measured by comparing the camera overlay in the recording with the camera
file, frame by frame. Anything unclear leaves the overlay crop in place.
"""

import json
from pathlib import Path
import subprocess as sp
import sys
import time

import config
from i18n import t

FPS = 30
SIZE = (64, 36)
# Files that ended further apart than this are not the same recording.
WINDOW = 30
# How far the measured offset may differ from the one the file times suggest.
SEARCH = 3.0
# The longest stretch of a cut that is compared; the offset does not change within a file.
SAMPLE = 60
MIN_PEAK = 0.3
MIN_MARGIN = 0.1
MIN_IMAGE = 0.6
# Source Record may start a little after the recording: up to this much missing
# camera at either end of a cut is filled with its first or last frame.
MAX_GAP = 3.0
# A replay's camera file may still be written shortly after the replay itself.
SETTLE = 300


class Pending(Exception):
    """A matching camera file is still being written: try again later."""


def folder(cfg=None):
    value = (cfg or config.load())["obs"].get("camera", "").strip()
    if not value:
        return None
    path = config.expand(value).resolve()
    return path if path.is_dir() else None


def probe(path):
    info = json.loads(
        sp.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-of", "json", str(path)],
            timeout=60,
        )
    )
    return float(info["format"]["duration"])


def candidates(main, duration, directory, busy):
    """Camera files that ended near the recording, with a first guess of the offset."""
    end = main.stat().st_mtime
    found = []
    for path in directory.iterdir():
        if path.suffix.lower() not in (".mkv", ".mp4") or path.is_symlink():
            continue
        cam_end = path.stat().st_mtime
        if abs(cam_end - end) > WINDOW:
            continue
        if busy(path):
            if time.time() - end < SETTLE:
                raise Pending(path)
            continue
        cam_duration = probe(path)
        # camera time = recording time + offset
        guess = (end - duration) - (cam_end - cam_duration)
        overlap = min(end, cam_end) - max(end - duration, cam_end - cam_duration)
        if overlap >= duration / 2:
            found.append((overlap, path, cam_duration, guess))
    return [(p, d, g) for _, p, d, g in sorted(found, key=lambda f: -f[0])]


def gray(path, start, length, vf):
    import numpy as np

    w, h = SIZE
    raw = sp.run(
        [
            "ffmpeg", "-nostdin", "-v", "error",
            "-ss", f"{max(0, start):.3f}", "-t", f"{length:.3f}", "-i", str(path),
            "-map", "0:v:0",
            "-vf", f"{vf},fps={FPS},scale={w}:{h}:flags=area,format=gray",
            "-f", "rawvideo", "-",
        ],
        stdout=sp.PIPE,
        check=True,
        timeout=600,
    ).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def overlay_crop(side):
    """The camera overlay in the 1920x1080 scene, inside its frame and name tag."""
    x = 88 if side == "left" else 1384
    return f"crop=448:252:{x}:742"


# The same view in the native camera: the 480x270 overlay at (x-16, 738) is the
# camera scaled by 1/4, so the overlay crop is this region of a 1920x1080 frame.
CAMERA_CROP = "scale=1920:1080,crop=1792:1008:64:16"


def _rows(frames):
    """Each frame as a zero-mean unit vector; blank (flat) frames become zeros."""
    import numpy as np

    v = frames.reshape(len(frames), -1)
    v = v - v.mean(axis=1, keepdims=True)
    n = np.linalg.norm(v, axis=1, keepdims=True)
    return np.where(n > 1e-3, v / np.maximum(n, 1e-3), 0), n[:, 0] > 1e-3


def _scores(a, b):
    """Mean per-frame correlation of a with b at every lag of b."""
    import numpy as np

    va, ok = _rows(a)
    vb, _ = _rows(b)
    if ok.sum() < FPS:
        return None
    grid = va @ vb.T  # grid[i, j]: frame i of a against frame j of b
    lags = len(b) - len(a) + 1
    rows = np.arange(len(a))
    return np.array([grid[rows, rows + lag][ok].mean() for lag in range(lags)])


def offset(main, side, start, length, cam, cam_duration, guess):
    """The camera offset for one cut, or None when the match is not clear."""
    import numpy as np

    # The camera may start after the cut does: compare a later part of the cut,
    # so that every offset within SEARCH of the guess lies inside the camera file.
    end = start + length
    start = start + max(0.0, SEARCH - start - guess)
    length = min(end - start, SAMPLE)
    if length < 2:
        return None
    a = gray(main, start, length, overlay_crop(side))
    begin = start + guess - SEARCH
    b = gray(cam, begin, length + 2 * SEARCH, CAMERA_CROP)
    if len(a) < 2 * FPS or len(b) < len(a):
        return None
    # Changes between frames two apart: sharp in time, and a repeated frame does not blank them.
    motion = _scores(a[2:] - a[:-2], b[2:] - b[:-2])
    if motion is None:
        return None
    best = int(motion.argmax())
    others = np.concatenate([motion[: max(0, best - 3)], motion[best + 4 :]])
    margin = motion[best] - (others.max() if len(others) else -1.0)
    if motion[best] < MIN_PEAK or margin < MIN_MARGIN:
        return None
    # The same picture as well: an unrelated or mirrored file fails here.
    image = _scores(a, b[best : best + len(a)])
    if image is None or image[0] < MIN_IMAGE:
        return None
    found = begin + best / FPS - start
    return round(found, 3)


def match(main, duration, side, cuts, busy):
    """{"path", "offsets"} for the camera file of a recording, or None.

    offsets has one entry per cut; None keeps the overlay crop for that cut.
    """
    directory = folder()
    if directory is None:
        return None
    try:
        for cam, cam_duration, guess in candidates(Path(main), duration, directory, busy)[:2]:
            offsets = []
            for start, length in cuts:
                found = offset(main, side, start, length, cam, cam_duration, guess)
                if found is not None and (
                    start + found < -MAX_GAP or start + found + length > cam_duration + MAX_GAP
                ):
                    found = None
                offsets.append(found)
            if any(o is not None for o in offsets):
                print(t("camera_used", file=cam.name, offsets=offsets), file=sys.stderr)
                return {"path": str(cam), "offsets": offsets}
        print(t("camera_fallback", file=Path(main).name), file=sys.stderr)
    except Pending:
        raise
    except (OSError, ValueError, sp.SubprocessError) as error:
        print(t("camera_fallback", file=Path(main).name), error, file=sys.stderr)
    return None
