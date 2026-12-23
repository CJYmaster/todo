"""Supersampled artwork, rasterized at the window's current DPI."""

from functools import lru_cache
from math import cos, sin, tau

from PIL import Image, ImageDraw, ImageFilter

TRANSPARENT = "#010203"
PANEL = "#fff0f6"
INK = "#482f45"
MUTED = "#78596e"
BLUE = "#bfe3ff"


def keyed(image, width, height):
    image = image.resize((width, height), Image.Resampling.LANCZOS)
    # Tk on Windows uses a color key for top-level transparency.
    result = Image.new("RGB", image.size, TRANSPARENT)
    matte = Image.new("RGBA", image.size, "#fff8fc")
    matte.alpha_composite(image)
    result.paste(matte.convert("RGB"), mask=image.getchannel("A").point(
        lambda alpha: 255 if alpha >= 27 else 0
    ))
    return result


def shadow_layer(size, bounds, radius, blur, color, opacity):
    alpha = Image.new("L", size)
    draw = ImageDraw.Draw(alpha)
    if radius is None:
        draw.ellipse(bounds, fill=opacity)
    else:
        draw.rounded_rectangle(bounds, radius=radius, fill=opacity)
    layer = Image.new("RGBA", size, color)
    layer.putalpha(alpha.filter(ImageFilter.GaussianBlur(blur)))
    return layer


@lru_cache(maxsize=10)
def rounded(width, height, radius, fill, outline=None):
    image = Image.new("RGB", (width * 3, height * 3), PANEL)
    ImageDraw.Draw(image).rounded_rectangle(
        (0, 0, width * 3-1, height * 3-1), radius=radius * 3,
        fill=fill, outline=outline, width=3,
    )
    return image.resize((width, height), Image.Resampling.LANCZOS)


@lru_cache(maxsize=8)
def ball_image(size, hover):
    return keyed(ball_art(size, hover), size, size)


def ball_art(size, hover):
    scale = size * 3 / 70
    image = Image.new("RGBA", (size * 3, size * 3))
    radius = 27 if hover else 25
    left, right = (35 - radius) * scale, (35 + radius) * scale
    image.alpha_composite(shadow_layer(
        image.size, (left, left + 3 * scale, right, right + 3 * scale),
        None, 3 * scale, "#af809b", 111 if hover else 80,
    ))
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).ellipse((left, left, right, right), fill=255)
    gradient = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(gradient)
    for y in range(gradient.height):
        fraction = max(0, min(1, (y - left) / (right - left)))
        draw.line((0, y, gradient.width, y),
                  fill=(255, round(242 - 46 * fraction), round(249 - 27 * fraction)))
    gradient.putalpha(mask)
    image.alpha_composite(gradient)
    draw = ImageDraw.Draw(image)
    draw.ellipse((left, left, right, right), outline="#27202a", width=max(1, round(1.3 * scale)))
    inset = 1.4 * scale
    draw.ellipse((left+inset, left+inset, right-inset, right-inset),
                 outline="#fff0f7", width=max(1, round(scale)))
    draw.line(tuple(round(n * scale) for n in (24, 35, 31, 42, 45, 28)),
              fill="#725169", width=round(3.3 * scale), joint="curve")
    for x, y, r in ((24, 35, 1.6), (45, 28, 1.6), (31, 42, 1.6)):
        draw.ellipse(tuple(n * scale for n in (x-r, y-r, x+r, y+r)), fill="#725169")
    draw.ellipse(tuple(n * scale for n in (50, 16, 58, 24)), fill=BLUE, outline="#f7fcff",
                 width=max(1, round(scale)))
    return image


def control_icon(size, kind):
    scale = size * 4 / 20
    image = Image.new("RGBA", (size * 4, size * 4))
    draw = ImageDraw.Draw(image)

    def coordinates(points):
        return tuple(round(value * scale) for value in points)

    if kind == "gear":
        points = []
        for tooth in range(8):
            for angle, radius in ((-.5, 6.8), (-.27, 6.8), (-.22, 9),
                                  (.22, 9), (.27, 6.8)):
                direction = (tooth+angle) * tau / 8
                points.append(coordinates((10+cos(direction)*radius, 10+sin(direction)*radius)))
        draw.polygon(points, fill=INK)
        draw.ellipse(coordinates((7, 7, 13, 13)), fill=(0, 0, 0, 0))
    elif kind in ("checked", "unchecked"):
        draw.rounded_rectangle(coordinates((1, 1, 19, 19)), radius=round(3*scale),
                               fill=BLUE if kind == "checked" else "#fffbfd",
                               outline="#78596e", width=max(1, round(scale)))
        if kind == "checked":
            draw.line(coordinates((5, 10, 8.5, 13.5, 15.5, 6.5)),
                      fill=INK, width=round(2.1*scale), joint="curve")
    else:
        segments = ((12.5, 4.5, 7, 10, 12.5, 15.5),) if kind == "back" else (
            (5, 5, 15, 15), (15, 5, 5, 15),
        )
        for line in segments:
            draw.line(coordinates(line), fill=INK, width=round(1.8*scale), joint="curve")
    return image.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=12)
def panel_image(width, height, dpi):
    pad, radius = round(10 * dpi / 96 * 3), round(22 * dpi / 96 * 3)
    w, h = width * 3, height * 3
    offset = max(1, pad // 4)
    image = shadow_layer(
        (w, h),
        (pad, pad + offset, w - pad, h - pad + offset), radius=radius,
        blur=pad / 3, color="#a36f8c", opacity=95,
    )
    ImageDraw.Draw(image).rounded_rectangle(
        (pad, pad, w - pad, h - pad), radius=radius, fill=PANEL,
        outline="#f6d4e5", width=max(1, pad // 12),
    )
    return keyed(image, width, height)
