"""把现有 MaiPlayer 数据适配到 maimai-b50 (MAGiCAL) 渲染器。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image

from ..fonts import FontSet
from ..models import MaiPlayer, MaiScore
from ..magical.models import B50Data, Player, Score
from ..magical.render import B50Renderer
from ..magical.sources import DivingFishSource

DEFAULT_TITLE = "でらっくす はじめました"
TITLE_MAP_PATH = Path(__file__).resolve().parent.parent / "magical" / "maimai_titles.json"


@lru_cache(maxsize=1)
def _title_map() -> dict[str, dict]:
    try:
        return json.loads(TITLE_MAP_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def resolve_title(trophy_id: Any) -> tuple[str, str]:
    if not trophy_id:
        return "", "normal"
    item = _title_map().get(str(trophy_id))
    if not item:
        return f"称号 #{trophy_id}", "normal"
    name = str(item.get("name") or "").strip()
    rarity = str(item.get("rarity") or "Normal").strip().lower()
    if rarity not in {"normal", "bronze", "silver", "gold", "rainbow"}:
        rarity = "normal"
    return name, rarity



def _chart_max_dx(music: dict[str, dict], song_id: int, level_index: int) -> int | None:
    m = music.get(str(song_id))
    if not m:
        return None
    try:
        return sum(m["charts"][level_index]["notes"]) * 3
    except (KeyError, IndexError, TypeError):
        return None


def _load_music(api_base: str, cache_dir: Path) -> dict[str, dict]:
    try:
        source = DivingFishSource(
            base_url=api_base,
            cache_dir=str(cache_dir),
            download_covers=False,
        )
        return {str(item["id"]): item for item in source.get_music_data()}
    except Exception:
        return {}


def _to_score(
    raw: MaiScore,
    music: dict[str, dict],
    jackets: dict[int, Any],
    play_counts: dict[str, Any],
) -> Score:
    base_id = raw.base_id
    pc = play_counts.get(f"{raw.song_id}-{raw.level_index}")
    if pc is None:
        pc = play_counts.get(f"{base_id}-{raw.level_index}")
    return Score(
        song_id=raw.song_id,
        title=raw.title,
        type=raw.chart_type or ("DX" if raw.is_dx else "SD"),
        level_index=raw.level_index,
        level=raw.level,
        ds=float(raw.ds or 0.0),
        achievements=float(raw.achievements or 0.0),
        dx_score=int(raw.dx_score or 0),
        max_dx_score=(
            _chart_max_dx(music, raw.song_id, raw.level_index)
            or _chart_max_dx(music, base_id, raw.level_index)
        ),
        fc=raw.fc or "",
        fs=raw.fs or "",
        ra=raw.rating,
        rate=raw.rate or raw.rate_name,
        play_count=int(pc) if pc is not None else None,
        cover_image=jackets.get(raw.song_id),
    )


def render_maimai_magical(
    player: MaiPlayer,
    jackets: dict[int, Image.Image],
    fonts: FontSet,
    out_path: Path,
    *,
    show_song_id: bool = False,
    background: str | Path | None = None,
    updated_at: str | None = None,
    api_base: str = DivingFishSource.DEFAULT_BASE,
    cache_dir: Path | None = None,
    title: str = "",
    title_rarity: str = "normal",
    version_name: str = "PRISM PLUS/2026",
    icon_path: str | Path | None = None,
    plate_path: str | Path | None = None,
    frame_path: str | Path | None = None,
    nickname: str = "",
    play_counts: dict[str, Any] | None = None,
    logo_path: str | Path | None = None,
    logo_text: str = "",
    footer_text: str | None = None,
) -> Path:
    """用 maimai-b50 的 MAGiCAL 渲染器生成舞萌 B50。"""
    music = _load_music(api_base, cache_dir or (out_path.parent / "magical-cache"))
    bg_path = None
    if background:
        try:
            bg_path = str(Path(background).expanduser().resolve())
        except Exception:
            bg_path = str(background)
    play_counts = play_counts or {}
    data = B50Data(
        player=Player(
            username=player.username or player.name,
            nickname=nickname or player.name,
            rating=int(player.rating or 0),
            additional_rating=player.additional_rating,
            plate_name=player.plate,
            title=title or DEFAULT_TITLE,
            title_rarity=title_rarity or "normal",
            icon_path=str(icon_path) if icon_path else None,
            plate_path=str(plate_path) if plate_path else None,
            frame_path=str(frame_path) if frame_path else None,
        ),
        b35=[_to_score(score, music, jackets, play_counts) for score in player.b35],
        b15=[_to_score(score, music, jackets, play_counts) for score in player.b15],
    )
    default_logo = Path(__file__).resolve().parent.parent / "magical" / "assets" / "logo.png"
    renderer_kwargs: dict[str, Any] = {
        "base_dir": str(Path(__file__).resolve().parent.parent),
        "version_name": version_name or "PRISM PLUS/2026",
        "logo_path": str(logo_path) if logo_path else str(default_logo),
        "logo_text": logo_text,
        "font_overrides": {
            "regular": str(fonts.main_path or ""),
            "bold": str(fonts.main_path or ""),
            "num": str(fonts.num_path or ""),
        },
        "background_path": bg_path,
        "show_song_id": show_song_id,
    }
    if footer_text:
        renderer_kwargs["footer_text"] = footer_text
    renderer = B50Renderer(**renderer_kwargs)
    image = renderer.render(data)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path, optimize=True)
    return out_path


__all__ = ["render_maimai_magical"]
