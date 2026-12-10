"""Draws the deck's own artwork: background, network, QR code, and the crops of the real screenshots.

Run with a Python that has Pillow and segno: `python pitch/make_assets.py`.
The screenshots in assets/ (p_*.png at phone width, d_*.png at desktop width) are captures of the product
itself: the answers from a local `onrecord serve`, the scoreboard from the deployed service, 10 Dec 2026.
"""
import math
import random
from pathlib import Path

import segno
from PIL import Image, ImageDraw, ImageFilter

A = Path(__file__).parent / "assets"
NAVY, GLOW, CYAN = (7, 11, 20), (16, 32, 62), (53, 214, 230)
LIVE = "https://onrecord-c1.polandcentral.cloudapp.azure.com/"


def background():
    w, h = 1920, 1080
    mask = Image.radial_gradient("L").resize((3000, 2400)).point(lambda v: 255 - min(255, int(v * 1.5)))
    canvas = Image.new("L", (w, h), 0)
    canvas.paste(mask, (w - 1900, -1250))
    im = Image.composite(Image.new("RGB", (w, h), GLOW), Image.new("RGB", (w, h), NAVY), canvas)
    d = ImageDraw.Draw(im, "RGBA")
    for x in range(24, w, 48):
        for y in range(24, h, 48):
            d.point((x, y), fill=(255, 255, 255, 26))
    im.save(A / "bg.png")


def network():
    """An abstract transmission network: no real geography is implied."""
    s, w, h = 2, 2880, 1620
    rnd = random.Random(1911)
    nodes = [((c + .5 + rnd.uniform(-.38, .38)) * w / 12, (r + .5 + rnd.uniform(-.38, .38)) * h / 7)
             for c in range(12) for r in range(7) if rnd.random() > .12]
    edges = set()
    for i, (x, y) in enumerate(nodes):
        near = sorted(range(len(nodes)), key=lambda j: math.dist((x, y), nodes[j]))[1:4]
        edges |= {tuple(sorted((i, j))) for j in near[:rnd.choice((2, 2, 3))]}
    im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, j in edges:
        d.line([nodes[i][0] * s, nodes[i][1] * s, nodes[j][0] * s, nodes[j][1] * s], fill=CYAN + (90,), width=3 * s)
    for x, y in nodes:
        r = rnd.choice((7, 7, 9, 13)) * s
        d.ellipse([x * s - r, y * s - r, x * s + r, y * s + r], fill=NAVY + (255,), outline=CYAN + (220,), width=3 * s)
    im = im.resize((w, h), Image.LANCZOS)
    glow = im.filter(ImageFilter.GaussianBlur(14))
    Image.alpha_composite(glow, im).save(A / "net.png")


def qr():
    segno.make(LIVE, error="m").save(str(A / "qr.png"), scale=20, border=2, dark="#070B14", light="#FFFFFF")


def crops():
    Image.open(A / "d_score.png").crop((355, 435, 1805, 945)).save(A / "score_crop.png")
    Image.open(A / "d_spike.png").crop((396, 480, 1806, 4000)).save(A / "answer_desktop.png")


if __name__ == "__main__":
    background(), network(), qr(), crops()
    print(*sorted(p.name for p in A.iterdir()))
