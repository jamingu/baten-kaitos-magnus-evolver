"""Generate a simple, original icon for MagnusEvolver: a stylized hourglass
with a sparkle, representing 'skip the wait'. No game assets involved."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

purple = (124, 77, 200, 255)
gold = (255, 200, 60, 255)
white = (255, 255, 255, 255)

cx, cy = SIZE // 2, SIZE // 2
w, h = 110, 150
top = cy - h // 2
bottom = cy + h // 2

# Hourglass outline (two triangles meeting at the center, plus top/bottom bars)
draw.polygon(
    [(cx - w // 2, top), (cx + w // 2, top), (cx, cy)],
    fill=purple,
)
draw.polygon(
    [(cx - w // 2, bottom), (cx + w // 2, bottom), (cx, cy)],
    fill=purple,
)
bar_h = 14
draw.rounded_rectangle([cx - w // 2 - 6, top - bar_h, cx + w // 2 + 6, top], radius=6, fill=gold)
draw.rounded_rectangle([cx - w // 2 - 6, bottom, cx + w // 2 + 6, bottom + bar_h], radius=6, fill=gold)

# Sand: a bit pooled at the bottom, a trickle through the neck
draw.polygon(
    [(cx - 22, bottom - 8), (cx + 22, bottom - 8), (cx, cy + 20)],
    fill=gold,
)
draw.rectangle([cx - 3, cy - 6, cx + 3, cy + 20], fill=gold)

# Sparkle (4-pointed star) over the top-right to suggest "instant/magic"
def sparkle(x, y, s, color):
    draw.polygon(
        [(x, y - s), (x + s * 0.28, y - s * 0.28), (x + s, y), (x + s * 0.28, y + s * 0.28),
         (x, y + s), (x - s * 0.28, y + s * 0.28), (x - s, y), (x - s * 0.28, y - s * 0.28)],
        fill=color,
    )

sparkle(cx + 70, cy - 70, 26, white)
sparkle(cx + 92, cy - 40, 12, white)

sizes = [16, 24, 32, 48, 64, 128, 256]
out_path = Path(__file__).parent / "icon.ico"
img.save(out_path, sizes=[(s, s) for s in sizes])
print(f"{out_path.name} written")
