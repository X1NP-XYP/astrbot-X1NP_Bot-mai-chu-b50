"""舞萌 DX Best 50 分表（Best 35 + Best 15）。

版式参考了 Nonebot-Plugin-Rikka / maimaiDX 的 B50 分区方式（旧曲 35 + 新曲 15），
但卡片、表头、配色都是本插件自己用 PIL 画的，不依赖游戏 UI 素材包。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from ..fonts import FontSet
from ..models import MaiPlayer, MaiScore
from .common import (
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
    MAI_DIFF_COLORS,
    TEXT_DIM,
    TEXT_MUTED,
    mai_diff_color,
    mai_rank_color,
    mai_rating_color,
)

W = 1600
M = 28
GAP = 12
COLS = 5
CARD_H = 118
CARD_W = (W - 2 * M - (COLS - 1) * GAP) // COLS
HEADER_H = 208
SECTION_H = 42
FOOTER_H = 52
ACCENT = (124, 129, 255)
WHITE = (255, 255, 255, 255)


def _canvas_height() -> int:
    b35 = 7 * CARD_H + 6 * GAP
    b15 = 3 * CARD_H + 2 * GAP
    return HEADER_H + 6 + (SECTION_H + 10) + b35 + 26 + (SECTION_H + 10) + b15 + 30 + FOOTER_H


def _avatar(player: MaiPlayer, fonts: FontSet, size: int = 132) -> Image.Image:
    """水鱼接口不返回游戏头像，这里用名字首字做一个渐变头像。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    top = (86, 92, 190)
    bottom = (150, 86, 190)
    for y in range(size):
        t = y / max(1, size - 1)
        color = (int(top[0] + (bottom[0] - top[0]) * t), int(top[1] + (bottom[1] - top[1]) * t), int(top[2] + (bottom[2] - top[2]) * t), 255)
        draw.line([(0, y), (size, y)], fill=color)
    for x in range(-size, size, 22):
        draw.line([(x, 0), (x + size, size)], fill=(255, 255, 255, 12), width=1)
    initial = (player.name or "?").strip()[:1].upper() or "?"
    font = fonts.main(int(size * 0.46))
    draw.text((size / 2, size / 2 + 2), initial, font=font, fill=(255, 255, 255, 235), anchor="mm")
    return img


def _draw_header(img: Image.Image, draw: ImageDraw.ImageDraw, player: MaiPlayer, fonts: FontSet) -> None:
    draw_text(draw, (M, 12), "舞萌 DX · BEST 50", fonts.main(15), (150, 156, 190, 255))

    avatar = _avatar(player, fonts)
    paste_rounded(img, avatar, (M, 40), 24)
    draw.rounded_rectangle((M, 40, M + 131, 40 + 131), radius=24, outline=(124, 129, 255, 110), width=2)

    x = M + 156
    name_fonts = fonts.mixed(42)
    name = fit_text_mixed(draw, player.name, name_fonts, W - x - 500)
    draw_mixed(draw, (x, 44), name, name_fonts, WHITE)

    # 牌子 / 段位 / 数据源
    cy = 112
    cx = x
    chips: list[tuple[str, tuple[int, int, int, int], tuple[int, int, int, int]]] = []
    if player.plate:
        chips.append((f"牌子 · {player.plate}", (226, 232, 240, 255), (255, 255, 255, 24)))
    if player.additional_rating:
        chips.append((f"段位 {player.additional_rating}", (255, 214, 102, 255), (255, 214, 102, 26)))
    chips.append(("水鱼查分器", (150, 210, 255, 255), (86, 170, 255, 26)))
    for text, fg, bg in chips:
        width = pill(draw, (cx, cy), text, fonts.main(15), fg=fg, bg=bg, pad_x=10, pad_y=4)
        cx += width + 8

    # 中间：平均 Rating 小统计，填补表头空白
    if player.b35 or player.b15:
        divider_x = 700
        draw.line([(divider_x, 58), (divider_x, 178)], fill=(255, 255, 255, 30), width=1)
        stats = [
            ("旧曲平均", player.b35_sum / max(1, len(player.b35))),
            ("新曲平均", player.b15_sum / max(1, len(player.b15))),
            ("最高单谱", max((score.rating for score in player.b35 + player.b15), default=0)),
        ]
        sy = 62
        for label, value in stats:
            draw_text(draw, (divider_x + 26, sy + 8), label, fonts.main(13), (150, 156, 190, 255))
            draw_text(draw, (divider_x + 150, sy), f"+{value:.0f}", fonts.num(24), (232, 236, 255, 255), anchor="ra")
            sy += 40

    # 右侧 Rating
    label_font = fonts.main(13)
    draw_text(draw, (W - M, 40), "D X   R A T I N G", label_font, (150, 156, 190, 255), anchor="ra")
    rating_font = fonts.num(84)
    color = mai_rating_color(player.rating)
    draw_text(draw, (W - M + 4, 52), f"{player.rating}", rating_font, (*color, 255), anchor="ra")
    draw_text(
        draw,
        (W - M, 154),
        f"B35 {player.b35_sum}  +  B15 {player.b15_sum}",
        fonts.num(19),
        (196, 202, 230, 255),
        anchor="ra",
    )
    draw.line([(M, HEADER_H - 8), (W - M, HEADER_H - 8)], fill=(255, 255, 255, 26), width=1)


def _draw_section(draw: ImageDraw.ImageDraw, y: int, title: str, subtitle: str, fonts: FontSet, accent: tuple[int, int, int]) -> None:
    draw.rounded_rectangle((M, y, W - M, y + SECTION_H), radius=10, fill=(*accent, 30), outline=(*accent, 70), width=1)
    draw.rounded_rectangle((M, y, M + 5, y + SECTION_H), radius=2, fill=(*accent, 255))
    draw_text(draw, (M + 18, y + SECTION_H / 2), title, fonts.main(21), WHITE, anchor="lm")
    draw_text(draw, (W - M - 16, y + SECTION_H / 2), subtitle, fonts.num(16), (176, 182, 214, 255), anchor="rm")


def _draw_card(canvas: Image.Image, x: int, y: int, score: MaiScore, jacket: Image.Image, fonts: FontSet, show_song_id: bool) -> None:
    accent = mai_diff_color(score.level_index)
    tile = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)

    d.rounded_rectangle((0, 0, CARD_W - 1, CARD_H - 1), radius=12, fill=CARD_BG, outline=(*accent, 80), width=1)
    d.rounded_rectangle((0, 11, 3, CARD_H - 12), radius=2, fill=(*accent, 255))

    jacket_img = jacket.resize((94, 94), Image.Resampling.LANCZOS)
    paste_rounded(tile, jacket_img, (12, 12), 8)
    d.rounded_rectangle((12, 12, 12 + 93, 12 + 93), radius=8, outline=(*accent, 140), width=1)

    tx = 118
    right = CARD_W - 12

    title_fonts = fonts.mixed(14)
    title = fit_text_mixed(d, score.title, title_fonts, right - tx)
    draw_mixed(d, (tx, 9), title, title_fonts, (238, 241, 255, 255))

    # 达成率：按评级上色
    ach_font = fonts.num(25)
    draw_text(d, (tx, 30), f"{score.achievements:.4f}%", ach_font, (*mai_rank_color(score.rate), 255))

    # 难度 + 定数
    diff_font = fonts.main(10)
    diff_text = score.diff_name
    diff_w, diff_h = pill_size(d, diff_text, diff_font, pad_x=7, pad_y=2)
    pill(d, (tx, 66), diff_text, diff_font, fg=(12, 14, 22, 255), bg=(*accent, 235), pad_x=7, pad_y=2, radius=5)
    level_font = fonts.num(13)
    level_text = f"{score.ds:.1f}" if score.ds else score.level
    draw_text(d, (tx + diff_w + 6, 64), level_text, level_font, (226, 232, 240, 255))
    chart_font = fonts.main(9)
    draw_text(d, (tx + diff_w + 6 + 34, 67), "DX" if score.is_dx else "STD", chart_font, (150, 156, 190, 255))

    # 单谱 Rating
    rating_font = fonts.num(17)
    draw_text(d, (right, 62), f"+{score.rating}", rating_font, (255, 226, 150, 255), anchor="ra")

    # 底行：DX 分数 + FC / FS 徽章
    bottom_y = 90
    meta_font = fonts.num(11)
    meta = []
    if score.dx_score:
        meta.append(f"DX {score.dx_score}")
    if show_song_id:
        meta.append(f"#{score.song_id}")
    if meta:
        draw_text(d, (tx, bottom_y), "  ".join(meta), meta_font, (140, 146, 178, 255))

    badge_font = fonts.main(9)
    bx = right
    for text, color in ((score.fs_name, (120, 210, 255, 255)), (score.fc_name, (255, 150, 200, 255))):
        if not text:
            continue
        bw, _ = pill_size(d, text, badge_font, pad_x=6, pad_y=2)
        bx -= bw
        pill(d, (bx, bottom_y - 2), text, badge_font, fg=color, bg=(*color[:3], 28), pad_x=6, pad_y=2, radius=5)
        bx -= 5

    canvas.alpha_composite(tile, (x, y))


def render_maimai_b50(
    player: MaiPlayer,
    jackets: dict[int, Image.Image],
    fonts: FontSet,
    out_path: Path,
    *,
    show_song_id: bool = False,
    background: str | Path | None = None,
    updated_at: str | None = None,
) -> Path:
    height = _canvas_height()
    bg = load_background_override(background, (W, height)) or make_background(W, height, ACCENT)
    img = bg.copy()
    # 所有半透明元素都画在独立图层上再合成；直接画在 img 上会丢失 alpha 混合，
    # 半透明色块会变成实心色。
    layer = Image.new("RGBA", (W, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    _draw_header(layer, draw, player, fonts)

    y = HEADER_H + 6
    _draw_section(draw, y, "旧版本 Best 35", f"Σ {player.b35_sum}", fonts, (124, 129, 255))
    grid_y = y + SECTION_H + 10
    for index, score in enumerate(player.b35[:35]):
        col = index % COLS
        row = index // COLS
        x = M + col * (CARD_W + GAP)
        cy = grid_y + row * (CARD_H + GAP)
        _draw_card(layer, x, cy, score, jackets.get(score.song_id) or jackets.get(score.base_id) or Image.new("RGBA", (94, 94), (40, 42, 60, 255)), fonts, show_song_id)
    grid_y += 7 * CARD_H + 6 * GAP

    y = grid_y + 26
    _draw_section(draw, y, "现版本 Best 15", f"Σ {player.b15_sum}", fonts, (255, 138, 180))
    grid_y = y + SECTION_H + 10
    for index, score in enumerate(player.b15[:15]):
        col = index % COLS
        row = index // COLS
        x = M + col * (CARD_W + GAP)
        cy = grid_y + row * (CARD_H + GAP)
        _draw_card(layer, x, cy, score, jackets.get(score.song_id) or jackets.get(score.base_id) or Image.new("RGBA", (94, 94), (40, 42, 60, 255)), fonts, show_song_id)

    _draw_footer(draw, player, fonts, updated_at)
    img.alpha_composite(layer)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "PNG", optimize=True)
    return out_path


def _draw_footer(draw: ImageDraw.ImageDraw, player: MaiPlayer, fonts: FontSet, updated_at: str | None = None) -> None:
    from datetime import datetime

    y = _canvas_height() - FOOTER_H + 18
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    left = f"数据来源：{player.source}"
    if updated_at:
        left += f" · 成绩更新于 {updated_at}"
    left += f" · 生成于 {stamp}"
    draw_text(draw, (M, y), left, fonts.main(13), TEXT_MUTED)
    draw_text(
        draw,
        (W - M, y),
        "astrbot_plugin_maimai_b50 · 版式参考 Nonebot-Plugin-Rikka / maimaiDX",
        fonts.main(12),
        TEXT_DIM,
        anchor="ra",
    )


__all__ = ["render_maimai_b50", "CARD_W", "CARD_H"]
