"""数据模型：把水鱼 / 落雪两个数据源的结果统一成渲染器好用的结构。"""

from __future__ import annotations

from dataclasses import dataclass, field

MAI_DIFF_NAMES = ("BASIC", "ADVANCED", "EXPERT", "MASTER", "Re:MASTER")
CHU_DIFF_NAMES = ("BASIC", "ADVANCED", "EXPERT", "MASTER", "ULTIMA", "WORLD'S END")

# 水鱼/落雪都用小写字母表示评级
MAI_RATE_NAMES = {
    "d": "D",
    "c": "C",
    "b": "B",
    "bb": "BB",
    "bbb": "BBB",
    "a": "A",
    "aa": "AA",
    "aaa": "AAA",
    "s": "S",
    "sp": "S+",
    "ss": "SS",
    "ssp": "SS+",
    "sss": "SSS",
    "sssp": "SSS+",
}
CHU_RATE_NAMES = {
    "d": "D",
    "c": "C",
    "b": "B",
    "bb": "BB",
    "bbb": "BBB",
    "a": "A",
    "aa": "AA",
    "aaa": "AAA",
    "s": "S",
    "sp": "S+",
    "ss": "SS",
    "ssp": "SS+",
    "sss": "SSS",
    "sssp": "SSS+",
}
FC_NAMES = {"fc": "FC", "fcp": "FC+", "ap": "AP", "app": "AP+"}
FS_NAMES = {"fs": "FS", "fsp": "FS+", "fsd": "FDX", "fsdp": "FDX+", "sync": "SYNC"}
CHU_FC_NAMES = {
    "fullcombo": "FC",
    "alljustice": "AJ",
    "alljusticecritical": "AJC",
}
CHU_CHAIN_NAMES = {"fullchain": "FC", "fullchain2": "FC"}


def _as_int(value, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_float(value, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class MaiScore:
    """舞萌 DX 单条成绩。

    水鱼 b50 接口里每条成绩自带曲名、标级与定数（``ds``），所以舞萌侧不需要
    再单独下载曲库；``song_id >= 10000`` 表示 DX 谱面。
    """

    song_id: int
    title: str
    level_index: int
    level: str
    achievements: float
    dx_score: int
    rating: int
    rate: str = ""
    fc: str | None = None
    fs: str | None = None
    ds: float | None = None
    chart_type: str = "SD"

    @property
    def is_dx(self) -> bool:
        return self.chart_type.upper() == "DX" or self.song_id >= 10000

    @property
    def base_id(self) -> int:
        """去掉 DX 前缀后的曲目 id，用于取曲绘。"""
        return self.song_id - 10000 if 10000 <= self.song_id < 100000 else self.song_id

    @property
    def diff_name(self) -> str:
        idx = self.level_index if 0 <= self.level_index < len(MAI_DIFF_NAMES) else 3
        return MAI_DIFF_NAMES[idx]

    @property
    def rate_name(self) -> str:
        return MAI_RATE_NAMES.get((self.rate or "").lower(), "")

    @property
    def fc_name(self) -> str:
        return FC_NAMES.get((self.fc or "").lower(), "")

    @property
    def fs_name(self) -> str:
        return FS_NAMES.get((self.fs or "").lower(), "")

    @property
    def level_value(self) -> float | None:
        return self.ds


@dataclass
class MaiPlayer:
    name: str
    rating: int
    plate: str = ""
    additional_rating: int = 0
    b35: list[MaiScore] = field(default_factory=list)
    b15: list[MaiScore] = field(default_factory=list)
    username: str = ""
    source: str = "水鱼查分器"

    @property
    def b35_sum(self) -> int:
        return sum(score.rating for score in self.b35)

    @property
    def b15_sum(self) -> int:
        return sum(score.rating for score in self.b15)


@dataclass
class ChuScore:
    """中二节奏单条成绩。"""

    song_id: int
    title: str
    level_index: int
    level: str
    score: int
    rating: float
    ds: float | None = None
    clear: str | None = None
    full_combo: str | None = None
    full_chain: str | None = None
    rank: str | None = None

    @property
    def diff_name(self) -> str:
        idx = self.level_index if 0 <= self.level_index < len(CHU_DIFF_NAMES) else 3
        return CHU_DIFF_NAMES[idx]

    @property
    def rank_name(self) -> str:
        if self.rank:
            return CHU_RATE_NAMES.get(self.rank.lower(), self.rank.upper())
        from .rating import chunithm_rank

        return chunithm_rank(self.score)

    @property
    def fc_name(self) -> str:
        if self.full_combo:
            return CHU_FC_NAMES.get(self.full_combo.lower(), self.full_combo.upper())
        if self.full_chain:
            return CHU_CHAIN_NAMES.get(self.full_chain.lower(), "FC")
        return ""

    @property
    def level_value(self) -> float | None:
        return self.ds


@dataclass
class ChuPlayer:
    name: str
    rating: float
    friend_code: int | None = None
    level: int = 0
    over_power: float = 0.0
    trophy: str = ""
    trophy_color: str = "normal"
    character_id: int | None = None
    name_plate_id: int | None = None
    b30: list[ChuScore] = field(default_factory=list)
    s10: list[ChuScore] = field(default_factory=list)
    n20: list[ChuScore] = field(default_factory=list)
    source: str = "落雪查分器"

    @property
    def total_rating(self) -> float:
        """Best50 的 Rating。

        中二节奏的 Rating 由「Best 30 + New 20」共 50 首取平均，Selection 10
        只是候补、不参与计算；查分器给了官方 Rating 时以官方值为准。
        """
        if self.rating > 0:
            return round(self.rating, 2)
        rated = self.b30 + self.n20
        if not rated:
            return 0.0
        return round(sum(score.rating for score in rated) / len(rated), 2)

    def avg(self, scores: list[ChuScore]) -> float:
        if not scores:
            return 0.0
        return sum(score.rating for score in scores) / len(scores)
