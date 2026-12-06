"""Convert TrueType/Google Font text into crisp SVG <path> elements."""

from __future__ import annotations

from functools import lru_cache

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


@lru_cache(maxsize=8)
def _load_font(font_path: str) -> TTFont:
    return TTFont(font_path)


def measure_text_width(
    text: str,
    font_path: str,
    font_size: float,
    letter_spacing: float = 0.0,
) -> float:
    """Return total advance width of `text` in pixels for the given font and size."""
    font = _load_font(font_path)
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    scale = font_size / font["head"].unitsPerEm
    width = 0.0
    for ch in text:
        glyph_name = cmap.get(ord(ch))
        if glyph_name:
            adv, _ = hmtx[glyph_name]
            width += adv * scale + letter_spacing
    return max(0.0, width - (letter_spacing if text else 0.0))


def text_to_svg_path(
    text: str,
    font_path: str,
    font_size: float,
    x: float,
    y: float,
    fill: str = "#191816",
    letter_spacing: float = 0.0,
    align: str = "left",
) -> tuple[str, float]:
    """Render `text` using `font_path` as an SVG <path> at baseline `(x, y)`.

    Supports `align` = 'left', 'center', or 'right'.
    Returns `(svg_path_element, total_width_px)`.
    """
    font = _load_font(font_path)
    cmap = font.getBestCmap()
    glyph_set = font.getGlyphSet()
    hmtx = font["hmtx"]
    scale = font_size / font["head"].unitsPerEm

    total_width = measure_text_width(text, font_path, font_size, letter_spacing)
    if align == "center":
        start_x = x - total_width / 2.0
    elif align == "right":
        start_x = x - total_width
    else:
        start_x = x

    svg_pen = SVGPathPen(glyph_set)
    cursor_x = start_x
    for ch in text:
        glyph_name = cmap.get(ord(ch))
        if not glyph_name:
            continue
        t_pen = TransformPen(svg_pen, (scale, 0, 0, -scale, cursor_x, y))
        glyph_set[glyph_name].draw(t_pen)
        adv, _ = hmtx[glyph_name]
        cursor_x += adv * scale + letter_spacing

    commands = svg_pen.getCommands()
    if not commands:
        return "", total_width
    return f'<path d="{commands}" fill="{fill}"/>', total_width
