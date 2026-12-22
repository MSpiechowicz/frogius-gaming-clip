"""Messages for the editor worker and command-line tools."""

import json
from pathlib import Path
import config

CATALOGUES = {
    lang: json.loads((Path(__file__).parent / "locales" / f"{lang}.json").read_text())
    for lang in config.LANGUAGES
}


def t(key, **kw):
    try:
        lang = config.load()["language"]
    except (OSError, ValueError, TypeError, AttributeError):
        lang = "en"
    message = CATALOGUES.get(lang, {}).get(key, CATALOGUES["en"].get(key, key))
    return message.format(**kw)
