"""曲绘 / 名牌 / 角色立绘的下载与缓存。

落雪查分器公开了游戏资源 CDN（https://assets2.lxns.net），水鱼查分器也提供曲绘
封面（https://www.diving-fish.com/covers/{id:05d}.png）。图片按需下载到插件数据
目录，之后离线复用；下载失败时曲绘用占位图，名牌 / 角色立绘则直接跳过，不会让
整张分表渲染失败。
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

LOGGER = logging.getLogger("astrbot_plugin_maimai_b50")

MAX_IMAGE_BYTES = 8 * 1024 * 1024
USER_AGENT = "AstrBot-MaimaiB50/1.0 (+https://github.com/astrbot)"


def placeholder(size: tuple[int, int]) -> Image.Image:
    """下载失败时的曲绘占位图：深蓝渐变 + 一个音符。"""
    width, height = size
    img = Image.new("RGBA", size, (34, 36, 54, 255))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / max(1, height - 1)
        draw.line(
            [(0, y), (width, y)],
            fill=(int(40 + 26 * ratio), int(42 + 20 * ratio), int(70 + 34 * ratio), 255),
        )
    cx, cy = width // 2, int(height * 0.45)
    r = max(4, width // 9)
    draw.ellipse((cx - r, cy + r, cx, cy + 2 * r), fill=(140, 146, 190, 255))
    draw.rectangle((cx, cy - 2 * r, cx + max(2, r // 3), cy + 2 * r), fill=(140, 146, 190, 255))
    draw.rectangle((cx, cy - 2 * r, cx + 2 * r, cy - 2 * r + max(2, r // 3)), fill=(140, 146, 190, 255))
    draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=6, outline=(70, 74, 108, 255), width=1)
    return img


class AssetStore:
    def __init__(
        self,
        cache_dir: Path,
        *,
        assets_base: str = "https://assets2.lxns.net",
        covers_base: str = "https://www.diving-fish.com/covers",
        timeout: float = 15.0,
        enabled: bool = True,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.assets_base = assets_base.rstrip("/")
        self.covers_base = covers_base.rstrip("/")
        self.timeout = timeout
        self.enabled = enabled
        self._client: httpx.AsyncClient | None = None
        self._client_lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(8)
        self._key_locks: dict[str, asyncio.Lock] = {}
        self._memory: dict[str, Image.Image] = {}
        self._missing: set[str] = set()

    async def _get_client(self) -> httpx.AsyncClient:
        async with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.AsyncClient(
                    timeout=httpx.Timeout(self.timeout, connect=min(10.0, self.timeout)),
                    follow_redirects=True,
                    headers={"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.8"},
                )
            return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    def _lock_for(self, key: str) -> asyncio.Lock:
        lock = self._key_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[key] = lock
        return lock

    async def _download(self, url: str, dest: Path) -> bool:
        async with self._semaphore:
            client = await self._get_client()
            try:
                resp = await client.get(url)
            except httpx.HTTPError:
                return False
            if resp.status_code != 200:
                return False
            content_type = resp.headers.get("content-type", "")
            if "image" not in content_type:
                return False
            content = resp.content
            if not content or len(content) > MAX_IMAGE_BYTES:
                return False
            try:
                with Image.open(io.BytesIO(content)) as check:
                    check.verify()
            except Exception:
                return False
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix(dest.suffix + ".part")
                tmp.write_bytes(content)
                tmp.replace(dest)
            except OSError as exc:
                LOGGER.warning("写入图片缓存失败 %s: %s", dest, exc)
                return False
            return True

    def _cached_image(self, path: Path, key: str) -> Image.Image | None:
        cached = self._memory.get(key)
        if cached is not None:
            return cached
        if not path.is_file():
            return None
        try:
            with Image.open(path) as img:
                image = img.convert("RGBA")
        except (OSError, ValueError):
            return None
        self._memory[key] = image
        return image

    async def _fetch(self, key: str, urls: list[str], dest: Path) -> Image.Image | None:
        """按顺序尝试 urls，成功返回图片；都失败返回 None。"""
        if not self.enabled:
            return None
        if key in self._missing:
            return None

        cached = self._cached_image(dest, key)
        if cached is not None:
            return cached

        async with self._lock_for(key):
            cached = self._cached_image(dest, key)
            if cached is not None:
                return cached
            for url in urls:
                if await self._download(url, dest):
                    image = self._cached_image(dest, key)
                    if image is not None:
                        return image
            self._missing.add(key)
            return None

    # ------------------------------------------------------------------ 曲绘

    async def mai_jacket(self, song_id: int) -> Image.Image:
        base = song_id - 10000 if 10000 <= song_id < 100000 else song_id
        base = max(0, base)
        key = f"mai/{song_id}"
        dest = self.cache_dir / "maimai" / "jacket" / f"{song_id}.png"
        urls = [
            f"{self.assets_base}/maimai/jacket/{base}.png",
            f"{self.assets_base}/maimai/jacket/{song_id}.png",
            f"{self.covers_base}/{base:05d}.png",
        ]
        image = await self._fetch(key, urls, dest)
        return image or placeholder((96, 96))

    async def chu_jacket(self, song_id: int) -> Image.Image:
        key = f"chu/jacket/{song_id}"
        dest = self.cache_dir / "chunithm" / "jacket" / f"{song_id}.png"
        urls = [f"{self.assets_base}/chunithm/jacket/{song_id}.png"]
        image = await self._fetch(key, urls, dest)
        return image or placeholder((96, 96))

    # ------------------------------------------------------------ 名牌 / 头像

    async def _mai_asset_path(self, kind: str, asset_id: int | None) -> Path | None:
        if not asset_id:
            return None
        key = f"mai/{kind}/{asset_id}"
        dest = self.cache_dir / "maimai" / kind / f"{asset_id}.png"
        image = await self._fetch(
            key,
            [f"{self.assets_base}/maimai/{kind}/{asset_id}.png"],
            dest,
        )
        return dest if image is not None and dest.is_file() else None

    async def mai_icon_path(self, icon_id: int | None) -> Path | None:
        return await self._mai_asset_path("icon", icon_id)

    async def mai_plate_path(self, plate_id: int | None) -> Path | None:
        return await self._mai_asset_path("plate", plate_id)

    async def mai_frame_path(self, frame_id: int | None) -> Path | None:
        return await self._mai_asset_path("frame", frame_id)

    async def chu_plate(self, plate_id: int | None) -> Image.Image | None:
        if not plate_id:
            return None
        key = f"chu/plate/{plate_id}"
        dest = self.cache_dir / "chunithm" / "plate" / f"{plate_id}.png"
        return await self._fetch(key, [f"{self.assets_base}/chunithm/plate/{plate_id}.png"], dest)

    async def chu_character(self, character_id: int | None) -> Image.Image | None:
        if not character_id:
            return None
        key = f"chu/character/{character_id}"
        dest = self.cache_dir / "chunithm" / "character" / f"{character_id}.png"
        return await self._fetch(key, [f"{self.assets_base}/chunithm/character/{character_id}.png"], dest)

    # ------------------------------------------------------------------ 统计

    def stats(self) -> dict:
        files = 0
        size = 0
        if self.cache_dir.is_dir():
            for path in self.cache_dir.rglob("*.png"):
                files += 1
                try:
                    size += path.stat().st_size
                except OSError:
                    pass
        return {"files": files, "mb": round(size / 1024 / 1024, 1), "missing": len(self._missing)}

    @staticmethod
    def fingerprint(path: Path) -> str:
        try:
            return hashlib.md5(Path(path).read_bytes()).hexdigest()[:8]
        except OSError:
            return ""


__all__ = ["AssetStore", "placeholder"]
