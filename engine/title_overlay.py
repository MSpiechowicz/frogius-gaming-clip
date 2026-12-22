"""One transparent title image for the editor and FFmpeg."""

from pathlib import Path
import re
import json
import math
import random
import config
import i18n

ROOT = Path(__file__).parent
DESIGNS = json.loads((ROOT / "designs.json").read_text())
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageColor

DEFAULT = dict(
    x=50,
    y=25,  # upper third: clear of the YouTube and TikTok bottom overlays
    size=100,
    color="#5ad15e",
    seconds=5,
    design="frogius",
    autoColor=True,
    autoDesign=True,
    split=0,  # words on the first line; 0 = automatic, all words = one line
)


def preset_for(path):
    sidecar = path.with_suffix(".style.json")
    if sidecar.is_file() and not sidecar.is_symlink():
        return json.loads(sidecar.read_text())
    return {}


def valid_position(style):
    return all(
        type(style[k]) in (int, float) and low <= style[k] <= high
        for k, low, high in (("x", 0, 100), ("y", 0, 100), ("size", 36, 112))
    )


def style_for(edit, defaults=None):
    if defaults is None:
        defaults = config.load()["defaults"]
    style = {**DEFAULT, **defaults.get("title", {}), **edit.get("titleStyle", {})}
    if not (
        valid_position(style)
        and type(style["seconds"]) in (int, float)
        and 0 <= style["seconds"] <= 120
        and style["design"] in DESIGNS
        and type(style["split"]) is int
        and 0 <= style["split"] <= 60
        and isinstance(style["autoDesign"], bool)
        and isinstance(style["autoColor"], bool)
        and re.fullmatch(r"#[a-fA-F0-9]{6}", style["color"])
    ):
        raise ValueError(i18n.t("title_style"))
    return style


def forced(words, style):
    """Lines the user chose, or None for automatic breaking."""
    n = style.get("split", 0)
    if not n or len(words) < 2:
        return None
    if n >= len(words):
        return [" ".join(words)]
    return [" ".join(words[:n]), " ".join(words[n:])]


def render(edit):
    style = style_for(edit)
    text = " ".join(edit["title"].split())
    if style["design"] == "steel":
        return steel(text, style)
    if style["design"] != "classic":
        return headline(text, style)
    face = config.brand("titleFont")
    if not text.isascii():
        face = "DejaVuSans-Bold.ttf"
    for size in range(int(style["size"]), 17, -2):
        font = ImageFont.truetype(face, size)
        lines = forced(text.split(), style)
        if not lines:
            lines = []
            for word in text.split():
                if lines and font.getlength(lines[-1] + " " + word) <= 935:
                    lines[-1] += " " + word
                else:
                    lines.append(word)
        if len(lines) <= 2 and all(font.getlength(line) <= 935 for line in lines):
            break
    image = Image.new("RGBA", (1080, 330))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text(
            (540, 80 + i * (size + 10)),
            line,
            font=font,
            anchor="mm",
            fill=style["color"],
            stroke_width=max(2, size // 13),
            stroke_fill="#14231b",
        )
    bounds = image.getbbox()
    if not bounds:
        raise ValueError(i18n.t("enter_title"))
    image = image.crop(bounds)
    image.info["fit"] = size  # font size actually used after fitting the frame width
    return image


def headline(text, style):
    design = style["design"]
    neon = design in ("neon", "night")
    name = DESIGNS[design]["font"]
    if not text.isascii():
        name = {
            "Orbitron": "righteous",
            "creepster": "bangers",
            "fredoka": "righteous",
        }.get(name, name)
    face = ROOT / "fonts" / (name + ".ttf")
    words = (text if design in ("frogius", "pop") else text.upper()).split()
    if not words:
        raise ValueError(i18n.t("enter_title"))
    size = int(style["size"])
    while True:
        font = ImageFont.truetype(face, size)
        if name in ("Orbitron", "cinzel"):
            font.set_variation_by_axes([900])
        if name == "fredoka":
            font.set_variation_by_axes([700, 100])
        lines = forced(words, style) or [" ".join(words)]
        if not forced(words, style) and len(words) > 1 and (len(text) > 10 or font.getlength(lines[0]) > 920):
            # Prefer two balanced lines and avoid leaving a connector at the end.
            def score(i):
                a, b = (
                    font.getlength(" ".join(words[:i])),
                    font.getlength(" ".join(words[i:])),
                )
                return (
                    max(a, b)
                    + abs(a - b) * 0.25
                    + (
                        size
                        if words[i - 1] in ("I", "A", "AND", "THE", "TO", "Z", "W")
                        else 0
                    )
                )

            cut = min(range(1, len(words)), key=score)
            lines = [" ".join(words[:cut]), " ".join(words[cut:])]
        width = max(map(font.getlength, lines))
        if width <= 910 or size <= 8:
            break
        size = max(8, min(size - 1, int(size * 910 / width)))
    accent = ImageColor.getrgb(style["color"])
    rows = []
    for i, line in enumerate(lines):
        first = i == 0
        color = (
            accent
            if i == len(lines) - 1
            else ((255, 173, 226) if neon else (255, 255, 255))
        )
        if design == "frogius":
            color = accent if first else (255, 122, 26)  # orange GAMING of the bandana logo
        if design in ("night", "ice", "gold", "fire", "quest", "ink"):
            color = accent if first else (255, 255, 255)
        stroke = max(2, round(size * (0.045 if neon or design == "minimal" else 0.08)))
        pad = 30

        def mask_for(extra):
            img = Image.new("L", (1080, 260))
            ImageDraw.Draw(img).text(
                (540, 130), line, font=font, anchor="mm", fill=255, stroke_width=extra
            )
            return img

        mask = mask_for(0)
        outline = mask_for(stroke)
        box = outline.getbbox()
        if not box:
            raise ValueError(i18n.t("font_chars"))
        x, y, r, b = box
        box = (x - pad, y - pad, r + pad, b + pad)
        mask = mask.crop(box)
        outline = outline.crop(box)
        w, h = mask.size
        layer = Image.new("RGBA", (w, h))

        def paint(fill, shape, dx=0, dy=0):
            layer.paste(fill, (dx, dy, w + dx, h + dy), shape)

        if design in ("frogius", "pop", "comic", "ink"):
            rim = mask_for(stroke + max(4, size // 16)).crop(box)
            paint("#482814" if design == "frogius" else "#221138", rim, 0, 9)
            paint("white", rim)
        elif design in ("news", "tactical", "western"):
            pen = ImageDraw.Draw(layer)
            pen.rounded_rectangle(
                (8, 17, w - 8, h - 12),
                radius=4,
                fill="#0b1018",
                outline=accent,
                width=3,
            )
            if design == "news":
                pen.rectangle((8, 17, 19, h - 12), fill=accent)
        elif design in ("retro", "glitch"):
            paint("#ff287a", outline, -9, 4)
            paint("#19dcff", outline, 9, -3)
        elif design == "arcade":
            paint("#361b6e", outline, 7, 9)
        elif design != "minimal":
            paint("#080811", outline, 0, 7)
        paint("#1d2b1f" if design == "frogius" else "#100d18", outline)
        top, bottom = color, color
        if design in (
            "action",
            "comic",
            "pop",
            "retro",
            "neon",
            "gold",
            "fire",
            "quest",
            "ice",
            "frogius",
        ):
            top = tuple(round(c + (255 - c) * 0.52) for c in color)
            bottom = tuple(round(c * 0.72) for c in color)
        if design == "frogius" and first and color == (90, 209, 94):
            top, bottom = (194, 255, 156), (42, 148, 64)
        if design == "frogius" and not first:
            top, bottom = (255, 176, 74), (217, 82, 10)
        if design == "fire":
            bottom = (255, 48, 0)
        if design == "ice":
            bottom = (35, 129, 252)
        if design == "gold":
            top, bottom = (255, 246, 165), (204, 118, 30)
        if design == "action":
            bottom = tuple(round(c * k) for c, k in zip(color, (0.98, 0.52, 0.45)))
        grad = Image.new("RGB", (1, h))
        for j in range(h):
            t = max(0, min(1, (j - pad) / max(1, h - 2 * pad)))
            if design in ("retro", "gold") and 0.45 < t < 0.52:
                t = 1
            if design == "glitch" and j % 6 == 0:
                t = 0.95
            start, end = (top, color) if t < 0.5 else (color, bottom)
            f = 2 * t if t < 0.5 else 2 * t - 1
            grad.putpixel(
                (0, j), tuple(round(a + (b - a) * f) for a, b in zip(start, end))
            )
        paint(grad.resize((w, h)), mask)
        if design in ("action", "news", "ink"):
            layer = layer.transform(
                (w + int(h * 0.19) + 2, h),
                Image.Transform.AFFINE,
                (1, 0.19, -h * 0.19, 0, 1, 0),
                Image.Resampling.BICUBIC,
            )
        if design in ("comic", "horror"):
            layer = layer.rotate(
                3 if first else -2, Image.Resampling.BICUBIC, expand=True
            )
        rows.append(layer.crop(layer.getbbox()))
    gap = (
        19
        if design in ("neon", "quest", "minimal")
        else (-3 if design in ("frogius", "action", "pop") else 3)
    )
    art = Image.new(
        "RGBA", (1080, 100 + sum(r.height for r in rows) + gap * (len(rows) - 1))
    )
    y = 50
    for i, r in enumerate(rows):
        if design in ("neon", "quest", "minimal") and i:
            pen = ImageDraw.Draw(art)
            pen.line((180, y - 10, 900, y - 10), fill=accent, width=2)
            if design != "minimal":
                pen.polygon(
                    [(530, y - 10), (540, y - 16), (550, y - 10), (540, y - 4)],
                    fill="white",
                )
        art.alpha_composite(r, ((1080 - r.width) // 2, y))
        y += r.height + gap
    shadow = Image.new("RGBA", art.size, accent if neon else "#000000")
    shadow.putalpha(
        art.getchannel("A").filter(ImageFilter.GaussianBlur(12 if neon else 6))
    )
    shadow.alpha_composite(art)
    shadow = shadow.crop(shadow.getbbox())
    shadow.info["fit"] = size  # font size actually used after fitting the frame width
    return shadow



def _ramp(h, top, bottom, y0=0, y1=None):
    """Vertical colour gradient image, 1 px wide."""
    y1 = h if y1 is None else y1
    g = Image.new("RGB", (1, h))
    for j in range(h):
        t = max(0.0, min(1.0, (j - y0) / max(1, y1 - y0)))
        g.putpixel((0, j), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return g


def steel(text, style):
    """Grim war-plate: scratched blue steel wings, heavy sliced headline, stencil second line."""
    S = 2  # supersample, downscale at the end
    rng = random.Random(text)
    words = text.upper().split()
    if not words:
        raise ValueError(i18n.t("enter_title"))

    def heavy(px):
        font = ImageFont.truetype(ROOT / "fonts/saira.ttf", px)
        font.set_variation_by_axes([900, 112])
        return font

    def stencil(px):
        return ImageFont.truetype(ROOT / "fonts/blackopsone.ttf", px)

    # Plate width is about text + 3.7 cap heights; it must stay inside 1080.
    def plan(size, main, sub):
        f, g = heavy(size), stencil(round(size * 0.6))
        cap = f.getbbox("H", anchor="ls")
        C = -cap[1]
        T = f.getlength(main)
        return max(T + 3.7 * C, g.getlength(sub) + 5.6 * C if sub else 0) / 1064

    main, sub = " ".join(words), ""
    size = int(style["size"]) * 1.15
    chosen = forced(words, style)
    if chosen:
        main, sub = (chosen + [""])[:2]
    elif len(words) > 1 and plan(size, main, "") > 1:
        f, g = heavy(100), stencil(60)
        C100 = -f.getbbox("H", anchor="ls")[1]

        def roomy(i):  # second line leaves room for the red bars beside it
            return g.getlength(" ".join(words[i:])) <= f.getlength(" ".join(words[:i])) - 3.2 * C100

        cuts = [i for i in range(1, len(words)) if roomy(i)] or range(1, len(words))
        cut = min(cuts, key=lambda i: plan(size, " ".join(words[:i]), " ".join(words[i:])))
        main, sub = " ".join(words[:cut]), " ".join(words[cut:])
    while plan(size, main, sub) > 1 and size > 10:
        size = max(10, min(size - 1, size / plan(size, main, sub)))
    size = int(size)

    font = heavy(size * S)
    C = -font.getbbox("H", anchor="ls")[1]  # cap height, the unit for everything
    T = round(font.getlength(main))
    W = 1080 * S
    cx = W // 2
    y0 = round(0.35 * C)
    base = y0 + round(1.62 * C)  # baseline of the headline
    sub_px = round(size * 0.6) * S
    if sub:  # shrink a wide second line so the red bars fit beside it, down to 0.42
        room = T - 4.1 * C
        sub_px = max(round(size * 0.42) * S, min(sub_px, int(sub_px * room / stencil(sub_px).getlength(sub))))
    sfont = stencil(sub_px)
    sC = -sfont.getbbox("H", anchor="ls")[1]
    sT = round(sfont.getlength(sub)) if sub else 0
    sbase = base + round(0.38 * C) + sC
    half = T // 2
    tip = half + round(1.84 * C)
    foot = y0 + round(2.42 * C)  # bottom of the wings
    tab_half = (sT // 2 + round(0.55 * C)) if sub else round(0.9 * C)
    tab_bottom = (sbase + round(0.33 * C)) if sub else foot + round(0.22 * C)
    H = tab_bottom + round(0.6 * C)

    def mirror(left):
        return left + [(2 * cx - x, y) for x, y in reversed(left)]

    # Outer silhouette, left half from the top centre going round anticlockwise.
    crest = round(0.62 * C)
    left = [
        (cx, y0 - round(0.12 * C)),
        (cx - crest, y0 - round(0.12 * C)),
        (cx - crest - round(0.12 * C), y0),
        (cx - tip, y0),
    ]
    edge_a = (cx - tip, y0)
    edge_b = (cx - half + round(0.05 * C), foot)

    def on_edge(t):
        return (edge_a[0] + (edge_b[0] - edge_a[0]) * t, edge_a[1] + (edge_b[1] - edge_a[1]) * t)

    for t in (0.34, 0.58, 0.8):  # stepped teeth sticking out of the slanted edge
        x, y = on_edge(t)
        x2, y2 = on_edge(t + 0.07)
        out = round(0.3 * C)
        left += [(x, y), (x - out, y), (x - out + round(0.05 * C), y + round(0.1 * C)), (x2 - round(0.1 * C), y2), (x2, y2)]
    left += [
        edge_b,
        (cx - tab_half - round(0.24 * C), foot),
        (cx - tab_half, tab_bottom),
        (cx, tab_bottom),
    ]
    outer = mirror(left)

    # Raised inner panel.
    ib = foot - round(0.2 * C)
    inner = mirror([
        (cx, y0 + round(0.2 * C)),
        (cx - half - round(0.5 * C), y0 + round(0.2 * C)),
        (cx - half - round(0.62 * C), y0 + round(0.34 * C)),
        (cx - half - round(1.08 * C), y0 + round(0.34 * C)),
        (cx - half + round(0.28 * C), ib - round(0.3 * C)),
        (cx - half + round(0.7 * C), ib - round(0.3 * C)),
        (cx - half + round(0.95 * C), ib),
        (cx - tab_half - round(0.05 * C), ib),
        (cx - tab_half + round(0.17 * C), tab_bottom - round(0.17 * C)),
        (cx, tab_bottom - round(0.17 * C)),
    ])

    def poly(pts, grow=0):
        m = Image.new("L", (W, H))
        d = ImageDraw.Draw(m)
        d.polygon(pts, fill=255)
        if grow > 0:
            d.line(pts + pts[:1], fill=255, width=2 * grow, joint="curve")
        elif grow < 0:
            d.line(pts + pts[:1], fill=0, width=-2 * grow, joint="curve")
        return m

    def tex(dark, light, scratches):
        """Mottled blue steel with scratches."""
        blot = Image.frombytes("L", (W // 40 + 2, H // 40 + 2), rng.randbytes((W // 40 + 2) * (H // 40 + 2)))
        blot = blot.resize((W, H), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(6 * S))
        fine = Image.frombytes("L", (W // 6 + 1, H // 6 + 1), rng.randbytes((W // 6 + 1) * (H // 6 + 1)))
        fine = fine.resize((W, H), Image.Resampling.BICUBIC)
        grain = Image.frombytes("L", (W, H), rng.randbytes(W * H))
        mix = Image.blend(Image.blend(blot, fine, 0.5), grain, 0.3)
        mix = mix.point(lambda v: max(0, min(255, (v - 128) * 1.6 + 128)))
        t = Image.merge("RGB", [mix.point(lambda v, a=a, b=b: round(a + (b - a) * v / 255)) for a, b in zip(dark, light)])
        t = t.convert("RGBA")
        lines = Image.new("RGBA", (W, H))
        pen = ImageDraw.Draw(lines)
        for _ in range(scratches):
            x, y = rng.uniform(0, W), rng.uniform(0, H)
            L = rng.uniform(0.08, 0.9) * C
            a = rng.choice([rng.uniform(-1.2, -0.3), rng.uniform(0.3, 1.2), rng.uniform(-3.14, 3.14)])
            dx, dy = L * math.cos(a), L * math.sin(a)
            bright = rng.random() < 0.7
            pen.line(
                (x, y, x + dx, y + dy),
                fill=(220, 236, 246, rng.randint(30, 110)) if bright else (10, 20, 30, rng.randint(40, 110)),
                width=1 if rng.random() < 0.85 else S,
            )
        t.alpha_composite(lines)
        return t

    n = int(W * H / (900 * S * S) * (100 / max(size, 40)) ** 0.5)
    art = Image.new("RGBA", (W, H))
    outer_m = poly(outer)
    # black keyline + soft shadow beyond the plate
    shadow = poly(outer, round(0.04 * C)).filter(ImageFilter.GaussianBlur(0.06 * C))
    art.paste((4, 8, 12), (0, 0), shadow)
    steel_out = tex((44, 70, 94), (106, 142, 170), n)
    art.paste(steel_out, (0, 0), outer_m)

    def rim(pts, light, dark, w):
        # bright bevel just inside the edge, dark line just outside
        band = Image.new("L", (W, H))
        band.paste(poly(pts, w), (0, 0))
        band.paste(0, (0, 0), poly(pts))
        art.paste(dark, (0, 0), band)
        band = poly(pts)
        band.paste(0, (0, 0), poly(pts, -w))
        art.paste(light, (0, 0), band)

    rim(outer, (196, 212, 224), (8, 12, 16), max(2, round(0.03 * C)))
    # inner panel: slightly darker, raised by a shadow
    inner_m = poly(inner)
    drop = poly(inner, round(0.05 * C)).filter(ImageFilter.GaussianBlur(0.05 * C))
    art.paste((10, 16, 22), (0, round(0.02 * C)), drop.point(lambda v: v * 0.85))
    steel_in = tex((40, 66, 90), (100, 136, 164), n)
    art.paste(steel_in, (0, 0), inner_m)
    rim(inner, (186, 204, 218), (12, 18, 24), max(2, round(0.025 * C)))
    # crest groove on top
    pen = ImageDraw.Draw(art)
    k = round(0.07 * C)
    pen.line(
        [(cx - crest + k, y0 - round(0.04 * C)), (cx - round(0.2 * C), y0 - round(0.04 * C)), (cx, y0 + round(0.1 * C)),
         (cx + round(0.2 * C), y0 - round(0.04 * C)), (cx + crest - k, y0 - round(0.04 * C))],
        fill=(14, 22, 30), width=max(2, round(0.05 * C)), joint="curve",
    )
    # vignette: darker towards the bottom of the plate
    fade = _ramp(H, (0, 0, 0), (0, 0, 0)).resize((W, H)).convert("RGBA")
    fade.putalpha(_ramp(H, (0,), (90,), y0, tab_bottom).resize((W, H)).convert("L"))
    art = Image.composite(Image.alpha_composite(art, fade), art, outer_m)

    def letters(fnt, line, baseline, cut=None):
        m = Image.new("L", (W, H))
        ImageDraw.Draw(m).text((cx, baseline), line, font=fnt, anchor="ms", fill=255)
        cap = -fnt.getbbox("H", anchor="ls")[1]
        if cut:
            gap = max(S, round(cap * 0.05))
            yc = baseline - round(cap * cut)
            m.paste(0, (0, yc, W, yc + gap))
        # chipped edges
        b = m.getbbox()
        bite = ImageDraw.Draw(m)
        for _ in range((b[2] - b[0]) // max(1, round(cap * 0.12))):
            x, y = rng.uniform(b[0], b[2]), rng.uniform(b[1], b[3])
            r = rng.uniform(0.006, 0.022) * cap
            bite.polygon([(x + r * rng.uniform(-1.5, 1.5), y + r * rng.uniform(-1.5, 1.5)) for _ in range(4)], fill=0)
        edge = m.filter(ImageFilter.MaxFilter(3))
        stroke = max(1, round(cap * 0.025))
        for _ in range(stroke):
            edge = edge.filter(ImageFilter.MaxFilter(3))
        drop = edge.filter(ImageFilter.GaussianBlur(cap * 0.06))
        art.paste((6, 10, 16), (round(cap * 0.02), round(cap * 0.06)), drop.point(lambda v: v * 0.9))
        art.paste((14, 22, 32), (0, 0), edge)
        face = _ramp(H, (252, 253, 255), (184, 198, 210), b[1], b[3]).resize((W, H)).convert("RGBA")
        wear = Image.new("RGBA", (W, H))
        wp = ImageDraw.Draw(wear)
        for _ in range((b[2] - b[0]) * (b[3] - b[1]) // round((cap * 0.13) ** 2)):
            x, y = rng.uniform(b[0], b[2]), rng.uniform(b[1], b[3])
            L = rng.uniform(0.05, 0.5) * cap
            a = rng.uniform(-3.14, 3.14)
            wp.line((x, y, x + L * math.cos(a), y + L * math.sin(a)),
                    fill=(128, 146, 162, rng.randint(25, 85)), width=1)
        for _ in range((b[2] - b[0]) // max(1, round(cap * 0.05))):
            x, y = rng.uniform(b[0], b[2]), rng.uniform(b[1], b[3])
            r = rng.uniform(0.004, 0.014) * cap
            wp.ellipse((x - r, y - r, x + r, y + r), fill=(60, 74, 88, rng.randint(80, 200)))
        face.alpha_composite(wear)
        art.paste(face, (0, 0), m)
        return b

    letters(font, main, base, cut=0.7)
    accent = ImageColor.getrgb(style["color"])
    pen = ImageDraw.Draw(art)
    bar = max(S, round(0.055 * C))
    by = base + round(0.33 * C)
    if sub:
        sb = letters(sfont, sub, sbase)
        inner_x = (cx - sb[0]) + round(0.42 * C)
    else:
        inner_x = round(0.5 * C)
        pen.polygon([(cx - round(0.22 * C), by + bar // 2), (cx, by - round(0.12 * C)), (cx + round(0.22 * C), by + bar // 2),
                     (cx, by + bar + round(0.12 * C))], fill=(196, 210, 222), outline=(12, 18, 24))
    outer_x = half - round(0.95 * C)
    for side in (-1, 1) if outer_x - inner_x >= 0.6 * C else ():
        a, c = sorted((cx + side * inner_x, cx + side * outer_x))
        pen.rectangle((a - 1, by - 1, c + 1, by + bar + 1), fill=(40, 4, 6))
        pen.rectangle((a, by, c, by + bar), fill=accent)
        pen.line((a, by, c, by), fill=tuple(min(255, v + 50) for v in accent))

    art = art.resize((1080, H // S), Image.Resampling.LANCZOS)
    art = art.crop(art.getbbox())
    art.info["fit"] = size
    return art
