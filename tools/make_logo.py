"""Genera el logo de Epic Switcher: assets/logo.png y assets/icon.ico.

Diseño original: dos flechas en círculo (cambio) alrededor de una silueta de usuario.
Uso: python tools/make_logo.py  (requiere Pillow)
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 1024  # se dibuja en grande y luego se reduce (antialiasing)
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"

BG_TOP = (28, 30, 40)
BG_BOTTOM = (14, 22, 36)
BLUE = (0, 120, 242)
CYAN = (90, 200, 255)
WHITE = (242, 244, 248)


def gradient_bg() -> Image.Image:
    bg = Image.new("RGB", (S, S))
    px = bg.load()
    for y in range(S):
        t = y / (S - 1)
        c = tuple(round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3))
        for x in range(S):
            px[x, y] = c
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * 0.22), fill=255)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(bg, (0, 0), mask)
    return out


def arc_arrow(d: ImageDraw.ImageDraw, cx, cy, r, start, end, width, color):
    """Arco de start a end (grados, sentido horario en pantalla) con punta de flecha al final."""
    d.arc((cx - r, cy - r, cx + r, cy + r), start, end, fill=color, width=width)
    # extremos redondeados al inicio
    a0 = math.radians(start)
    rr = width / 2 - 1
    x0, y0 = cx + (r - width / 2) * math.cos(a0), cy + (r - width / 2) * math.sin(a0)
    d.ellipse((x0 - rr, y0 - rr, x0 + rr, y0 + rr), fill=color)
    # punta de flecha
    a = math.radians(end)
    mid = r - width / 2
    tip_len = width * 1.55
    half = width * 1.25
    bx, by = cx + mid * math.cos(a), cy + mid * math.sin(a)       # base sobre el arco
    tx, ty = -math.sin(a), math.cos(a)                              # tangente (sentido horario)
    nx, ny = math.cos(a), math.sin(a)                               # normal radial
    tip = (bx + tx * tip_len, by + ty * tip_len)
    p1 = (bx + nx * half, by + ny * half)
    p2 = (bx - nx * half, by - ny * half)
    d.polygon([tip, p1, p2], fill=color)


def user(d: ImageDraw.ImageDraw, cx, cy, scale, color):
    hr = 0.115 * scale
    d.ellipse((cx - hr, cy - 0.20 * scale - hr, cx + hr, cy - 0.20 * scale + hr), fill=color)
    bw, bh = 0.30 * scale, 0.36 * scale
    top = cy + 0.0 * scale
    d.chord((cx - bw, top, cx + bw, top + bh * 1.6), 180, 360, fill=color)


def make() -> Image.Image:
    img = gradient_bg()
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    c, r, w = S / 2, S * 0.335, int(S * 0.075)
    arc_arrow(d, c, c, r, 200, 325, w, BLUE)   # arriba: izquierda -> derecha
    arc_arrow(d, c, c, r, 20, 145, w, CYAN)    # abajo: derecha -> izquierda
    user(d, c, c + S * 0.03, S * 0.55, WHITE)

    glow = layer.filter(ImageFilter.GaussianBlur(S * 0.02))
    glow.putalpha(glow.getchannel("A").point(lambda v: int(v * 0.45)))
    img.alpha_composite(glow)
    img.alpha_composite(layer)
    return img


def main() -> None:
    OUT.mkdir(exist_ok=True)
    big = make()
    big.resize((512, 512), Image.LANCZOS).save(OUT / "logo.png")
    big.resize((256, 256), Image.LANCZOS).save(
        OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )
    print("Generado:", OUT / "logo.png", OUT / "icon.ico")


if __name__ == "__main__":
    main()
