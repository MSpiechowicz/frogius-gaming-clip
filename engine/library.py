"""One destination for the OBS timer, editor, and desktop launcher."""

from pathlib import Path
import tempfile

import config
from i18n import t


def current():
    return config.output()


def validate(path, sources):
    path = config.expand(path).resolve()
    if not path.is_dir() or path in (Path("/"), Path.home().resolve(), *sources):
        raise ValueError(t("separate_folder"))
    marker = path / ".since"
    if marker.is_symlink() or (marker.exists() and not marker.is_file()):
        raise ValueError(t("invalid_folder"))
    return path


def choose(path, cfg=None):
    cfg = config.load() if cfg is None else cfg
    try:
        path = validate(path, config.sources(cfg))
        with tempfile.TemporaryFile(dir=path):
            pass
        marker = path / ".since"
        if not marker.exists():
            marker.touch(exist_ok=False)
    except OSError as exc:
        raise ValueError(t("folder_write")) from exc
    config.save(dict(cfg, output=str(path)))
    return path


def deleted(output):
    """Folder names removed in the editor, so the timer does not rebuild them."""
    marker = output / ".deleted"
    if not marker.is_file() or marker.is_symlink():
        return set()
    return set(marker.read_text().splitlines())


def forget(output, name):
    marker = output / ".deleted"
    if marker.is_symlink():
        raise ValueError(t("invalid_folder"))
    with marker.open("a") as out:
        out.write(name + "\n")


if __name__ == "__main__":
    print(current())
