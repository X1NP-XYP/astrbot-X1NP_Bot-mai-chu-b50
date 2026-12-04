"""落雪查分器（LXNS）中二节奏数据源。

接口文档：https://maimai.lxns.net/docs/api/chunithm

    GET /api/v0/chunithm/player/qq/{qq}                 # 通过绑定的 QQ 找玩家
    GET /api/v0/chunithm/player/{friend_code}           # 通过好友码找玩家
    GET /api/v0/chunithm/player/{friend_code}/bests     # Best 30 + Selection 10 + New 20

前三个接口都需要开发者密钥（请求头 ``Authorization``），玩家还要在查分器里
打开「允许第三方读取成绩」。曲目列表是公共接口，不需要密钥。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx

from .errors import B50Error, NotConfigured, PlayerNotFound, PrivacyBlocked, RateLimited, UpstreamError
from .models import ChuPlayer, ChuScore
from .rating import chunithm_rating

LOGGER = logging.getLogger("astrbot_plugin_maimai_b50")

CATALOG_TTL = 24 * 3600


def _int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


class ChuCatalog:
    """曲目索引：id -> 曲名 / 各难度标级与定数。

    ``/bests`` 返回的成绩只有 id、难度和分数，曲名与定数要自己补，不然图里
    只能显示 ``ID 1234``。
    """

    def __init__(self, songs: dict[int, dict]) -> None:
        self.songs = songs

    @classmethod
    def from_payload(cls, payload: dict) -> "ChuCatalog":
        index: dict[int, dict] = {}
        for song in payload.get("songs") or []:
            try:
                song_id = int(song["id"])
            except (KeyError, TypeError, ValueError):
                continue
            diffs: dict[int, dict] = {}
            for diff in song.get("difficulties") or []:
                idx = _int(diff.get("difficulty"), -1)
                if idx < 0:
                    continue
                diffs[idx] = {
                    "level": str(diff.get("level") or ""),
                    "level_value": _float(diff.get("level_value"), 0.0),
                }
            index[song_id] = {"title": str(song.get("title") or ""), "diffs": diffs}
        return cls(index)

    def title(self, song_id: int) -> str:
        return self.songs.get(song_id, {}).get("title", "")

    def difficulty(self, song_id: int, level_index: int) -> dict:
        return self.songs.get(song_id, {}).get("diffs", {}).get(level_index, {})

    def __len__(self) -> int:
        return len(self.songs)


class LxnsClient:
    def __init__(
        self,
        base_url: str = "https://maimai.lxns.net/api/v0",
        token: str = "",
        timeout: float = 15.0,
        cache_dir: Path | None = None,
        user_token: str = "",
        user_token_qq: str = "",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = (token or "").strip()
        self.user_token = (user_token or "").strip()
        self.user_token_qq = str(user_token_qq or "").strip()
        self.timeout = timeout
        self.cache_dir = cache_dir
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()
        self._catalog: ChuCatalog | None = None
        self._catalog_lock = asyncio.Lock()
        self._personal_friend_code: int | None = None

    def has_token(self) -> bool:
        return bool(self.token)

    def has_user_token(self) -> bool:
        return bool(self.user_token)

    async def _get_client(self) -> httpx.AsyncClient:
        async with self._lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.AsyncClient(
                    timeout=httpx.Timeout(self.timeout, connect=min(10.0, self.timeout)),
                    follow_redirects=True,
                    headers={
                        "User-Agent": "AstrBot-MaimaiB50/1.0 (+https://github.com/astrbot)",
                        "Accept": "application/json",
                    },
                )
            return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    # ------------------------------------------------------------------ HTTP

    async def _request(self, path: str, *, auth: bool = True, params: dict | None = None) -> Any:
        if auth and not self.token:
            raise NotConfigured(
                "还没配置落雪查分器开发者密钥，查不了中二节奏。",
                "在 AstrBot 控制台 → 插件 →「舞萌/中二 Best50」配置里填写 lxns_developer_token；"
                "密钥到 https://maimai.lxns.net/developer 申请。",
            )

        headers = {"Authorization": self.token} if (auth and self.token) else {}
        url = f"{self.base_url}/{path.lstrip('/')}"
        client = await self._get_client()
        try:
            resp = await client.get(url, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise UpstreamError("连接落雪查分器超时，请稍后再试。", "检查本机能否访问 https://maimai.lxns.net。") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("连接落雪查分器失败。", f"网络错误：{exc.__class__.__name__}") from exc

        if resp.status_code == 401:
            raise NotConfigured(
                "落雪查分器鉴权失败（401）。",
                "请检查 lxns_developer_token 是否填写正确、是否过期；个人 API 密钥不能用于开发者接口。",
            )
        if resp.status_code == 403:
            raise PrivacyBlocked(
                "该玩家没有允许第三方读取成绩（403）。",
                "需要玩家在 https://maimai.lxns.net/user/settings 打开「允许第三方读取谱面成绩」，"
                "且账号已同步到落雪查分器。",
            )
        if resp.status_code == 404:
            raise PlayerNotFound(
                "落雪查分器里找不到这个玩家（404）。",
                "确认好友码正确，或该 QQ 号已经绑定落雪查分器并同步过成绩。",
            )
        if resp.status_code == 429:
            raise RateLimited("落雪查分器请求太频繁（429）。", "落雪限制每个 IP 每秒 5 次，请稍后再试。")
        if resp.status_code >= 500:
            raise UpstreamError(f"落雪查分器暂时不可用（HTTP {resp.status_code}）。", "稍后再试。")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise UpstreamError("落雪查分器返回的内容不是 JSON。", f"HTTP {resp.status_code}") from exc

        if isinstance(payload, dict) and payload.get("success") is False:
            message = str(payload.get("message") or "未知错误")
            raise UpstreamError(f"落雪查分器返回错误：{message}")
        return payload

    @staticmethod
    def _unwrap(payload: Any) -> Any:
        if isinstance(payload, dict):
            if "data" in payload and payload.get("success", True) is not False:
                return payload["data"]
            return payload
        return payload

    # ------------------------------------------------------- 个人 API（X-User-Token）
    #
    # 个人密钥只能查密钥主人自己的数据，适合还没申请到开发者密钥时先用起来：
    #   GET /user/chunithm/player        玩家信息
    #   GET /user/chunithm/player/bests  官方切好的 Best30 + Selection10 + New20
    # 注意个人接口的玩家信息没有 name_plate 字段，分表里会用默认名牌底板代替。

    async def _request_user(self, path: str) -> Any:
        if not self.user_token:
            raise NotConfigured(
                "还没配置落雪个人 API 密钥。",
                "可以在插件配置里填写 lxns_user_token（落雪「账号详情」页生成的个人密钥）。",
            )
        url = f"{self.base_url}/{path.lstrip('/')}"
        client = await self._get_client()
        try:
            resp = await client.get(url, headers={"X-User-Token": self.user_token})
        except httpx.TimeoutException as exc:
            raise UpstreamError("连接落雪查分器超时，请稍后再试。", "检查本机能否访问 https://maimai.lxns.net。") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("连接落雪查分器失败。", f"网络错误：{exc.__class__.__name__}") from exc

        if resp.status_code == 401:
            raise NotConfigured(
                "落雪个人 API 密钥无效（401）。",
                "请到 https://maimai.lxns.net/user/profile 重新生成个人密钥；个人密钥和开发者密钥不能混用。",
            )
        if resp.status_code == 403:
            raise PrivacyBlocked("落雪个人 API 拒绝访问（403）。", "确认账号状态正常，或稍后再试。")
        if resp.status_code == 404:
            raise PlayerNotFound(
                "落雪个人 API 没有找到数据（404）。",
                "该账号可能还没有同步成绩：到 https://maimai.lxns.net/ 上传一次成绩后再试。",
            )
        if resp.status_code == 429:
            raise RateLimited("落雪查分器请求太频繁（429）。", "稍后再试。")
        if resp.status_code >= 500:
            raise UpstreamError(f"落雪查分器暂时不可用（HTTP {resp.status_code}）。", "稍后再试。")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise UpstreamError("落雪个人 API 返回的内容不是 JSON。", f"HTTP {resp.status_code}") from exc
        if isinstance(payload, dict) and payload.get("success") is False:
            raise UpstreamError(f"落雪个人 API 返回错误：{payload.get('message') or '未知错误'}")
        return payload

    async def personal_info(self) -> dict:
        data = self._unwrap(await self._request_user("user/chunithm/player"))
        if not isinstance(data, dict) or not data.get("friend_code"):
            raise PlayerNotFound(
                "落雪个人 API 没有返回玩家信息。",
                "确认个人密钥对应的账号已经同步过中二节奏成绩。",
            )
        return data

    async def personal_bests(self) -> dict:
        data = self._unwrap(await self._request_user("user/chunithm/player/bests"))
        if not isinstance(data, dict):
            raise UpstreamError("落雪个人 API 返回的 Best 数据格式不对。")
        return data

    async def personal_friend_code(self) -> int:
        if self._personal_friend_code is not None:
            return self._personal_friend_code
        info = await self.personal_info()
        code = _int(info.get("friend_code"))
        if code <= 0:
            raise PlayerNotFound("个人密钥对应的账号还没有好友码。", "先同步一次中二节奏成绩。")
        self._personal_friend_code = code
        return code

    async def personal_applies(self, *, qq: str | None = None, friend_code: int | None = None) -> bool:
        """判断这次查询能不能用个人密钥（只能查密钥主人自己）。

        - 配置了开发者密钥时始终返回 False（开发者接口优先）；
        - 查询参数是好友码：与个人账号好友码一致时可用；
        - 查询参数是 QQ：只有配置了 ``lxns_user_token_qq`` 且相同才可用。
        """
        if not self.user_token or self.token:
            # 配置了开发者密钥时优先走开发者接口：能查任何人，也不受个人密钥过期影响
            return False
        if friend_code:
            try:
                return int(friend_code) == await self.personal_friend_code()
            except B50Error:
                return False
        if qq and self.user_token_qq:
            return str(qq) == self.user_token_qq
        return False

    # --------------------------------------------------------------- players

    async def player_info(self, *, qq: str | None = None, friend_code: int | None = None) -> dict:
        if friend_code:
            payload = await self._request(f"chunithm/player/{int(friend_code)}")
        elif qq:
            payload = await self._request(f"chunithm/player/qq/{str(qq).strip()}")
        else:
            raise NotConfigured("没有可查询的落雪账号。", "请用 /b50绑定 中二 <好友码> 绑定，或在指令后面直接写好友码。")
        data = self._unwrap(payload)
        if not isinstance(data, dict) or not data.get("friend_code"):
            raise PlayerNotFound("落雪查分器没有返回玩家信息。", "确认好友码或 QQ 绑定是否正确。")
        return data

    async def bests(self, friend_code: int) -> dict:
        payload = await self._request(f"chunithm/player/{int(friend_code)}/bests")
        data = self._unwrap(payload)
        if not isinstance(data, dict):
            raise UpstreamError("落雪返回的 Best 数据格式不对。")
        return data

    # --------------------------------------------------------------- catalog

    async def song_catalog(self) -> ChuCatalog:
        async with self._catalog_lock:
            if self._catalog is not None:
                return self._catalog

            cached = self._load_cached_catalog()
            if cached is not None:
                self._catalog = cached
                return cached

            try:
                payload = await self._request("chunithm/song/list", auth=False)
                data = self._unwrap(payload)
                if not isinstance(data, dict) or not data.get("songs"):
                    raise UpstreamError("落雪曲目列表为空。")
                catalog = ChuCatalog.from_payload(data)
                self._save_cached_catalog(data)
                self._catalog = catalog
                return catalog
            except Exception as exc:  # 网络失败时退回旧缓存
                stale = self._load_cached_catalog(ignore_ttl=True)
                if stale is not None:
                    LOGGER.warning("拉取落雪曲目列表失败，使用旧缓存：%s", exc)
                    self._catalog = stale
                    return stale
                raise

    def _catalog_path(self) -> Path | None:
        if self.cache_dir is None:
            return None
        return Path(self.cache_dir) / "chunithm_songs.json"

    def _load_cached_catalog(self, ignore_ttl: bool = False) -> ChuCatalog | None:
        path = self._catalog_path()
        if path is None or not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        fetched_at = _float(payload.get("fetched_at"), 0.0)
        if not ignore_ttl and time.time() - fetched_at > CATALOG_TTL:
            return None
        data = payload.get("data")
        if not isinstance(data, dict) or not data.get("songs"):
            return None
        return ChuCatalog.from_payload(data)

    def _save_cached_catalog(self, data: dict) -> None:
        path = self._catalog_path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"fetched_at": time.time(), "data": data}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            LOGGER.warning("写入落雪曲目缓存失败：%s", exc)


def _parse_score(raw: dict, catalog: ChuCatalog | None) -> ChuScore | None:
    song_id = _int(raw.get("id") or raw.get("song_id"))
    if song_id <= 0:
        return None
    level_index = _int(raw.get("level_index"), 0)
    level_index = level_index if 0 <= level_index <= 5 else 3

    title = str(raw.get("song_name") or raw.get("title") or "").strip()
    level = str(raw.get("level") or "").strip()
    ds = _float(raw.get("ds"), 0.0) or None

    if catalog is not None:
        if not title:
            title = catalog.title(song_id)
        diff = catalog.difficulty(song_id, level_index)
        if not level:
            level = str(diff.get("level") or "")
        if ds is None:
            ds = _float(diff.get("level_value"), 0.0) or None

    score = _int(raw.get("score"))
    rating = raw.get("rating")
    if rating is None or rating == "":
        rating = float(chunithm_rating(ds, score)) if ds else 0.0
    else:
        rating = round(_float(rating), 2)

    return ChuScore(
        song_id=song_id,
        title=title or f"ID {song_id}",
        level_index=level_index,
        level=level,
        score=score,
        rating=rating,
        ds=ds,
        clear=str(raw.get("clear") or "").lower() or None,
        full_combo=str(raw.get("full_combo") or "").lower() or None,
        full_chain=str(raw.get("full_chain") or "").lower() or None,
        rank=str(raw.get("rank") or "").lower() or None,
    )


def build_player(info: dict, bests: dict, catalog: ChuCatalog | None) -> ChuPlayer:
    trophy = info.get("trophy") if isinstance(info.get("trophy"), dict) else {}
    character = info.get("character") if isinstance(info.get("character"), dict) else {}
    name_plate = info.get("name_plate") if isinstance(info.get("name_plate"), dict) else {}

    def build_section(items: Any) -> list[ChuScore]:
        if not isinstance(items, list):
            return []
        scores = [score for score in (_parse_score(item, catalog) for item in items if isinstance(item, dict)) if score]
        scores.sort(key=lambda score: score.rating, reverse=True)
        return scores

    b30 = build_section(bests.get("bests"))[:30]
    s10 = build_section(bests.get("selections"))[:10]
    n20 = build_section(bests.get("new_bests"))[:20]

    rating = _float(info.get("rating"), 0.0)
    player = ChuPlayer(
        name=str(info.get("name") or "未知玩家"),
        rating=rating,
        friend_code=_int(info.get("friend_code")) or None,
        level=_int(info.get("level")),
        over_power=_float(info.get("over_power")),
        trophy=str(trophy.get("name") or ""),
        trophy_color=str(trophy.get("color") or "normal").lower(),
        character_id=_int(character.get("id")) or None,
        name_plate_id=_int(name_plate.get("id")) or None,
        b30=b30,
        s10=s10,
        n20=n20,
    )
    # 查分器给的 rating 偶尔为 0（未同步），用 Best50 反推。
    if player.rating <= 0 and (b30 or s10 or n20):
        player.rating = player.total_rating
    return player


__all__ = ["LxnsClient", "ChuCatalog", "build_player"]
