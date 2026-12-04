"""数据模型与 maimai DX 相关计算（Rating / 评级 / DX 星数）。"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

# 难度：0 BASIC / 1 ADVANCED / 2 EXPERT / 3 MASTER / 4 Re:MASTER
DIFF_NAMES = ["BASIC", "ADVANCED", "EXPERT", "MASTER", "Re:MASTER"]
DIFF_SHORT = ["BAS", "ADV", "EXP", "MAS", "ReM"]

# 达成率 -> 评级
RATE_TABLE = [
    (100.5, "SSS+"), (100.0, "SSS"), (99.5, "SS+"), (99.0, "SS"),
    (98.0, "S+"), (97.0, "S"), (94.0, "AAA"), (90.0, "AA"), (80.0, "A"),
    (75.0, "BBB"), (70.0, "BB"), (60.0, "B"), (50.0, "C"), (0.0, "D"),
]

# 单曲 Rating 系数（maimai でらっくす 现行算法）
RA_FACTOR = [
    (100.5, 22.4), (100.4999, 22.2), (100.0, 21.6), (99.9999, 21.4),
    (99.5, 21.1), (99.0, 20.8), (98.9999, 20.6), (98.0, 20.3), (97.0, 20.0),
    (96.9999, 17.6), (94.0, 16.8), (90.0, 15.2), (80.0, 13.6), (79.9999, 12.8),
    (75.0, 12.0), (70.0, 11.2), (60.0, 9.6), (50.0, 8.0), (40.0, 6.4),
    (30.0, 4.8), (20.0, 3.2), (10.0, 1.6), (0.0, 0.0),
]

FC_LABEL = {"fc": "FC", "fcp": "FC+", "ap": "AP", "app": "AP+"}
FS_LABEL = {"sync": "SYNC", "fs": "FS", "fsp": "FS+", "fsd": "FDX", "fsdp": "FDX+"}

# 水鱼 additional_rating -> 段位
DAN_NAMES = (
    ["初心者", "初段", "二段", "三段", "四段", "五段", "六段", "七段", "八段", "九段", "十段"]
    + ["真初段", "真二段", "真三段", "真四段", "真五段", "真六段", "真七段", "真八段", "真九段", "真十段"]
    + ["真皆伝", "裏皆伝"]
)


def rate_of(achievements: float) -> str:
    for th, name in RATE_TABLE:
        if achievements >= th:
            return name
    return "D"


def compute_ra(ds: float, achievements: float) -> int:
    for th, factor in RA_FACTOR:
        if achievements >= th:
            # 加极小量避免浮点误差导致向下取整少 1
            return int(math.floor(ds * min(achievements, 100.5) * factor / 100 + 1e-9))
    return 0


def dx_stars(dx_score: int, max_dx_score: Optional[int]) -> int:
    if not max_dx_score:
        return 0
    p = dx_score / max_dx_score
    for th, star in ((0.97, 5), (0.95, 4), (0.93, 3), (0.90, 2), (0.85, 1)):
        if p >= th:
            return star
    return 0


def dan_name(additional_rating: Optional[int]) -> str:
    if additional_rating is None:
        return "-"
    if 0 <= additional_rating < len(DAN_NAMES):
        return DAN_NAMES[additional_rating]
    return str(additional_rating)


@dataclass
class Score:
    song_id: int                 # 单曲 ID
    title: str
    type: str                    # "DX" / "SD"
    level_index: int             # 0~4
    level: str                   # "14+"
    ds: float                    # 定数
    achievements: float          # 达成率
    dx_score: int = 0
    max_dx_score: Optional[int] = None
    fc: str = ""                 # "", fc, fcp, ap, app
    fs: str = ""                 # "", sync, fs, fsp, fsd, fsdp
    ra: Optional[int] = None
    rate: Optional[str] = None
    play_count: Optional[int] = None   # 游玩 PC 数（水鱼不提供，需外部补充）
    cover_path: Optional[str] = None
    cover_image: Optional[object] = None  # 已加载的 PIL Image（插件曲绘缓存直接传入）

    def __post_init__(self):
        if self.ra is None:
            self.ra = compute_ra(self.ds, self.achievements)
        if not self.rate:
            self.rate = rate_of(self.achievements)
        self.rate = self._norm_rate(self.rate)

    @staticmethod
    def _norm_rate(r: str) -> str:
        # 水鱼 rate 字段形如 "sssp" / "ss" / "a"
        m = {"sssp": "SSS+", "sss": "SSS", "ssp": "SS+", "ss": "SS", "sp": "S+",
             "s": "S", "aaa": "AAA", "aa": "AA", "a": "A", "bbb": "BBB",
             "bb": "BB", "b": "B", "c": "C", "d": "D"}
        return m.get(r.lower(), r.upper()) if r else r

    @property
    def stars(self) -> int:
        return dx_stars(self.dx_score, self.max_dx_score)

    @property
    def fc_label(self) -> str:
        return FC_LABEL.get(self.fc or "", "")

    @property
    def fs_label(self) -> str:
        return FS_LABEL.get(self.fs or "", "")


@dataclass
class Player:
    username: str
    nickname: str
    rating: int
    additional_rating: Optional[int] = None   # 段位
    plate_name: str = ""                       # 水鱼的“牌子”（如 舞将）
    title: str = ""                            # 称号
    title_rarity: str = "normal"               # normal / bronze / silver / gold / rainbow
    icon_path: Optional[str] = None            # 头像
    plate_path: Optional[str] = None           # 姓名框（ネームプレート）图片
    frame_path: Optional[str] = None           # 背景框（フレーム）图片
    qq: Optional[str] = None


@dataclass
class B50Data:
    player: Player
    b35: List[Score] = field(default_factory=list)   # 旧版本 Best 35
    b15: List[Score] = field(default_factory=list)   # 当前版本 Best 15

    @property
    def b35_sum(self) -> int:
        return sum(s.ra for s in self.b35)

    @property
    def b15_sum(self) -> int:
        return sum(s.ra for s in self.b15)

    @property
    def all_scores(self) -> List[Score]:
        return self.b35 + self.b15
