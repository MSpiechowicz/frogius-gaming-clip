"""Local AI assets, resumable downloads and per-model background jobs."""

import fcntl
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import time
from urllib import error, request

import config
from i18n import t

QWEN = "Qwen3.5-4B-Q4_K_M.gguf"
REPO = "unsloth/Qwen3.5-4B-GGUF"
# Rounded download sizes from the repositories. Prefer actual sizes once known.
ESTIMATES = {"whisper": 487_000_000, "qwen": 2_740_000_000, "mmproj": 672_000_000}
# Remote filename -> path relative to the configured model directory.
CATALOGUE = {
    "whisper": ("Faster Whisper Small", "Systran/faster-whisper-small", {
        name: "whisper/" + name
        for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
    }),
    "qwen": ("Qwen3.5 4B Q4_K_M", REPO, {QWEN: QWEN}),
    "mmproj": ("Qwen3.5 vision projector", REPO, {"mmproj-F16.gguf": "mmproj.gguf"}),
}


def _size(root, key):
    """Only count complete models, even during concurrent removal."""
    size = 0
    for name in CATALOGUE[key][2].values():
        file = root / name
        try:
            if not file.is_file() or not (length := file.stat().st_size):
                return 0
        except FileNotFoundError:
            return 0
        size += length
    return size


def location(key):
    if key == "llama":
        return config.llama()
    root = config.models_dir()
    legacy = config.ENGINE / ".local"
    if key in ("whisper", "mmproj") and not _size(root, key) and _size(legacy, key):
        root = legacy
    return root / ("whisper" if key == "whisper" else next(iter(CATALOGUE[key][2].values())))


def installed(key):
    path = location(key)
    if key == "llama":
        return path.is_file() and os.access(path, os.X_OK)
    return bool(_size(path.parent, key))


def require(*keys):
    for key in keys:
        if not installed(key):
            if key == "llama":
                raise ValueError(t("llama_hint"))
            raise ValueError(t("model_missing", name=CATALOGUE[key][0]))


def _progress(root, key):
    try:
        data = json.loads((root / ".progress" / f"{key}.json").read_text())
        if (isinstance(data, dict) and data.get("state") in ("downloading", "done", "error")
                and all(type(data.get(k)) is int and data[k] >= 0 for k in ("bytes", "total"))
                and isinstance(data.get("error"), (str, type(None)))):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _interrupted(root, key):
    # A worker killed mid-transfer leaves progress behind but releases its lock.
    try:
        with (root / ".progress" / f"{key}.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return True
    except OSError:
        return False


def status(key):
    path = location(key)
    llama = key == "llama"
    root = config.models_dir()
    progress = {} if llama else _progress(root, key)
    size = 0 if llama else _size(path.parent, key)
    ready = path.is_file() and os.access(path, os.X_OK) if llama else bool(size)
    state = progress.get("state", "idle")
    if state == "downloading" and _interrupted(root, key):
        state = "error"
        progress["error"] = t("interrupted")
    if ready and state != "downloading":
        state = "done"
        progress = {}
    elif not ready and state == "done":
        state = "idle"
        progress = {}
    result = dict(
        id=key, name="llama-cli" if llama else CATALOGUE[key][0],
        installed=ready, path=str(path), state=state,
        bytes=progress.get("bytes", size), total=progress.get("total", size),
        error=progress.get("error"),
        usedFor=(["captions"] if key == "whisper" else []) + ["titles", "moments"],
        downloadable=not llama,
    )
    if llama:
        result["hint"] = t("llama_hint")
    else:
        result["sizeBytes"] = size or result["total"] or ESTIMATES[key]
    return result


def statuses():
    return [status(key) for key in (*CATALOGUE, "llama")]


def _part(dest):
    return dest.with_name(dest.name + ".part")


def _safe(root, key):
    if not isinstance(key, str) or key not in CATALOGUE:
        raise ValueError(t("unknown_model"))
    progress = root / ".progress"
    if progress.is_symlink() or (key == "whisper" and (root / "whisper").is_symlink()):
        raise ValueError(t("model_path"))
    progress.mkdir(parents=True, exist_ok=True)
    return progress / key


def _lock(prefix):
    lock = os.open(prefix.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock)
        raise ValueError(t("model_busy")) from None
    return lock


def _stream(url, dest, report):
    part = _part(dest)
    if part.is_symlink() or (part.exists() and (not part.is_file() or part.stat().st_nlink != 1)):
        raise ValueError(t("model_path"))
    offset = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    try:
        response = request.urlopen(request.Request(url, headers=headers), timeout=30)
    except error.HTTPError as exc:
        if exc.code != 416 or not offset:
            raise
        # A stale partial file may exceed the current remote file size.
        response = request.urlopen(url, timeout=30)
    with response:
        if response.status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if not match or int(match[1]) != offset:
                raise ValueError(t("model_partial"))
            total = int(match[3])
        else:  # The server may have ignored Range.
            offset = 0
            total = int(response.headers.get("Content-Length", 0))
        report(offset, total)
        with part.open("ab" if offset else "wb") as out:
            while chunk := response.read(512 * 1024):
                out.write(chunk)
                offset += len(chunk)
                report(offset, total)
        if not offset or (total and offset != total):
            raise ValueError(t("model_partial"))
    os.replace(part, dest)
    return offset


def _download(root, key, prefix):
    _, repo, files = CATALOGUE[key]
    progress = prefix.with_suffix(".json")
    done = current = total = 0
    last = 0
    last_file = next(reversed(files))

    def report(count, expected):
        nonlocal last, current, total
        current = done + count
        total = done + expected if expected and remote == last_file else ESTIMATES[key]
        if prefix.with_suffix(".cancel").exists():
            raise ValueError(t("model_cancelled"))
        if not count or time.monotonic() - last >= 0.2:
            config.write_json(progress, dict(state="downloading", bytes=current, total=total, error=None))
            last = time.monotonic()

    try:
        for remote, name in files.items():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_symlink():
                raise ValueError(t("model_path"))
            if dest.is_file() and dest.stat().st_size:
                done += dest.stat().st_size
                continue
            report(0, 0)
            url = f"https://huggingface.co/{repo}/resolve/main/{remote}"
            done += _stream(url, dest, report)
        config.write_json(progress, dict(state="done", bytes=done, total=done, error=None))
    except Exception as exc:
        config.write_json(progress, dict(state="error", bytes=current, total=total, error=str(exc)))
        return False
    return True


def manage(action, key):
    root = config.models_dir()
    prefix = _safe(root, key)
    cancel = prefix.with_suffix(".cancel")
    progress = prefix.with_suffix(".json")
    if action == "cancel":
        if _progress(root, key).get("state") == "downloading":
            config.write_json(cancel, True)
        return status(key)
    lock = _lock(prefix)
    try:
        cancel.unlink(missing_ok=True)
        if action == "remove":
            for name in CATALOGUE[key][2].values():
                dest = root / name
                dest.unlink(missing_ok=True)
                _part(dest).unlink(missing_ok=True)
            progress.unlink(missing_ok=True)
        elif action == "download":
            config.write_json(progress, dict(state="downloading", bytes=0, total=0, error=None))
            # Pass the locked descriptor so start/cancel/remove cannot race startup.
            try:
                sp.Popen(
                    [config.python(), Path(__file__).resolve(), "download", key],
                    start_new_session=True, pass_fds=(lock,),
                    env=dict(os.environ, FROGIUS_MODEL_LOCK=str(lock), FROGIUS_MODEL_ROOT=str(root)),
                    stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                )
            except OSError:
                progress.unlink(missing_ok=True)
                raise
        else:
            raise ValueError(t("unknown_action"))
    finally:
        os.close(lock)
    return status(key)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "download":
        sys.exit("models.py download {whisper,qwen,mmproj}")
    key = sys.argv[2]
    inherited = os.getenv("FROGIUS_MODEL_LOCK")
    root = Path(os.environ["FROGIUS_MODEL_ROOT"]) if inherited else config.models_dir()
    prefix = _safe(root, key)
    lock = int(inherited) if inherited else _lock(prefix)
    if not inherited:
        prefix.with_suffix(".cancel").unlink(missing_ok=True)
    if not _download(root, key, prefix):
        sys.exit(_progress(root, key)["error"])
