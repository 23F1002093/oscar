"""Draw the Oscar logo as PNG + ICO (for the Windows shortcut, Discord avatar, GitHub).

Same geometry as app/static/oscar-logo.svg (64x64 units). Needs Pillow:
    .venv\\Scripts\\python -m pip install pillow
    .venv\\Scripts\\python scripts\\make_icons.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "app" / "static"
SS = 1024           # drawing size (supersampled), downscaled at the end
U = SS / 64         # one SVG unit in pixels


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def gradient(stops, p0, p1):
    """Linear gradient image along the line p0 -> p1 (in SVG units)."""
    img = Image.new("RGB", (SS, SS))
    px = img.load()
    (x0, y0), (x1, y1) = [(a * U, b * U) for a, b in (p0, p1)]
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    cols = [(o, hex_rgb(c)) for o, c in stops]
    for y in range(0, SS):
        for x in range(0, SS):
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
            for (o1, c1), (o2, c2) in zip(cols, cols[1:]):
                if t <= o2:
                    k = (t - o1) / (o2 - o1) if o2 > o1 else 0
                    px[x, y] = tuple(int(a + (b - a) * k) for a, b in zip(c1, c2))
                    break
    return img


def main():
    ring_grad = gradient([(0, "#4F46E5"), (0.55, "#8B5CF6"), (1, "#22D3EE")], (8, 58), (52, 10))
    spark_grad = gradient([(0, "#A78BFA"), (1, "#22D3EE")], (39, 21), (57, 3))

    ring = Image.new("L", (SS, SS), 0)
    d = ImageDraw.Draw(ring)
    cx, cy, r, w = 30 * U, 34 * U, 19 * U, 9 * U
    box = [cx - r - w / 2, cy - r - w / 2, cx + r + w / 2, cy + r + w / 2]
    d.arc(box, start=-15, end=285, fill=255, width=int(w))          # gap at the top-right
    for ang in (-15, 285):                                            # round line caps
        ex, ey = cx + r * math.cos(math.radians(ang)), cy + r * math.sin(math.radians(ang))
        d.ellipse([ex - w / 2, ey - w / 2, ex + w / 2, ey + w / 2], fill=255)
    d.ellipse([cx - 4.5 * U, cy - 4.5 * U, cx + 4.5 * U, cy + 4.5 * U], fill=255)  # centre dot

    spark = Image.new("L", (SS, SS), 0)
    d = ImageDraw.Draw(spark)
    sx, sy, R = 47 * U, 13 * U, 9 * U                                 # 4-point star (astroid)
    pts = [(sx + R * math.cos(t) ** 3, sy + R * math.sin(t) ** 3)
           for t in (i * 2 * math.pi / 400 for i in range(400))]
    d.polygon(pts, fill=255)

    logo = Image.new("RGBA", (SS, SS), (0, 0, 0, 0))
    logo.paste(ring_grad, (0, 0), ring)
    logo.paste(spark_grad, (0, 0), spark)
    dot = Image.new("L", (SS, SS), 0)
    ImageDraw.Draw(dot).ellipse([57 * U - 2.2 * U, 24 * U - 2.2 * U, 57 * U + 2.2 * U, 24 * U + 2.2 * U], fill=255)
    logo.paste(Image.new("RGB", (SS, SS), hex_rgb("#22D3EE")), (0, 0), dot)

    big = logo.resize((512, 512), Image.LANCZOS)
    big.save(OUT / "oscar-512.png")
    # Discord / GitHub avatars look best on a solid background
    avatar = Image.new("RGBA", (512, 512), hex_rgb("#0F1115") + (255,))
    avatar.alpha_composite(logo.resize((400, 400), Image.LANCZOS), (56, 56))
    avatar.save(OUT / "oscar-avatar.png")
    logo.resize((256, 256), Image.LANCZOS).save(
        OUT / "oscar.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote oscar-512.png, oscar-avatar.png, oscar.ico")


if __name__ == "__main__":
    main()
