"""Generate short captions with an active word, centered on the scene divider."""

import re
from pathlib import Path
from PIL import ImageFont

from i18n import t

FONTS = {
    "Fredoka": "Fredoka-Bold.ttf",
    "DejaVu Sans": "DejaVuSans-Bold.ttf",
    "Anton": "Anton-Regular.ttf",
    "Righteous": "righteous.ttf",
    "Bangers": "bangers.ttf",
    "Bebas Neue": "bebasneue.ttf",
    "Rubik Mono One": "rubikmonoone.ttf",
    "Press Start 2P": "pressstart2p.ttf",
}
DEFAULT = dict(
    font="Fredoka",
    size=87,
    color="#ffffff",
    accent="#ffe600",
    effect="words",
    upper=True,
)


def validate(settings):
    s = {**DEFAULT, **settings}
    if not (
        isinstance(s["font"], str) and s["font"] in FONTS
        and type(s["size"]) == int
        and 38 <= s["size"] <= 132
        and s["effect"] in ("words", "plain", "box", "glow", "pop", "single")
        and type(s["upper"]) == bool
        and all(isinstance(s[k], str) and re.fullmatch(r"#[a-fA-F0-9]{6}", s[k]) for k in ("color", "accent"))
    ):
        raise ValueError(t("caption_settings"))
    return s


def bgr(color):
    return color[5:7] + color[3:5] + color[1:3]


HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Words,{font},{size},&H00{rgb},&H00{rgb},&H00060606,&H88000000,{bold},0,0,0,100,100,0,0,{border},{outline},4,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def stamp(t):
    m, cs = divmod(round(t * 100), 6000)
    return f"0:{m:02}:{cs // 100:02}.{cs % 100:02}"


def layout(words, y, settings):
    s = validate(settings)
    effect = s["effect"]
    face = FONTS[s["font"]]
    if s["font"] != "DejaVu Sans":
        face = Path(__file__).parent / "fonts" / face
    font = ImageFont.truetype(face, s["size"])
    groups = []
    for word in words:
        text = word.word.strip().translate(str.maketrans("", "", "{}\\\r\n"))
        if s["upper"]:
            text = text.upper()
        if not text:
            continue
        if (
            not groups
            or effect == "single"
            or len(groups[-1]) >= 4
            or word.start - groups[-1][-1][2] > 0.45
            or font.getlength(" ".join([w[0] for w in groups[-1]] + [text])) > 900
        ):
            groups.append([])
        groups[-1].append((text, word.start, word.end))
    events = []
    normal = bgr(s["color"])
    accent = bgr(s["accent"])
    header = HEADER.format(
        **s,
        rgb=normal,
        bold=-1 if s["font"] in ("Fredoka", "DejaVu Sans") else 0,
        border=3 if effect == "box" else 1,
        outline=max(2, s["size"] // 13),
    )
    for group in groups:
        size = min(
            s["size"],
            int(
                s["size"] * 900 / max(1, font.getlength(" ".join(w[0] for w in group)))
            ),
        )
        for i, (_, start, end) in enumerate(group):
            if i + 1 < len(group):
                end = group[i + 1][1]
            if stamp(start) == stamp(end) or end <= start:
                continue
            line = " ".join(
                (r"{\c&H" + accent + "&}" + text + r"{\c&H" + normal + "&}")
                if j == i and effect != "plain"
                else text
                for j, (text, _, _) in enumerate(group)
            )
            fx = {
                "glow": r"\3c&H" + accent + r"&\blur9\bord5",
                "pop": r"\fscx90\fscy90\t(0,90,\fscx100\fscy100)",
            }.get(effect, "")
            events.append((start, end, f"{{\\pos(540,{y})\\fs{size}{fx}}}{line}"))
    return header, events


def dialogue(start, end, line):
    return f"Dialogue: 0,{stamp(start)},{stamp(end)},Words,,0,0,0,,{line}\n"


def captions(words, y, settings):
    header, events = layout(words, y, settings)
    return header + "".join(dialogue(*event) for event in events) if events else ""
