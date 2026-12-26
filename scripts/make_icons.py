import os
from PIL import Image, ImageDraw

def bezier(p0, p1, p2, p3, steps=40):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts

def build_icon():
    S = 1024
    img = Image.new("RGBA", (S, S))
    draw = ImageDraw.Draw(img)

    for y in range(S):
        t = y / (S - 1)
        draw.line([(0, y), (S, y)], fill=(int(30 - 15 * t), int(41 - 18 * t), int(59 - 17 * t), 255))

    pts = (
        bezier((512, 144), (632, 192), (732, 212), (840, 232)) +
        bezier((840, 232), (840, 528), (752, 736), (512, 880)) +
        bezier((512, 880), (272, 736), (184, 528), (184, 232)) +
        bezier((184, 232), (292, 212), (392, 192), (512, 144))
    )

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    shield = Image.new("RGBA", (S, S))
    sd = ImageDraw.Draw(shield)
    for y in range(144, 881):
        t = (y - 144) / (880 - 144)
        sd.line([(0, y), (S, y)], fill=(int(203 - 132 * t), int(213 - 128 * t), int(225 - 120 * t), 255))
    img.paste(shield, (0, 0), mask)
    draw.line(pts + [pts[0]], fill=(226, 232, 240, 180), width=8)

    draw.rounded_rectangle([456, 332, 568, 660], radius=28, fill=(16, 185, 129, 255))
    draw.rounded_rectangle([348, 440, 676, 552], radius=28, fill=(16, 185, 129, 255))

    img.resize((512, 512), Image.Resampling.LANCZOS).save("icon-512.png")
    img.resize((192, 192), Image.Resampling.LANCZOS).save("icon-192.png")

if __name__ == "__main__":
    if not (os.path.exists("icon-192.png") and os.path.exists("icon-512.png")):
        build_icon()
