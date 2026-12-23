#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

Draws one square picture (1024x1024 PNG) with the Python standard library
only: a house cat sitting calmly beside a freshly knocked-over coffee mug,
coffee spilled beside it, the cat wearing a look of total innocence.

Run:  python3 main.py
Writes /output/entry.png (or ./entry.png when /output is not writable).
Deterministic: the same bytes on every run.
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024          # output image, square
SS = 2               # supersampling factor for smooth edges
W = SIZE * SS

# --- palette ---------------------------------------------------------------
CREAM = (246, 231, 206)   # wall
CREAM_LT = (253, 243, 220)  # window light
WOOD = (200, 155, 106)    # floor
WOOD_DK = (178, 132, 84)   # floor plank lines
RUG = (217, 142, 106)     # rug
RUG_DK = (198, 120, 84)   # rug border
COFFEE = (62, 36, 16)     # spilled coffee
COFFEE_DK = (46, 26, 12)  # mug mouth / coffee inside
MUG = (245, 242, 234)     # mug body
MUG_BLUE = (72, 120, 168)  # mug band
MUG_EDGE = (120, 110, 96)  # mug outline
ORANGE = (232, 149, 74)   # tabby fur
ORANGE_DK = (201, 122, 46)  # tabby stripes
ORANGE_LT = (244, 196, 138)  # chest / muzzle
PINK = (232, 150, 150)    # inner ears / nose
WHITE = (255, 255, 255)
DARK = (40, 28, 20)       # pupils / outlines
CAPTION = (74, 44, 20)    # caption text

# --- canvas ----------------------------------------------------------------
_px = bytearray(W * W * 3)


def _set(x, y, color):
    if 0 <= x < W and 0 <= y < W:
        i = (y * W + x) * 3
        _px[i], _px[i + 1], _px[i + 2] = color


def fill_rect(x0, y0, x1, y1, color):
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(W, y1)
    if x1 <= x0 or y1 <= y0:
        return
    row = bytes(color) * (x1 - x0)
    for y in range(y0, y1):
        i = (y * W + x0) * 3
        _px[i:i + len(row)] = row


def fill_ellipse(cx, cy, rx, ry, color):
    """Filled ellipse, centre/radii in output (1024) coordinates."""
    cx, cy, rx, ry = int(cx * SS), int(cy * SS), int(rx * SS), int(ry * SS)
    for dy in range(-ry, ry + 1):
        t = 1.0 - (dy * dy) / float(ry * ry)
        if t < 0:
            continue
        dx = int(rx * math.sqrt(t))
        y = cy + dy
        if 0 <= y < W:
            x0 = max(0, cx - dx)
            x1 = min(W, cx + dx + 1)
            if x1 > x0:
                row = bytes(color) * (x1 - x0)
                i = (y * W + x0) * 3
                _px[i:i + len(row)] = row


def fill_circle(cx, cy, r, color):
    fill_ellipse(cx, cy, r, r, color)


def fill_polygon(points, color):
    """Scanline polygon fill; points in output (1024) coordinates."""
    pts = [(x * SS, y * SS) for x, y in points]
    ys = [p[1] for p in pts]
    for y in range(max(0, min(ys)), min(W, max(ys) + 1)):
        xs = []
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(int(x1 + (y - y1) * (x2 - x1) / (y2 - y1)))
        xs.sort()
        for j in range(0, len(xs) - 1, 2):
            x0 = max(0, xs[j])
            x1 = min(W, xs[j + 1] + 1)
            if x1 > x0:
                row = bytes(color) * (x1 - x0)
                i = (y * W + x0) * 3
                _px[i:i + len(row)] = row


def thick_line(x0, y0, x1, y1, r, color):
    """A line drawn as a chain of filled circles (output coords)."""
    length = math.hypot(x1 - x0, y1 - y0)
    steps = max(1, int(length / max(1, r)) + 1)
    for s in range(steps + 1):
        t = s / steps
        fill_circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color)


def arc_circles(cx, cy, rx, ry, a0, a1, r, color, steps=40):
    for s in range(steps + 1):
        a = a0 + (a1 - a0) * s / steps
        fill_circle(cx + rx * math.cos(a), cy + ry * math.sin(a), r, color)


# --- 5x7 bitmap font (only the glyphs the caption needs) --------------------
FONT = {
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "t": ("00100", "00100", "01110", "00100", "00100", "00100", "00110"),
    "w": ("00000", "00000", "00000", "10101", "10101", "10101", "01010"),
    "a": ("00000", "00000", "01110", "00001", "01111", "10001", "01111"),
    "s": ("00000", "00000", "01111", "10000", "01110", "00001", "11110"),
    "n": ("00000", "00000", "10110", "11001", "10001", "10001", "10001"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    "m": ("00000", "00000", "11010", "10101", "10101", "10101", "10101"),
    "e": ("00000", "00000", "01110", "10001", "11111", "10000", "01110"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


def draw_text(text, cx, y, scale, color):
    """Centred caption; scale = output pixels per font pixel."""
    width = len(text) * 6 * scale - scale
    x = cx - width // 2
    for ch in text:
        glyph = FONT.get(ch, FONT[" "])
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    fill_rect((x + col_i * scale) * SS, (y + row_i * scale) * SS,
                              (x + (col_i + 1) * scale) * SS,
                              (y + (row_i + 1) * scale) * SS, color)
        x += 6 * scale


# --- scene -------------------------------------------------------------------
def draw_scene():
    # wall and floor
    fill_rect(0, 0, W, 640 * SS, CREAM)
    fill_rect(0, 640 * SS, W, W, WOOD)
    # soft daylight wash, top left corner only (kept small so it reads as light)
    fill_ellipse(120, 110, 170, 130, CREAM_LT)
    # floor plank lines
    for y in (700, 790, 880, 970):
        fill_rect(0, y * SS, W, (y + 4) * SS, WOOD_DK)
    # baseboard
    fill_rect(0, 632 * SS, W, 644 * SS, (214, 196, 168))

    # rug under the cat
    fill_ellipse(600, 880, 400, 105, RUG)
    fill_ellipse(600, 880, 360, 88, RUG_DK)
    fill_ellipse(600, 880, 340, 78, RUG)

    # --- coffee spill (left of the cat) ---
    fill_ellipse(300, 835, 225, 68, COFFEE)
    fill_ellipse(330, 820, 150, 45, COFFEE)
    fill_circle(120, 900, 16, COFFEE)
    fill_circle(500, 905, 12, COFFEE)
    fill_circle(455, 880, 9, COFFEE)

    # --- mug, knocked on its side, mouth facing the spill ---
    # body (slightly tilted rounded slab)
    fill_polygon([(250, 718), (428, 700), (442, 782), (262, 800)], MUG)
    fill_polygon([(250, 718), (428, 700), (432, 730), (254, 748)], MUG_BLUE)
    # rim shadow under the mug
    fill_ellipse(345, 800, 105, 14, (120, 84, 52))
    # mouth: dark ellipse where the coffee came out
    fill_ellipse(253, 759, 16, 42, COFFEE_DK)
    fill_ellipse(253, 759, 10, 30, COFFEE)
    # handle: a ring of dots on the far end
    arc_circles(438, 740, 34, 46, -1.2, 1.2, 9, MUG)
    arc_circles(438, 740, 34, 46, -1.2, 1.2, 5, MUG_EDGE)

    # --- cat: tail, body, head ---
    # tail curled around the front paws
    arc_circles(690, 905, 150, 55, 0.15, 2.6, 26, ORANGE)
    fill_circle(560, 955, 26, ORANGE_DK)
    # sitting body
    fill_ellipse(680, 780, 150, 195, ORANGE)
    fill_ellipse(680, 830, 105, 140, ORANGE_LT)   # pale chest
    # haunch
    fill_ellipse(585, 885, 95, 75, ORANGE)
    # back stripes
    for sx, sy in ((610, 660), (640, 640), (700, 640), (740, 665)):
        thick_line(sx, sy, sx + 14, sy + 34, 7, ORANGE_DK)
    # front paws
    fill_ellipse(635, 945, 42, 26, ORANGE_LT)
    fill_ellipse(725, 945, 42, 26, ORANGE_LT)

    # ears
    fill_polygon([(585, 430), (610, 330), (665, 405)], ORANGE)
    fill_polygon([(700, 405), (755, 330), (780, 430)], ORANGE)
    fill_polygon([(605, 415), (618, 355), (648, 398)], PINK)
    fill_polygon([(718, 398), (748, 355), (760, 415)], PINK)
    # head
    fill_circle(680, 480, 132, ORANGE)
    # forehead stripes
    for sx in (640, 672, 704):
        thick_line(sx, 375, sx + 6, 415, 6, ORANGE_DK)
    # muzzle
    fill_ellipse(680, 540, 78, 52, ORANGE_LT)
    # nose + mouth
    fill_polygon([(668, 512), (692, 512), (680, 528)], PINK)
    thick_line(680, 528, 680, 548, 4, DARK)
    arc_circles(668, 540, 16, 10, 0.1, 2.6, 3, DARK)
    arc_circles(692, 540, 16, 10, 0.5, 3.0, 3, DARK)

    # wide innocent eyes, pupils glancing away from the spill (to the right)
    for ex in (622, 738):
        fill_ellipse(ex, 462, 36, 44, WHITE)
        fill_circle(ex + 12, 466, 15, DARK)
        fill_circle(ex + 17, 460, 5, WHITE)
    # raised brows: the picture of innocence
    thick_line(592, 402, 648, 394, 5, ORANGE_DK)
    thick_line(712, 394, 768, 402, 5, ORANGE_DK)

    # whiskers
    for wy, dx in ((530, -1), (542, -1), (554, -1)):
        thick_line(640, wy, 640 + 95 * dx, wy - 14, 2, (120, 95, 70))
    for wy in (530, 542, 554):
        thick_line(720, wy, 815, wy - 14, 2, (120, 95, 70))

    # the denial, in small print
    draw_text("It wasn't me.", 512, 968, 4, CAPTION)


# --- PNG output ---------------------------------------------------------------
def downsample():
    """Average each SSxSS block into one output pixel."""
    out = bytearray(SIZE * SIZE * 3)
    n = SS * SS
    for oy in range(SIZE):
        for ox in range(SIZE):
            r = g = b = 0
            for dy in range(SS):
                base = ((oy * SS + dy) * W + ox * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += _px[i]
                    g += _px[i + 1]
                    b += _px[i + 2]
            o = (oy * SIZE + ox) * 3
            out[o] = r // n
            out[o + 1] = g // n
            out[o + 2] = b // n
    return bytes(out)


def png_bytes(rgb):
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + rgb[y * SIZE * 3:(y + 1) * SIZE * 3]
                   for y in range(SIZE))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    draw_scene()
    data = png_bytes(downsample())
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, "entry.png")
        with open(path, "wb") as f:
            f.write(data)
    except OSError:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "entry.png")
        with open(path, "wb") as f:
            f.write(data)
    print("wrote %s (%d bytes)" % (path, len(data)))


if __name__ == "__main__":
    main()
