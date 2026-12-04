"""水鱼查分器（Diving-Fish）舞萌 DX 数据源。

走的是查分器给 Bot 用的公开接口::

    POST /api/maimaidxprober/query/player
    {"username": "水鱼用户名", "b50": true}
    {"qq": "123456789", "b50": true}

不需要开发者密钥；QQ 号查询要求该 QQ 已在查分器里绑定账号并同意用户协议。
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
from .models import MAI_RATE_NAMES, MaiPlayer, MaiScore
from .rating import maimai_rank, maimai_rating

LOGGER = logging.getLogger("astrbot_plugin_maimai_b50")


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


def _parse_score(raw: dict) -> MaiScore | None:
    song_id = _int(raw.get("song_id") or raw.get("songs_id") or raw.get("id"))
    if song_id <= 0:
        return None

    level_index = _int(raw.get("level_index"), 0)
    level_index = level_index if 0 <= level_index <= 4 else 3
    chart_type = str(raw.get("type") or ("DX" if song_id >= 10000 else "SD")).upper()

    achievements = _float(raw.get("achievements"))
    level = str(raw.get("level") or "")
    ds = _float(raw.get("ds"), 0.0) or None

    # 老版本接口用 songs_id + title，新版本用 song_id + title；两种都兼容。
    title = str(raw.get("title") or raw.get("song_name") or "").strip()

    rate = str(raw.get("rate") or "").lower()
    if rate not in MAI_RATE_NAMES:
        rate = ""

    rating = _int(raw.get("ra"), -1)
    if rating < 0:
        rating = maimai_rating(ds, achievements) if ds else 0
    if not rate:
        rate = maimai_rank(achievements).lower().replace("+", "p")

    fc = str(raw.get("fc") or "").lower() or None
    fs = str(raw.get("fs") or "").lower() or None

    return MaiScore(
        song_id=song_id,
        title=title or f"ID {song_id}",
        level_index=level_index,
        level=level,
        achievements=achievements,
        dx_score=_int(raw.get("dxScore") or raw.get("dx_score")),
        rating=max(0, rating),
        rate=rate,
        fc=fc,
        fs=fs,
        ds=ds,
        chart_type=chart_type,
    )


class DivingFishClient:
    def __init__(self, base_url: str = "https://www.diving-fish.com/api/maimaidxprober", timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()
        self._music_data: list[dict] | None = None
        self._music_data_at: float = 0.0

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

    async def query_b50(self, *, username: str | None = None, qq: str | None = None) -> MaiPlayer:
        username = (username or "").strip()
        qq = (qq or "").strip()
        if not username and not qq:
            raise NotConfigured("没有可查询的水鱼账号。", "请用 /b50绑定 水鱼 <用户名> 绑定，或直接把水鱼用户名写在指令后面。")

        payload: dict[str, Any] = {"b50": True}
        if username:
            payload["username"] = username
        else:
            payload["qq"] = qq

        url = f"{self.base_url}/query/player"
        client = await self._get_client()
        try:
            resp = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise UpstreamError("连接水鱼查分器超时，请稍后再试。", "如果一直超时，检查本机能否访问 https://www.diving-fish.com。") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("连接水鱼查分器失败。", f"网络错误：{exc.__class__.__name__}") from exc

        if resp.status_code == 400:
            raise PlayerNotFound(
                "水鱼查分器里没有这个用户。",
                "请确认水鱼用户名拼写正确（注意区分大小写），或在 https://www.diving-fish.com/maimaidx/prober/ 注册后先上传一次成绩。",
            )
        if resp.status_code == 403:
            raise PrivacyBlocked(
                "这个 QQ 号没法从水鱼查到成绩。",
                "需要该 QQ 在水鱼查分器里绑定账号并同意用户协议；也可以改用「/maib50 水鱼用户名」直接查询。",
            )
        if resp.status_code == 429:
            raise RateLimited("水鱼查分器请求太频繁，被限流了。", "水鱼对查询频率有限制，请过几分钟再试。")
        if resp.status_code >= 500:
            raise UpstreamError(f"水鱼查分器暂时不可用（HTTP {resp.status_code}）。", "稍后再试。")

        try:
            data = resp.json()
        except ValueError as exc:
            raise UpstreamError("水鱼查分器返回的内容不是 JSON。", f"HTTP {resp.status_code}，可能是维护页面。") from exc

        if not isinstance(data, dict):
            raise UpstreamError("水鱼查分器返回了未知的数据结构。")

        return self._parse_player(data)

    async def fetch_records(self, credential: str) -> list[dict]:
        """读取水鱼当前全量成绩；credential 支持 OAuth Bearer 或 Import-Token。"""
        credential = (credential or "").strip()
        if not credential:
            raise NotConfigured("缺少水鱼上传凭证。", "请先 /绑定水鱼 或 /绑定水鱼token。")
        headers = (
            {"Authorization": credential}
            if credential.startswith("Bearer ")
            else {"Import-Token": credential}
        )
        url = f"{self.base_url}/player/records"
        client = await self._get_client()
        try:
            resp = await client.get(url, headers=headers, timeout=60.0)
        except httpx.TimeoutException as exc:
            raise UpstreamError("读取水鱼现有成绩超时。", "稍后再试。") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("连接水鱼查分器失败。", f"网络错误：{exc.__class__.__name__}") from exc
        if resp.status_code in (401, 403):
            raise PrivacyBlocked("水鱼凭证没有读取成绩的权限。", "请重新 /绑定水鱼 或更新 Import-Token。")
        if resp.status_code == 429:
            raise RateLimited("水鱼查分器请求太频繁，稍后再试。")
        if resp.status_code != 200:
            raise UpstreamError(f"水鱼查分器返回 HTTP {resp.status_code}。", "稍后再试。")
        try:
            data = resp.json()
        except ValueError as exc:
            raise UpstreamError("水鱼查分器返回的内容不是 JSON。") from exc
        records = data.get("records") if isinstance(data, dict) else None
        return [item for item in (records or []) if isinstance(item, dict)]

    async def fetch_music_data(
        self,
        cache_path: Path | None = None,
        ttl_seconds: int = 86400,
    ) -> list[dict]:
        """获取水鱼全曲库定数表（带内存与本地文件缓存，失败时静默降级）。"""
        now = time.monotonic()
        if self._music_data is not None and (now - self._music_data_at) < ttl_seconds:
            return self._music_data

        disk_fallback: list[dict] | None = None
        if cache_path is not None and cache_path.is_file():
            try:
                age = time.time() - cache_path.stat().st_mtime
                raw = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, list) and raw:
                    disk_fallback = [item for item in raw if isinstance(item, dict)]
                    if age < ttl_seconds:
                        self._music_data = disk_fallback
                        self._music_data_at = now
                        return disk_fallback
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("读取本地水鱼曲库缓存失败：%s", exc)

        url = f"{self.base_url}/music_data"
        try:
            client = await self._get_client()
            resp = await client.get(url, timeout=max(20.0, self.timeout))
            if resp.status_code == 200:
                raw = resp.json()
                if isinstance(raw, list) and raw:
                    items = [item for item in raw if isinstance(item, dict)]
                    self._music_data = items
                    self._music_data_at = now
                    if cache_path is not None:
                        try:
                            cache_path.parent.mkdir(parents=True, exist_ok=True)
                            tmp = cache_path.with_suffix(".tmp")
                            tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
                            tmp.replace(cache_path)
                        except OSError as exc:
                            LOGGER.debug("写入本地水鱼曲库缓存失败：%s", exc)
                    return items
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("拉取水鱼曲库 music_data 失败：%s", exc)

        if disk_fallback is not None:
            self._music_data = disk_fallback
            self._music_data_at = now
            return disk_fallback
        return []

    async def check_import_token(self, token: str) -> dict:
        """用只读接口校验 Import-Token，并取回它所属的水鱼账号。

        水鱼对 ``/player/records`` 的 Import-Token 校验很直接：无效会返回 400
        「导入token有误」。这里不会写入任何数据。
        """
        token = (token or "").strip()
        if not token:
            raise NotConfigured("Import-Token 不能为空。", "水鱼 →「编辑个人资料」→ 生成 Import-Token。")

        url = f"{self.base_url}/player/records"
        client = await self._get_client()
        try:
            resp = await client.get(url, headers={"Import-Token": token}, timeout=60.0)
        except httpx.TimeoutException as exc:
            raise UpstreamError("校验 Import-Token 超时，请稍后再试。") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("连接水鱼查分器失败。", f"网络错误：{exc.__class__.__name__}") from exc

        if resp.status_code == 400:
            raise B50Error(
                "水鱼提示「导入token有误」。",
                "请到水鱼 →「编辑个人资料」重新生成 Import-Token；注意不要和 OAuth 的 client_secret 搞混。",
            )
        if resp.status_code in (401, 403):
            raise PrivacyBlocked("这个 Import-Token 没有权限读取成绩。", "请重新生成 Import-Token 后再试。")
        if resp.status_code == 429:
            raise RateLimited("水鱼查分器请求太频繁，稍后再试。")
        if resp.status_code != 200:
            raise UpstreamError(f"水鱼查分器返回 HTTP {resp.status_code}，稍后再试。")

        try:
            data = resp.json()
        except ValueError as exc:
            raise UpstreamError("水鱼查分器返回的内容不是 JSON。") from exc
        if not isinstance(data, dict):
            raise UpstreamError("水鱼查分器返回了未知的数据结构。")

        username = str(data.get("username") or "").strip()
        if not username:
            raise UpstreamError("Import-Token 校验成功，但没有返回水鱼用户名。", "请重新生成 Import-Token 后再试。")
        return {
            "username": username,
            "nickname": str(data.get("nickname") or "").strip(),
            "rating": data.get("rating"),
            "records": len(data.get("records") or []),
        }

    @staticmethod
    def _parse_player(data: dict) -> MaiPlayer:
        # 有的版本把玩家信息放在 user 里，有的直接放顶层。
        user = data.get("user") if isinstance(data.get("user"), dict) else data
        charts = data.get("charts") if isinstance(data.get("charts"), dict) else {}

        sd_raw = charts.get("sd") or []
        dx_raw = charts.get("dx") or []
        if not sd_raw and not dx_raw:
            raise UpstreamError("水鱼返回的成绩列表是空的。", "该账号可能还没有上传成绩。")

        def build(items: list[dict]) -> list:
            scores = [score for score in (_parse_score(item) for item in items if isinstance(item, dict)) if score]
            scores.sort(key=lambda score: score.rating, reverse=True)
            return scores

        b35 = build(sd_raw)[:35]
        b15 = build(dx_raw)[:15]

        rating = _int(user.get("rating"))
        if rating <= 0:
            rating = sum(score.rating for score in b35 + b15)

        name = str(user.get("nickname") or user.get("username") or "").strip() or "未知玩家"
        return MaiPlayer(
            name=name,
            rating=rating,
            plate=str(user.get("plate") or ""),
            additional_rating=_int(user.get("additional_rating")),
            b35=b35,
            b15=b15,
            username=str(user.get("username") or ""),
        )


__all__ = ["DivingFishClient", "B50Error"]
