"""配色：难度、评级、Rating 段位。"""

from __future__ import annotations

Color = tuple[int, int, int]

# 舞萌难度色（BASIC / ADVANCED / EXPERT / MASTER / Re:MASTER）
MAI_DIFF_COLORS: list[Color] = [
    (34, 197, 94),
    (245, 158, 11),
    (239, 68, 68),
    (168, 85, 247),
    (226, 232, 240),
]

# 中二难度色（BASIC / ADVANCED / EXPERT / MASTER / ULTIMA / WORLD'S END）
CHU_DIFF_COLORS: list[Color] = [
    (34, 197, 94),
    (245, 158, 11),
    (239, 68, 68),
    (168, 85, 247),
    (148, 163, 184),
    (100, 116, 139),
]

MAI_RANK_COLORS: dict[str, Color] = {
    "sssp": (255, 214, 102),
    "sss": (255, 214, 102),
    "ssp": (255, 236, 170),
    "ss": (255, 236, 170),
    "sp": (255, 176, 102),
    "s": (255, 176, 102),
    "aaa": (255, 138, 138),
    "aa": (255, 184, 138),
    "a": (176, 216, 255),
    "bbb": (198, 203, 220),
    "bb": (198, 203, 220),
    "b": (198, 203, 220),
    "c": (198, 203, 220),
    "d": (198, 203, 220),
}

CHU_RANK_COLORS: dict[str, Color] = {
    "sssp": (255, 214, 102),
    "sss": (255, 214, 102),
    "ssp": (255, 236, 170),
    "ss": (255, 236, 170),
    "sp": (196, 236, 255),
    "s": (196, 236, 255),
    "aaa": (255, 158, 158),
    "aa": (255, 198, 148),
    "a": (186, 214, 255),
    "bbb": (198, 203, 220),
    "bb": (198, 203, 220),
    "b": (198, 203, 220),
    "c": (198, 203, 220),
    "d": (198, 203, 220),
}

# 舞萌 DX Rating 段位色（从高到低匹配）
MAI_RATING_TIERS: list[tuple[int, Color]] = [
    (15000, (250, 214, 132)),
    (14500, (255, 158, 92)),
    (14000, (86, 190, 255)),
    (13000, (140, 150, 255)),
    (12000, (200, 140, 255)),
    (10000, (255, 132, 196)),
    (7000, (255, 196, 100)),
    (4000, (255, 120, 120)),
    (2000, (110, 170, 255)),
    (0, (110, 220, 150)),
]

# 中二 Rating 段位色
CHU_RATING_TIERS: list[tuple[float, Color]] = [
    (17.0, (255, 214, 102)),
    (16.0, (232, 240, 255)),
    (15.25, (255, 214, 102)),
    (14.5, (214, 228, 240)),
    (13.25, (214, 170, 124)),
    (12.0, (186, 140, 232)),
    (10.0, (255, 120, 120)),
    (7.0, (255, 168, 100)),
    (0.0, (120, 220, 150)),
]

TEXT_MUTED: Color = (166, 173, 200)
TEXT_DIM: Color = (124, 132, 160)
ACCENT_MAI: Color = (124, 129, 255)
ACCENT_CHU: Color = (255, 138, 180)
CARD_BG: tuple[int, int, int, int] = (22, 24, 38, 242)
CARD_BORDER: tuple[int, int, int, int] = (255, 255, 255, 22)


def mai_rating_color(rating: int) -> Color:
    for threshold, color in MAI_RATING_TIERS:
        if rating >= threshold:
            return color
    return MAI_RATING_TIERS[-1][1]


def chu_rating_color(rating: float) -> Color:
    for threshold, color in CHU_RATING_TIERS:
        if rating >= threshold:
            return color
    return CHU_RATING_TIERS[-1][1]


def mai_rank_color(rate: str) -> Color:
    return MAI_RANK_COLORS.get((rate or "").lower(), (198, 203, 220))


def chu_rank_color(rank: str) -> Color:
    return CHU_RANK_COLORS.get((rank or "").lower(), (198, 203, 220))


def mai_diff_color(level_index: int) -> Color:
    return MAI_DIFF_COLORS[level_index] if 0 <= level_index < len(MAI_DIFF_COLORS) else MAI_DIFF_COLORS[3]


def chu_diff_color(level_index: int) -> Color:
    return CHU_DIFF_COLORS[level_index] if 0 <= level_index < len(CHU_DIFF_COLORS) else CHU_DIFF_COLORS[3]
