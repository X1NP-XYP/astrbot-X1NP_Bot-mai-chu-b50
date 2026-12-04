"""字体加载。

默认优先用系统里的中文字体（微软雅黑粗体 / 黑体），数字优先用 Bahnschrift
（较窄、像街机分数），任何一项找不到都会一路回退，最后用 Pillow 自带字体，
保证渲染不会因为缺字体而崩掉。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

LOGGER = logging.getLogger("astrbot_plugin_maimai_b50")

WINDOWS_FONTS = Path(r"C:\Windows\Fonts")

MAIN_CANDIDATES = [
    "msyhbd.ttc",  # 微软雅黑 Bold
    "msyh.ttc",
    "Dengb.ttf",  # 等线 Bold
    "simhei.ttf",
    "simsun.ttc",
    "arialbd.ttf",
]

NUM_CANDIDATES = [
    "bahnschrift.ttf",
    "seguisb.ttf",
    "arialbd.ttf",
    "consolab.ttf",
]

# 主字体缺字（♪ ♡ Ø ℝ ∈ 之类）时用来补位的字体
SYMBOL_CANDIDATES = [
    "seguisym.ttf",
    "YuGothB.ttc",
    "arialbd.ttf",
]


class FontSet:
    def __init__(self, main_path: Path | None, num_path: Path | None, symbol_path: Path | None = None) -> None:
        self.main_path = main_path
        self.num_path = num_path or main_path
        self.symbol_path = symbol_path
        if main_path is None:
            LOGGER.warning("没有找到可用的中文字体，分表里的中文可能显示为方块。")
        else:
            LOGGER.info(
                "分表字体：正文 %s，数字 %s，补充符号 %s",
                main_path.name,
                getattr(self.num_path, "name", "?"),
                symbol_path.name if symbol_path else "无",
            )

    @classmethod
    def resolve(cls, main: str = "", num: str = "") -> "FontSet":
        main_path = _first_existing(main) or _system_font(MAIN_CANDIDATES)
        num_path = _first_existing(num) or _system_font(NUM_CANDIDATES)
        symbol_path = _system_font(SYMBOL_CANDIDATES)
        return cls(main_path, num_path, symbol_path)

    @lru_cache(maxsize=128)
    def main(self, size: int) -> ImageFont.FreeTypeFont:
        return _load(self.main_path, size)

    @lru_cache(maxsize=128)
    def num(self, size: int) -> ImageFont.FreeTypeFont:
        return _load(self.num_path, size)

    @lru_cache(maxsize=128)
    def symbol(self, size: int) -> ImageFont.FreeTypeFont | None:
        if self.symbol_path is None:
            return None
        return _load(self.symbol_path, size)

    def mixed(self, size: int, *, numeric: bool = False) -> list[tuple[str, ImageFont.FreeTypeFont]]:
        """主字体 + 符号补位字体，按优先级排列。

        返回 ``(字体路径, 字体对象)``，因为判断缺字需要路径来查缓存。
        """
        if numeric:
            return [(str(self.num_path or ""), self.num(size))]
        fonts: list[tuple[str, ImageFont.FreeTypeFont]] = [(str(self.main_path or ""), self.main(size))]
        symbol = self.symbol(size)
        if symbol is not None and self.symbol_path is not None:
            fonts.append((str(self.symbol_path), symbol))
        return fonts


def _first_existing(path_text: str) -> Path | None:
    if not path_text:
        return None
    path = Path(path_text).expanduser()
    if path.is_file():
        return path
    LOGGER.warning("配置里的字体文件不存在：%s", path)
    return None


def _system_font(names: list[str]) -> Path | None:
    for name in names:
        path = WINDOWS_FONTS / name
        if path.is_file():
            return path
    return None


def _load(path: Path | None, size: int) -> ImageFont.FreeTypeFont:
    size = max(8, int(size))
    if path is not None:
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            LOGGER.warning("字体加载失败：%s", path)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # 很老的 Pillow
        return ImageFont.load_default()


__all__ = ["FontSet"]
