"""画图用的公共工具：背景、圆角裁切、文本截断、色块标签。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFilter, ImageFont

Color = tuple[int, int, int]
ColorA = tuple[int, int, int, int]


@lru_cache(maxsize=128)
def _probe_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=50000)
def _glyph_ok(path: str, size: int, char: str) -> bool:
    """字体里有没有这个字（用 .notdef 的位图做对比，免费字体也适用）。"""
    if not path:
        return False
    try:
        font = _probe_font(path, size)
        notdef = bytes(font.getmask("\ue000"))
        return bytes(font.getmask(char)) != notdef
    except (OSError, ValueError):
        return False


def split_runs(text: str, fonts: list[tuple[str, ImageFont.FreeTypeFont]]) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """把文本按“哪个字体有这个字”切成若干段。

    主字体缺 ♪ ♡ ℝ ∈ 这类符号时自动换到补位字体，避免画出方块。
    """
    runs: list[list] = []
    for char in str(text):
        font = fonts[0][1]
        if not char.isspace():
            for path, candidate in fonts:
                if _glyph_ok(path, candidate.size, char):
                    font = candidate
                    break
        if runs and runs[-1][1] is font:
            runs[-1][0] += char
        else:
            runs.append([char, font])
    return [(text, font) for text, font in runs]


def measure_mixed(draw: ImageDraw.ImageDraw, text: str, fonts: list[tuple[str, ImageFont.FreeTypeFont]]) -> float:
    return sum(draw.textlength(run, font=font) for run, font in split_runs(text, fonts))


def fit_text_mixed(
    draw: ImageDraw.ImageDraw,
    text: str,
    fonts: list[tuple[str, ImageFont.FreeTypeFont]],
    max_width: int,
    suffix: str = "…",
) -> str:
    text = str(text)
    if max_width <= 0:
        return ""
    if measure_mixed(draw, text, fonts) <= max_width:
        return text

    def fits(candidate: str) -> bool:
        return measure_mixed(draw, candidate + suffix, fonts) <= max_width

    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if fits(text[:mid]):
            low = mid
        else:
            high = mid - 1
    return text[:low] + suffix if low > 0 else suffix


def draw_mixed(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    fonts: list[tuple[str, ImageFont.FreeTypeFont]],
    fill: ColorA = (255, 255, 255, 255),
    anchor: str = "la",
    stroke_width: int = 0,
    stroke_fill: ColorA | None = None,
) -> float:
    """混合字体绘制，返回文本总宽度。"""
    runs = split_runs(text, fonts)
    widths = [draw.textlength(run, font=font) for run, font in runs]
    total = sum(widths)

    x, y = float(xy[0]), float(xy[1])
    horizontal = anchor[0] if anchor else "l"
    vertical = anchor[1] if len(anchor) > 1 else "a"
    if horizontal == "m":
        x -= total / 2
    elif horizontal == "r":
        x -= total

    ascent, descent = fonts[0][1].getmetrics()
    if vertical == "a":
        baseline = y + ascent
    elif vertical == "m":
        baseline = y + (ascent - descent) / 2
    elif vertical in {"b", "d"}:
        baseline = y - descent
    elif vertical == "t":
        baseline = y + ascent
    else:  # "s"
        baseline = y

    for (run, font), width in zip(runs, widths):
        draw.text((x, baseline), run, font=font, fill=fill, anchor="ls", stroke_width=stroke_width, stroke_fill=stroke_fill)
        x += width
    return total


def lerp(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def blend(top: Color, bottom: Color, t: float) -> Color:
    return (lerp(top[0], bottom[0], t), lerp(top[1], bottom[1], t), lerp(top[2], bottom[2], t))


def vertical_gradient(width: int, height: int, top: Color, bottom: Color) -> Image.Image:
    strip = Image.new("RGB", (1, height))
    pixels = strip.load()
    for y in range(height):
        pixels[0, y] = blend(top, bottom, y / max(1, height - 1))
    return strip.resize((width, height), Image.Resampling.BILINEAR)


def make_background(width: int, height: int, accent: Color = (124, 129, 255)) -> Image.Image:
    """深色渐变 + 两团柔光 + 细斜线，作为所有分表的底图。"""
    base = vertical_gradient(width, height, (11, 13, 24), (24, 17, 40)).convert("RGBA")

    # 柔光放在 1/4 分辨率上画，再放大，省时间也够柔和
    small = Image.new("RGBA", (max(1, width // 4), max(1, height // 4)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(small)
    sd.ellipse(
        (-small.width // 3, -small.height // 8, small.width // 2, small.height // 3),
        fill=(*accent, 46),
    )
    sd.ellipse(
        (int(small.width * 0.62), int(small.height * 0.55), int(small.width * 1.25), int(small.height * 1.05)),
        fill=(255, 61, 129, 30),
    )
    small = small.filter(ImageFilter.GaussianBlur(28))
    base.alpha_composite(small.resize((width, height), Image.Resampling.BILINEAR))

    # 斜线纹理
    texture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    td = ImageDraw.Draw(texture)
    for x in range(-height, width, 56):
        td.line([(x, 0), (x + height, height)], fill=(255, 255, 255, 7), width=1)
    base.alpha_composite(texture)
    return base


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return mask


def paste_rounded(canvas: Image.Image, image: Image.Image, xy: tuple[int, int], radius: int, size: tuple[int, int] | None = None) -> None:
    if size is not None:
        image = image.resize(size, Image.Resampling.LANCZOS)
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    mask = rounded_mask(image.size, radius)
    canvas.paste(image, xy, mask)


def cover_crop(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """按 cover 方式裁切缩放，避免把曲绘拉变形。"""
    target_w, target_h = size
    src_w, src_h = image.size
    scale = max(target_w / max(1, src_w), target_h / max(1, src_h))
    new_w, new_h = int(src_w * scale + 0.5), int(src_h * scale + 0.5)
    resized = image.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def fit_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int, suffix: str = "…") -> str:
    """按像素宽度截断文本（中英文混排都适用）。"""
    text = str(text)
    if max_width <= 0:
        return ""
    if draw.textlength(text, font=font) <= max_width:
        return text

    def fits(candidate: str) -> bool:
        return draw.textlength(candidate + suffix, font=font) <= max_width

    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if fits(text[:mid]):
            low = mid
        else:
            high = mid - 1
    return text[:low] + suffix if low > 0 else suffix


def draw_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: ColorA = (255, 255, 255, 255),
    anchor: str = "la",
    stroke_width: int = 0,
    stroke_fill: ColorA | None = None,
) -> None:
    draw.text(xy, str(text), font=font, fill=fill, anchor=anchor, stroke_width=stroke_width, stroke_fill=stroke_fill)


def pill(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    *,
    fg: ColorA = (255, 255, 255, 255),
    bg: ColorA = (255, 255, 255, 26),
    pad_x: int = 8,
    pad_y: int = 3,
    radius: int = 6,
    outline: ColorA | None = None,
) -> int:
    """画一个圆角小标签，返回宽度。"""
    text = str(text)
    text_w = int(draw.textlength(text, font=font))
    text_h = int(font.size * 1.35)
    width = text_w + pad_x * 2
    height = text_h + pad_y * 2
    x, y = xy
    draw.rounded_rectangle((x, y, x + width, y + height), radius=radius, fill=bg, outline=outline, width=1)
    draw.text((x + pad_x, y + height / 2), text, font=font, fill=fg, anchor="lm")
    return width


def pill_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, pad_x: int = 8, pad_y: int = 3) -> tuple[int, int]:
    text_w = int(draw.textlength(str(text), font=font))
    text_h = int(font.size * 1.35)
    return text_w + pad_x * 2, text_h + pad_y * 2


def load_background_override(path: str | Path | None, size: tuple[int, int]) -> Image.Image | None:
    if not path:
        return None
    candidate = Path(path)
    if not candidate.is_file():
        return None
    try:
        with Image.open(candidate) as img:
            return cover_crop(img.convert("RGBA"), size)
    except (OSError, ValueError):
        return None


def draw_watermark(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font: ImageFont.FreeTypeFont, fill: ColorA) -> None:
    draw.text(xy, text, font=font, fill=fill)


def hex_to_rgb(value: str) -> Color:
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def pick_color(colors: Iterable[Color], index: int, default: Color = (148, 163, 184)) -> Color:
    colors = list(colors)
    if 0 <= index < len(colors):
        return colors[index]
    return default
