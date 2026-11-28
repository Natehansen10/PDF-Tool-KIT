"""
generate_icon.py

One-off generator for app_icon.ico - a flat, modern document glyph on the
app's accent-blue background. Not imported by the app; run manually if you
ever want to regenerate the icon:

    .venv\\Scripts\\python.exe generate_icon.py
"""

from PIL import Image, ImageDraw

ACCENT = (10, 132, 255, 255)
WHITE = (255, 255, 255, 255)
FOLD_SHADE = (214, 234, 255, 255)

SIZES = [16, 24, 32, 48, 64, 128, 256]


def draw_icon(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    corner_radius = round(size * 0.22)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=corner_radius, fill=ACCENT)

    # Document card, centered, with a folded top-right corner.
    margin_x = size * 0.28
    margin_top = size * 0.16
    margin_bottom = size * 0.16
    fold = size * 0.16

    x0, y0 = margin_x, margin_top
    x1, y1 = size - margin_x, size - margin_bottom

    page_radius = max(2, round(size * 0.05))
    draw.rounded_rectangle([x0, y0, x1, y1], radius=page_radius, fill=WHITE)
    # Square off the corner that will get the fold, so the fold looks cut.
    draw.rectangle([x1 - fold, y0, x1, y0 + fold], fill=WHITE)

    # Folded triangle.
    draw.polygon(
        [(x1 - fold, y0), (x1, y0 + fold), (x1 - fold, y0 + fold)],
        fill=FOLD_SHADE,
    )

    if size >= 32:
        # A couple of text bars for readability at larger sizes only.
        bar_color = (200, 220, 245, 255)
        bar_x0 = x0 + (x1 - x0) * 0.16
        bar_x1 = x1 - (x1 - x0) * 0.16
        bar_h = max(2, round(size * 0.035))
        for i, frac in enumerate((0.58, 0.70, 0.82)):
            by = y0 + (y1 - y0) * frac
            bx1 = bar_x1 if i != 2 else bar_x0 + (bar_x1 - bar_x0) * 0.6
            draw.rounded_rectangle(
                [bar_x0, by, bx1, by + bar_h], radius=bar_h / 2, fill=bar_color
            )

    return img


images = [draw_icon(s) for s in SIZES]
images[-1].save(
    "app_icon.ico",
    format="ICO",
    sizes=[(s, s) for s in SIZES],
)
print("Wrote app_icon.ico")
