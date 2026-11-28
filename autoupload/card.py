"""Draw branded 4:5 graphic cards for text-led posts.

Three layouts:

* text card         label, headline, body, optional corner icon
* myth/fact card    a struck-through myth above the fact
* image card        a picture on top with the label and headline below

Wrap words in ``*asterisks*`` to print them in the highlight colour.
Colours, the footer lines and the small print come from ``[brand]`` in
``autoupload.toml``; an account can override any of them under
``[accounts.NAME.brand]``. Odia text is drawn with the bundled Noto Sans
Oriya font.
"""

from __future__ import annotations

import math
from pathlib import Path

WIDTH, HEIGHT = 1080, 1350
MARGIN = 96
ICONS = ("sun", "drop", "shield", "moon", "check", "spark")

_HERE = Path(__file__).parent / "fonts"
_LATIN = {
    "bold": [
        "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
        "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "regular": [
        "/usr/share/fonts/opentype/inter/Inter-Regular.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
}
_ODIA = {
    "bold": _HERE / "noto-sans-oriya-oriya-700-normal.woff",
    "regular": _HERE / "noto-sans-oriya-oriya-400-normal.woff",
}
_cache: dict = {}


def _is_odia(ch: str) -> bool:
    return "଀" <= ch <= "୿" or ch in "।॥‌‍"


def has_odia(text: str) -> bool:
    return any("଀" <= ch <= "୿" for ch in text)


def _latin(weight: str, size: int):
    from PIL import ImageFont

    key = ("latin", weight, size)
    if key not in _cache:
        for path in _LATIN[weight]:
            if Path(path).is_file():
                _cache[key] = ImageFont.truetype(path, size)
                break
        else:
            _cache[key] = ImageFont.load_default(size=size)
    return _cache[key]


def _odia(weight: str, size: int):
    from PIL import ImageFont

    key = ("odia", weight, size)
    if key not in _cache:
        # RAQM shapes the conjuncts and vowel signs correctly.
        _cache[key] = ImageFont.truetype(
            str(_ODIA[weight]), size, layout_engine=ImageFont.Layout.RAQM
        )
    return _cache[key]


def _runs(text: str) -> list[tuple[bool, str]]:
    """Split text into (is_odia, chunk) runs; spaces stay with the run before."""
    runs: list[tuple[bool, str]] = []
    for ch in text:
        odia = _is_odia(ch)
        if ch.isspace() and runs:
            odia = runs[-1][0]
        if runs and runs[-1][0] == odia:
            runs[-1] = (odia, runs[-1][1] + ch)
        else:
            runs.append((odia, ch))
    return runs


def _length(draw, text: str, weight: str, size: int) -> float:
    return sum(
        draw.textlength(chunk, font=(_odia if odia else _latin)(weight, size))
        for odia, chunk in _runs(text)
    )


def _text(draw, xy, text: str, weight: str, size: int, fill, anchor: str = "l") -> float:
    """Draw mixed-script text on a baseline. ``anchor`` is l, m or r."""
    x, y = xy
    width = _length(draw, text, weight, size)
    if anchor == "m":
        x -= width / 2
    elif anchor == "r":
        x -= width
    for odia, chunk in _runs(text):
        font = (_odia if odia else _latin)(weight, size)
        draw.text((x, y), chunk, font=font, fill=fill, anchor="ls")
        x += draw.textlength(chunk, font=font)
    return width


def _words(text: str) -> list[list[tuple[str, bool]]]:
    """Paragraphs of (word, highlighted) pairs, from ``*marked*`` text."""
    paragraphs = []
    for paragraph in text.split("\n"):
        words, on = [], False
        for raw in paragraph.split():
            if raw.startswith("*"):
                on = True
            words.append((raw.replace("*", ""), on))
            if raw.rstrip(".,;:!?।").endswith("*"):
                on = False
        paragraphs.append(words)
    return paragraphs


def _wrap(draw, text: str, weight: str, size: int, max_width: int):
    space = _length(draw, " ", weight, size)
    lines = []
    for words in _words(text):
        line, used = [], 0.0
        for word, hl in words:
            w = _length(draw, word, weight, size)
            if line and used + space + w > max_width:
                lines.append(line)
                line, used = [], 0.0
            used += (space if line else 0) + w
            line.append((word, hl, w))
        lines.append(line)
    return lines


def _fit(draw, text, weight, sizes, max_width, max_height, spacing=1.25):
    """Largest size from ``sizes`` whose wrapped text fits the box."""
    if has_odia(text):
        spacing += 0.22  # Odia vowel signs need more room between lines
    for size in sizes:
        lines = _wrap(draw, text, weight, size, max_width)
        height = int(len(lines) * size * spacing)
        space = _length(draw, " ", weight, size)
        widest = max((sum(w for _, _, w in l) + space * (len(l) - 1) for l in lines), default=0)
        if height <= max_height and widest <= max_width:
            break
    return size, lines, int(size * spacing), height


def _block(draw, xy, lines, weight, size, line_height, fill, highlight=None, strike=None) -> int:
    """Draw wrapped lines from a top-left corner; returns the y below them."""
    x0, y = xy
    space = _length(draw, " ", weight, size)
    for line in lines:
        x, base = x0, y + int(size * 0.86)
        for word, hl, w in line:
            _text(draw, (x, base), word, weight, size, highlight if hl and highlight else fill)
            x += w + space
        if strike and line:
            mid = base - size * 0.30
            draw.line((x0, mid, x - space, mid), fill=strike, width=5)
        y += line_height
    return y


def _pill(draw, xy, text: str, brand: dict) -> int:
    x, y = xy
    text = text if has_odia(text) else text.upper()
    width = _length(draw, text, "bold", 30) + 56
    draw.rounded_rectangle((x, y, x + width, y + 60), radius=30, fill=brand["text"])
    _text(draw, (x + 28, y + 41), text, "bold", 30, brand["background"])
    return y + 60


def _icon(card, name: str, box, color: str) -> None:
    """A large, faint line icon. Drawn at 3x and scaled down for smooth edges."""
    from PIL import Image, ImageColor, ImageDraw

    x0, y0, size = box
    s = size * 3
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rgba = ImageColor.getrgb(color)[:3] + (80,)
    clear = (0, 0, 0, 0)
    w = s // 22
    c = s / 2
    if name == "sun":
        r = s * 0.20
        d.ellipse((c - r, c - r, c + r, c + r), outline=rgba, width=w)
        for k in range(8):
            a = math.pi * k / 4
            d.line(
                (c + math.cos(a) * s * 0.30, c + math.sin(a) * s * 0.30,
                 c + math.cos(a) * s * 0.44, c + math.sin(a) * s * 0.44),
                fill=rgba, width=w,
            )
    elif name == "drop":
        r, cy = s * 0.28, s * 0.62
        outer = [(c, s * 0.06)] + [
            (c + math.sin(a) * r, cy - math.cos(a) * r)
            for a in [math.radians(t) for t in range(55, 306, 5)]
        ]
        d.polygon(outer, fill=rgba)
        k = (r - w) / r
        inner = [(c, s * 0.06 + w * 2.2)] + [
            (c + math.sin(a) * r * k, cy - math.cos(a) * r * k)
            for a in [math.radians(t) for t in range(55, 306, 5)]
        ]
        d.polygon(inner, fill=clear)
    elif name == "shield":
        pts = [(c, s * 0.08), (s * 0.84, s * 0.22), (s * 0.84, s * 0.52), (c, s * 0.92),
               (s * 0.16, s * 0.52), (s * 0.16, s * 0.22), (c, s * 0.08)]
        d.line(pts, fill=rgba, width=w, joint="curve")
        d.line([(s * 0.36, s * 0.48), (s * 0.46, s * 0.59), (s * 0.66, s * 0.37)],
               fill=rgba, width=w, joint="curve")
    elif name == "moon":
        r = s * 0.36
        d.ellipse((c - r, c - r, c + r, c + r), fill=rgba)
        d.ellipse((c - r * 0.45, c - r * 1.15, c + r * 1.45, c + r * 0.75), fill=clear)
    elif name == "check":
        r = s * 0.40
        d.ellipse((c - r, c - r, c + r, c + r), outline=rgba, width=w)
        d.line([(s * 0.32, s * 0.52), (s * 0.45, s * 0.65), (s * 0.69, s * 0.37)],
               fill=rgba, width=w, joint="curve")
    elif name == "spark":
        a, b = s * 0.44, s * 0.09
        d.polygon([(c, c - a), (c + b, c - b), (c + a, c), (c + b, c + b),
                   (c, c + a), (c - b, c + b), (c - a, c), (c - b, c - b)], fill=rgba)
    layer = layer.resize((size, size), Image.LANCZOS)
    card.paste(layer, (int(x0), int(y0)), layer)


def _tint(base: str, other: str, amount: float) -> tuple:
    from PIL import ImageColor

    x, y = ImageColor.getrgb(base)[:3], ImageColor.getrgb(other)[:3]
    return tuple(round(a + (b - a) * amount) for a, b in zip(x, y))


def _footer(draw, brand: dict, cue: str) -> int:
    """Draw the footer and return the y above which content must stay."""
    mid = WIDTH // 2
    y = HEIGHT - 56
    if brand.get("disclaimer"):
        # Set apart in its own tinted strip along the bottom edge.
        band = 72
        draw.rectangle((0, HEIGHT - band, WIDTH, HEIGHT), fill=_tint(brand["background"], brand["text"], 0.08))
        _text(draw, (mid, HEIGHT - band / 2 + 8), brand["disclaimer"], "regular", 22, brand["text"], "m")
        y = HEIGHT - band - 34
    name, tagline, mono = brand["name"], brand.get("tagline", ""), brand.get("monogram", "")
    badge = 86 if mono else 0
    gap = 26 if mono else 0
    top = y - (86 if tagline else 44)
    bar = " | "
    if tagline and bar in name and bar in tagline:
        # Both lines are split by a bar: stack the bars on the centre line,
        # with the left parts ending at it and the right parts starting from it.
        n_left, n_right = name.split(bar, 1)
        t_left, t_right = tagline.split(bar, 1)
        pad = 16
        left_w = max(_length(draw, n_left, "bold", 38), _length(draw, t_left, "regular", 28))
        _text(draw, (mid - pad, y - 44), n_left, "bold", 38, brand["text"], "r")
        _text(draw, (mid + pad, y - 44), n_right, "bold", 38, brand["text"])
        _text(draw, (mid - pad, y), t_left, "regular", 28, brand["muted"], "r")
        _text(draw, (mid + pad, y), t_right, "regular", 28, brand["muted"])
        draw.line((mid, y - 78, mid, y + 6), fill=brand["accent"], width=3)
        left = mid - pad - left_w - gap - badge
    else:
        name_w = _length(draw, name, "bold", 38)
        tag_w = _length(draw, tagline, "regular", 28) if tagline else 0
        text_w = max(name_w, tag_w)
        left = mid - (badge + gap + text_w) / 2
        centre = left + badge + gap + text_w / 2
        if tagline:
            _text(draw, (centre, y - 44), name, "bold", 38, brand["text"], "m")
            _text(draw, (centre, y), tagline, "regular", 28, brand["muted"], "m")
        else:
            _text(draw, (centre, y - 8), name, "bold", 38, brand["text"], "m")
    if mono:
        cy = (top + y) / 2 + 4
        draw.ellipse((left, cy - badge / 2, left + badge, cy + badge / 2), fill=brand["text"])
        _text(draw, (left + badge / 2, cy + 12), mono, "bold", 34, brand["accent"], "m")
    if brand.get("handle"):
        _text(draw, (WIDTH - MARGIN, y), brand["handle"], "regular", 26, brand["muted"], "r")
    rule = top - 34
    draw.line((MARGIN, rule, WIDTH - MARGIN, rule), fill=brand["accent"], width=3)
    if cue:
        shown = cue if has_odia(cue) else cue.upper()
        _text(draw, (mid, rule - 26), shown, "bold", 21, brand["muted"], "m")
        return rule - 78
    return rule - 44


def render(
    out: Path,
    brand: dict,
    *,
    label: str,
    title: str = "",
    body: str = "",
    myth: str = "",
    fact: str = "",
    image: Path | None = None,
    icon: str = "",
    page: str = "",
    cue: str | None = None,
    myth_word: str = "MYTH",
    fact_word: str = "FACT",
) -> Path:
    from PIL import Image, ImageDraw, ImageOps

    card = Image.new("RGB", (WIDTH, HEIGHT), brand["background"])
    draw = ImageDraw.Draw(card)
    inner = WIDTH - 2 * MARGIN
    highlight = brand.get("highlight") or brand["accent"]
    bottom = _footer(draw, brand, brand.get("cue", "") if cue is None else cue)

    if image is not None:
        photo_h = 620
        with Image.open(image) as photo:
            photo = ImageOps.exif_transpose(photo).convert("RGB")
            card.paste(ImageOps.fit(photo, (WIDTH, photo_h), Image.LANCZOS), (0, 0))
        top = photo_h + 44
        y = _pill(draw, (MARGIN, top), label, brand) + 30
        size, lines, lh, _ = _fit(draw, title, "bold", range(70, 38, -4), inner, bottom - y)
        _block(draw, (MARGIN, y), lines, "bold", size, lh, brand["text"], highlight)
    elif myth or fact:
        top = MARGIN
        y = _pill(draw, (MARGIN, top), label, brand) + 64
        half = (bottom - y - 70) // 2
        _text(draw, (MARGIN, y + 30), myth_word, "bold", 34, brand["muted"])
        size, lines, lh, height = _fit(draw, myth, "bold", range(62, 34, -4), inner, half - 56)
        _block(draw, (MARGIN, y + 56), lines, "bold", size, lh, brand["muted"], strike=brand["accent"])
        y = y + 56 + height + 60
        _text(draw, (MARGIN, y + 30), fact_word, "bold", 34, highlight)
        size, lines, lh, _ = _fit(draw, fact, "bold", range(62, 34, -4), inner, bottom - y - 56)
        _block(draw, (MARGIN, y + 56), lines, "bold", size, lh, brand["text"], highlight)
    else:
        top = MARGIN
        if icon in ICONS:
            _icon(card, icon, (WIDTH - MARGIN - 300, bottom - 310, 300), brand["accent"])
            draw = ImageDraw.Draw(card)
        y = _pill(draw, (MARGIN, top), label, brand) + 72
        title_room = (bottom - y) * (0.5 if body else 1.0)
        size, lines, lh, _ = _fit(draw, title, "bold", range(92, 46, -4), inner, title_room)
        y = _block(draw, (MARGIN, y), lines, "bold", size, lh, brand["text"], highlight) + 44
        if body:
            room = bottom - y - (250 if icon in ICONS else 0)
            size, lines, lh, _ = _fit(
                draw, body, "regular", range(44, 28, -2), inner, room, spacing=1.45
            )
            _block(draw, (MARGIN, y), lines, "regular", size, lh, brand["text"], highlight)

    if page:  # slide counter for carousels, level with the label
        _text(draw, (WIDTH - MARGIN, top + 41), page, "bold", 28, brand["muted"], "r")

    out.parent.mkdir(parents=True, exist_ok=True)
    card.save(out, "JPEG", quality=92, optimize=True)
    return out
