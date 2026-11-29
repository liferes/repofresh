"""Render docs/demo.png for repofresh.

Draws a captured run on a Consolas grid inside a dark rounded panel, with no
window chrome and no desktop behind it, so the same input redraws the same
image.

    python make_demo.py
"""

from __future__ import annotations

import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs", "demo.png")

FONT = r"C:\Windows\Fonts\consola.ttf"
FONT_B = r"C:\Windows\Fonts\consolab.ttf"
SIZE = 15 * 2
LH = 22 * 2
PAD_X = 26 * 2
PAD_Y = 22 * 2
RADIUS = 10 * 2

BG = (13, 17, 23, 255)
BORDER = (48, 54, 61, 255)
TEXT = (201, 209, 217, 255)
DIM = (139, 148, 158, 255)
FAINT = (110, 118, 129, 255)
GREEN = (63, 185, 80, 255)
YELLOW = (210, 153, 34, 255)
BLUE = (88, 166, 255, 255)
RED = (248, 81, 73, 255)

# (text, color) with a per-line color; segments use the tuple form below.
PROMPT = [("C:\\demo>", FAINT)]
LINES: list[list[tuple[str, tuple]]] = [
    [("repofresh 1.0.0", TEXT)],
    [("5 repos", DIM)],
    [],
    [("  snapfind      ", TEXT), ("WARN", YELLOW), ("   0 topics   no CI workflow   no releases", DIM)],
    [("  envcheck      ", TEXT), ("OK", GREEN), ("     7 topics   CI green         release v1.0.0", DIM)],
    [("  ocusage       ", TEXT), ("NOTE", BLUE), ("   9 topics   CI green         no releases", DIM)],
    [("  disk-cleaner  ", TEXT), ("NOTE", BLUE), ("  12 topics   CI green         no releases", DIM)],
    [("  everyagent    ", TEXT), ("OK", GREEN), ("    14 topics   CI green         release v1.4.1", DIM)],
    [],
    [("  snapfind", TEXT)],
    [("    ", TEXT), ("WARN", YELLOW), ("  no topics", TEXT)],
    [("          fix: gh repo edit --add-topic ...", FAINT)],
    [("    ", TEXT), ("WARN", YELLOW), ("  docs/demo.gif is 2.1 MB", TEXT)],
    [("          fix: move it out of the repo", FAINT)],
    [("    ", TEXT), ("WARN", YELLOW), ("  no CI workflow", TEXT)],
    [("          fix: add .github/workflows/ci.yml", FAINT)],
    [],
    [("  3 warning(s), 0 failure(s)", DIM)],
]


def main() -> None:
    font = ImageFont.truetype(FONT, SIZE)
    font_b = ImageFont.truetype(FONT_B, SIZE)

    cell_w = font.getlength("M")
    widest = max(
        sum(font.getlength(part) for part, _ in line)
        for line in [PROMPT + [(" repofresh", TEXT)]] + LINES
    )

    width = int(cell_w * 4 + PAD_X * 2 + widest + 8)
    height = PAD_Y * 2 + LH * (len(LINES) + 2)

    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        [(0, 0), (width - 1, height - 1)], radius=RADIUS, fill=BG, outline=BORDER, width=1
    )

    y = PAD_Y
    x = PAD_X
    for part, color in PROMPT:
        draw.text((x, y), part, font=font, fill=color)
        x += font.getlength(part)
    x += cell_w * 0.6
    draw.text((x, y), "repofresh", font=font_b, fill=TEXT)
    y += LH

    for line in LINES:
        x = PAD_X
        for part, color in line:
            draw.text((x, y), part, font=font, fill=color)
            x += font.getlength(part)
        y += LH

    image.save(OUT)
    print(f"wrote {OUT} {image.width}x{image.height}")


if __name__ == "__main__":
    main()
