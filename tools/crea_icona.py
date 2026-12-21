"""Genera assets/steptrace.ico e assets/steptrace.png dal logo dello splash."""
from pathlib import Path
from PIL import Image, ImageDraw

S = 1024
k = S / 56
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(12 * k), fill="#16191D")
pts = [(12 * k, 40 * k), (22 * k, 28 * k), (32 * k, 33 * k), (44 * k, 16 * k)]
d.line(pts, fill="#7FD1C7", width=int(4 * k), joint="curve")
for x, y in pts[1:-1]:
    r = 2 * k
    d.ellipse([x - r, y - r, x + r, y + r], fill="#7FD1C7")
d.ellipse([39.5 * k, 11.5 * k, 48.5 * k, 20.5 * k], fill="#F59E0B")
d.ellipse([8 * k, 36 * k, 16 * k, 44 * k], fill="#7FD1C7")
out = Path(__file__).resolve().parent.parent / "assets"
out.mkdir(exist_ok=True)
img.resize((256, 256), Image.LANCZOS).save(out / "steptrace.png")
img.save(out / "steptrace.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("ok", out)
