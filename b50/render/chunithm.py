"""中二节奏 Best 50 分表（Best 30 + Selection 10 + New 20）。

中二节奏的 Rating 由 30 首旧曲最高分、10 首候补和 20 首新曲组成，合称 Best50。
版式参考 Nonebot-Plugin-Rikka 的中二分表分区，但卡片与表头均为本插件自绘。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from ..fonts import FontSet
from ..models import ChuPlayer, ChuScore
from .common import (
    cover_crop,
    draw_mixed,
    draw_text,
    fit_text,
    fit_text_mixed,
    load_background_override,
    make_background,
    paste_rounded,
    pill,
    pill_size,
)
from .palette import (
    CARD_BG,
    TEXT_DIM,
    TEXT_MUTED,
    chu_diff_color,
    chu_rank_color,
    chu_rating_color,
)

W = 1600
M = 28
GAP = 12
COLS = 5
CARD_H = 116
CARD_W = (W - 2 * M - (COLS - 1) * GAP) // COLS
HEADER_H = 240
SECTION_H = 42
FOOTER_H = 52
ACCENT = (255, 138, 180)
WHITE = (255, 255, 255, 255)


def _canvas_height() -> int:
    rows_b30 = 6 * CARD_H + 5 * GAP
    rows_s10 = 2 * CARD_H + 1 * GAP
    rows_n20 = 4 * CARD_H + 3 * GAP
    return (
        HEADER_H
        + 8
        + (SECTION_H + 10) + rows_b30
        + 26
        + (SECTION_H + 10) + rows_s10
        + 26
        + (SECTION_H + 10) + rows_n20
        + 30
        + FOOTER_H
    )


def _fallback_panel(size: tuple[int, int], accent: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        draw.line(
            [(0, y), (size[0], y)],
            fill=(int(26 + 20 * t), int(24 + 14 * t), int(48 + 24 * t), 255),
        )
    for x in range(-size[1], size[0], 26):
        draw.line([(x, 0), (x + size[1], size[1])], fill=(*accent, 18), width=1)
    draw.rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=18, outline=(*accent, 110), width=1)
    return img


def _draw_header(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    player: ChuPlayer,
    fonts: FontSet,
    character: Image.Image | None,
    plate: Image.Image | None,
) -> None:
    draw_text(draw, (M, 12), "中二节奏 · BEST 50", fonts.main(15), (150, 156, 190, 255))

    # 右上角：玩家名牌（没有就用渐变色块代替）
    panel_size = (420, 168)
    panel_x, panel_y = W - M - panel_size[0], 42
    label_x = panel_x - 40
    if plate is not None:
        panel = cover_crop(plate, panel_size).convert("RGBA")
        overlay = Image.new("RGBA", panel_size, (10, 12, 22, 92))
        panel = Image.alpha_composite(panel, overlay)
    else:
        panel = _fallback_panel(panel_size, ACCENT)
        # 个人 API 不返回名牌，这里用称号把右上角的面板填满，避免出现一个空框
        pd = ImageDraw.Draw(panel)
        pd.text((18, 16), "C H U N I T H M", font=fonts.num(12), fill=(*ACCENT, 210))
        trophy_text = player.trophy or "—"
        trophy_fonts = fonts.mixed(22)
        draw_mixed(
            pd,
            (18, 48),
            fit_text_mixed(pd, trophy_text, trophy_fonts, panel_size[0] - 36),
            trophy_fonts,
            (238, 240, 255, 255),
        )
        pd.text((18, panel_size[1] - 30), "Best 50 · maimai.lxns.net", font=fonts.main(11), fill=(178, 184, 214, 255))
    paste_rounded(img, panel, (panel_x, panel_y), 18)
    draw.rounded_rectangle((panel_x, panel_y, panel_x + panel_size[0] - 1, panel_y + panel_size[1] - 1), radius=18, outline=(*ACCENT, 120), width=2)

    # 左下角：角色头像
    icon_size = 124
    if character is not None:
        icon = cover_crop(character, (icon_size, icon_size)).convert("RGBA")
    else:
        icon = _avatar_image(player, fonts, icon_size)
    paste_rounded(img, icon, (M, 56), 20)
    draw.rounded_rectangle((M, 56, M + icon_size - 1, 56 + icon_size - 1), radius=20, outline=(*ACCENT, 120), width=2)

    x = M + icon_size + 24
    name_fonts = fonts.mixed(38)
    name = fit_text_mixed(draw, player.name, name_fonts, label_x - x - 24)
    draw_mixed(draw, (x, 56), name, name_fonts, WHITE)

    # 称号
    trophy_fonts = fonts.mixed(16)
    if player.trophy:
        trophy_color = _trophy_color(player.trophy_color)
        draw_mixed(draw, (x, 108), fit_text_mixed(draw, player.trophy, trophy_fonts, 380), trophy_fonts, (*trophy_color, 255))
    else:
        draw_text(draw, (x, 108), "—", fonts.main(16), (120, 126, 156, 255))

    # 等级 / OVER POWER / 好友码
    cy = 142
    cx = x
    chips = [f"Lv.{player.level}" if player.level else ""]
    if player.over_power:
        chips.append(f"OP {player.over_power:.2f}")
    if player.friend_code:
        chips.append(f"好友码 {player.friend_code}")
    for text in chips:
        if not text:
            continue
        width = pill(draw, (cx, cy), text, fonts.main(13), fg=(214, 220, 244, 255), bg=(255, 255, 255, 22), pad_x=9, pad_y=3)
        cx += width + 6

    # 中间：Rating
    rating = player.total_rating
    color = chu_rating_color(rating)
    label_x = panel_x - 40
    draw_text(draw, (label_x, 66), "R A T I N G", fonts.main(13), (150, 156, 190, 255), anchor="ra")
    draw_text(draw, (label_x + 4, 78), f"{rating:.2f}", fonts.num(78), (*color, 255), anchor="ra")
    draw_text(
        draw,
        (label_x, 178),
        f"B30 {player.avg(player.b30):.2f}   N20 {player.avg(player.n20):.2f}   S10 {player.avg(player.s10):.2f}",
        fonts.num(14),
        (176, 182, 214, 255),
        anchor="ra",
    )
    draw_text(draw, (label_x, 202), "Rating = (Best30 + New20) ÷ 50，Selection10 为候补", fonts.main(11), (132, 138, 170, 255), anchor="ra")

    draw.line([(M, HEADER_H - 8), (W - M, HEADER_H - 8)], fill=(255, 255, 255, 26), width=1)


def _avatar_image(player: ChuPlayer, fonts: FontSet, size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for y in range(size):
        t = y / max(1, size - 1)
        draw.line(
            [(0, y), (size, y)],
            fill=(int(52 + 40 * t), int(34 + 26 * t), int(70 + 44 * t), 255),
        )
    for x in range(-size, size, 20):
        draw.line([(x, 0), (x + size, size)], fill=(255, 255, 255, 12), width=1)
    initial = (player.name or "?").strip()[:1].upper() or "?"
    draw.text((size / 2, size / 2 + 2), initial, font=fonts.main(int(size * 0.46)), fill=(255, 255, 255, 235), anchor="mm")
    return img


def _trophy_color(name: str) -> tuple[int, int, int]:
    return {
        "bronze": (214, 170, 124),
        "silver": (205, 214, 226),
        "gold": (255, 214, 102),
        "platina": (190, 225, 255),
        "rainbow": (255, 150, 220),
        "staff": (186, 150, 255),
        "ongeki": (255, 168, 96),
        "maimai": (255, 138, 180),
    }.get((name or "").lower(), (206, 212, 232))


def _draw_section(draw: ImageDraw.ImageDraw, y: int, title: str, subtitle: str, fonts: FontSet, accent: tuple[int, int, int]) -> None:
    draw.rounded_rectangle((M, y, W - M, y + SECTION_H), radius=10, fill=(*accent, 30), outline=(*accent, 70), width=1)
    draw.rounded_rectangle((M, y, M + 5, y + SECTION_H), radius=2, fill=(*accent, 255))
    draw_text(draw, (M + 18, y + SECTION_H / 2), title, fonts.main(21), WHITE, anchor="lm")
    draw_text(draw, (W - M - 16, y + SECTION_H / 2), subtitle, fonts.num(16), (176, 182, 214, 255), anchor="rm")


def _draw_card(canvas: Image.Image, x: int, y: int, index: int, score: ChuScore, jacket: Image.Image, fonts: FontSet, show_song_id: bool) -> None:
    accent = chu_diff_color(score.level_index)
    tile = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)

    d.rounded_rectangle((0, 0, CARD_W - 1, CARD_H - 1), radius=12, fill=CARD_BG, outline=(*accent, 80), width=1)
    d.rounded_rectangle((0, 11, 3, CARD_H - 12), radius=2, fill=(*accent, 255))

    jacket_img = jacket.resize((88, 88), Image.Resampling.LANCZOS)
    paste_rounded(tile, jacket_img, (10, 14), 8)
    d.rounded_rectangle((10, 14, 10 + 87, 14 + 87), radius=8, outline=(*accent, 140), width=1)

    tx = 108
    right = CARD_W - 12

    title_fonts = fonts.mixed(14)
    title = fit_text_mixed(d, score.title, title_fonts, right - tx)
    draw_mixed(d, (tx, 8), title, title_fonts, (238, 241, 255, 255))

    # 分数
    score_font = fonts.num(26)
    draw_text(d, (tx, 28), f"{score.score:,}", score_font, (255, 255, 255, 255))

    # 评级
    rank_color = chu_rank_color(score.rank_name)
    draw_text(d, (right, 30), score.rank_name, fonts.num(16), (*rank_color, 255), anchor="ra")

    # 难度 + 定数
    diff_font = fonts.main(10)
    diff_w, _ = pill_size(d, score.diff_name, diff_font, pad_x=7, pad_y=2)
    pill(d, (tx, 64), score.diff_name, diff_font, fg=(12, 14, 22, 255), bg=(*accent, 235), pad_x=7, pad_y=2, radius=5)
    level_font = fonts.num(13)
    level_text = f"{score.ds:.1f}" if score.ds else score.level
    draw_text(d, (tx + diff_w + 6, 62), level_text, level_font, (226, 232, 240, 255))

    # 单谱 Rating
    draw_text(d, (right, 60), f"{score.rating:.2f}", fonts.num(17), (*chu_rating_color(score.rating), 255), anchor="ra")

    # 底行
    bottom_y = 90
    meta_font = fonts.num(11)
    meta = [f"#{index}"]
    if show_song_id:
        meta.append(f"ID {score.song_id}")
    draw_text(d, (tx, bottom_y), "  ".join(meta), meta_font, (140, 146, 178, 255))

    badge_font = fonts.main(9)
    bx = right
    if score.fc_name:
        color = (255, 150, 200, 255)
        bw, _ = pill_size(d, score.fc_name, badge_font, pad_x=6, pad_y=2)
        bx -= bw
        pill(d, (bx, bottom_y - 2), score.fc_name, badge_font, fg=color, bg=(*color[:3], 28), pad_x=6, pad_y=2, radius=5)

    canvas.alpha_composite(tile, (x, y))


def _draw_grid(canvas: Image.Image, scores: list[ChuScore], y: int, jackets: dict[int, Image.Image], fonts: FontSet, show_song_id: bool) -> None:
    for index, score in enumerate(scores):
        col = index % COLS
        row = index // COLS
        x = M + col * (CARD_W + GAP)
        cy = y + row * (CARD_H + GAP)
        jacket = jackets.get(score.song_id) or Image.new("RGBA", (88, 88), (40, 42, 60, 255))
        _draw_card(canvas, x, cy, index + 1, score, jacket, fonts, show_song_id)


def render_chunithm_b50(
    player: ChuPlayer,
    jackets: dict[int, Image.Image],
    fonts: FontSet,
    out_path: Path,
    *,
    show_song_id: bool = False,
    background: str | Path | None = None,
    character: Image.Image | None = None,
    plate: Image.Image | None = None,
) -> Path:
    height = _canvas_height()
    bg = load_background_override(background, (W, height)) or make_background(W, height, ACCENT)
    img = bg.copy()
    # 半透明元素画在独立图层上，最后再合成回底图
    layer = Image.new("RGBA", (W, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    _draw_header(layer, draw, player, fonts, character, plate)

    y = HEADER_H + 8
    _draw_section(draw, y, "旧版本 Best 30", f"AVG {player.avg(player.b30):.2f}", fonts, (255, 138, 180))
    _draw_grid(layer, player.b30[:30], y + SECTION_H + 10, jackets, fonts, show_song_id)
    y += (SECTION_H + 10) + 6 * CARD_H + 5 * GAP + 26

    _draw_section(draw, y, "Selection 10", f"AVG {player.avg(player.s10):.2f}", fonts, (255, 196, 120))
    _draw_grid(layer, player.s10[:10], y + SECTION_H + 10, jackets, fonts, show_song_id)
    y += (SECTION_H + 10) + 2 * CARD_H + 1 * GAP + 26

    _draw_section(draw, y, "New Best 20", f"AVG {player.avg(player.n20):.2f}", fonts, (124, 200, 255))
    _draw_grid(layer, player.n20[:20], y + SECTION_H + 10, jackets, fonts, show_song_id)

    _draw_footer(draw, player, fonts)
    img.alpha_composite(layer)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "PNG", optimize=True)
    return out_path


def _draw_footer(draw: ImageDraw.ImageDraw, player: ChuPlayer, fonts: FontSet) -> None:
    y = _canvas_height() - FOOTER_H + 18
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    draw_text(draw, (M, y), f"数据来源：{player.source} · 生成于 {stamp}", fonts.main(13), TEXT_MUTED)
    draw_text(
        draw,
        (W - M, y),
        "astrbot_plugin_maimai_b50 · 版式参考 Nonebot-Plugin-Rikka",
        fonts.main(12),
        TEXT_DIM,
        anchor="ra",
    )


__all__ = ["render_chunithm_b50"]
