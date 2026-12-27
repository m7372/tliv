#!/usr/bin/env python3
"""Generate launcher/PWA icons and the TV banner from the supplied Amir Live icon."""
import os
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "app", "src", "main", "assets", "icon.jpg")
ASSETS = os.path.join(ROOT, "app", "src", "main", "assets")
RES = os.path.join(ROOT, "app", "src", "main", "res", "mipmap-xxxhdpi")


def rgb_icon(size):
    im = Image.open(SRC).convert("RGB")
    w, h = im.size
    side = min(w, h)
    im = im.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
    return im.resize((size, size), Image.LANCZOS)


def make_banner():
    w, h = 320, 180
    base = rgb_icon(512).resize((h, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(18))
    canvas = Image.new("RGB", (w, h), (3, 7, 20))
    for x in range(w):
        t = x / max(1, w - 1)
        col = (int(2 + 14 * t), int(8 + 24 * t), int(22 + 52 * t))
        ImageDraw.Draw(canvas).line([(x, 0), (x, h)], fill=col)
    glow = base.resize((w, h), Image.LANCZOS)
    canvas = Image.blend(canvas, glow, 0.22)
    icon = rgb_icon(118)
    mask = Image.new("L", (118, 118), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 117, 117], radius=24, fill=255)
    canvas.paste(icon, ((w - 118) // 2, (h - 118) // 2), mask)
    return canvas


def main():
    os.makedirs(ASSETS, exist_ok=True)
    os.makedirs(RES, exist_ok=True)
    rgb_icon(512).save(os.path.join(ASSETS, "icon-512.png"), optimize=True)
    rgb_icon(192).save(os.path.join(ASSETS, "icon-192.png"), optimize=True)
    rgb_icon(192).save(os.path.join(RES, "ic_launcher.png"), optimize=True)
    make_banner().save(os.path.join(ASSETS, "banner.png"), optimize=True)
    rgb_icon(192).save(os.path.join(ROOT, "icon.png"), optimize=True)
    print("icons written")


if __name__ == "__main__":
    main()
