"""成绩数据源。

预留了统一的 `ScoreSource` 接口，默认实现为 **水鱼查分器 (diving-fish)**：
    - POST {base}/query/player              公开 B50 查询（username 或 qq）
    - GET  {base}/music_data                曲目数据（用于计算 DX 分数上限）
    - GET  {base}/dev/player/records        开发者接口（需 Developer-Token，完整成绩）
    - GET  https://www.diving-fish.com/covers/{id:05d}.png   曲绘

注意：水鱼不提供“游玩 PC 数”，可通过 `play_count_provider` 外部补充
（例如读取 Bot 自己的数据库 / 本地 JSON）。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional

from .models import B50Data, Player, Score

PlayCountProvider = Callable[[int, int], Optional[int]]   # (song_id, level_index) -> PC


class ProberError(Exception):
    pass


class ScoreSource:
    """所有数据源的抽象接口。实现 fetch_b50 即可接入其它查分器（如落雪）。"""

    def fetch_b50(self, *, username: Optional[str] = None, qq: Optional[str] = None) -> B50Data:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# 水鱼查分器
# ---------------------------------------------------------------------------
class DivingFishSource(ScoreSource):
    DEFAULT_BASE = "https://www.diving-fish.com/api/maimaidxprober"
    COVER_URL = "https://www.diving-fish.com/covers/{:05d}.png"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE,
        developer_token: str = "",
        cache_dir: str = "cache",
        timeout: float = 15,
        play_count_provider: Optional[PlayCountProvider] = None,
        download_covers: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.developer_token = developer_token
        self.cache_dir = cache_dir
        self.timeout = timeout
        self.play_count_provider = play_count_provider
        self.download_covers = download_covers
        os.makedirs(os.path.join(cache_dir, "covers"), exist_ok=True)

    # ---- HTTP --------------------------------------------------------------
    def _request(self, method: str, path: str, payload: Optional[dict] = None,
                 headers: Optional[dict] = None):
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        h = {"User-Agent": "X1NP-Bot-B50/1.0", "Content-Type": "application/json"}
        h.update(headers or {})
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")
            if e.code == 400:
                raise ProberError("未找到该玩家，请确认用户名/QQ 已绑定水鱼查分器") from e
            if e.code == 403:
                raise ProberError("该玩家已设置隐私或未同意用户协议") from e
            raise ProberError(f"水鱼接口错误 HTTP {e.code}: {body[:200]}") from e
        except urllib.error.URLError as e:
            raise ProberError(f"无法连接水鱼查分器: {e.reason}") from e

    # ---- 公开接口 ------------------------------------------------------------
    def query_player_b50(self, username: Optional[str] = None, qq: Optional[str] = None) -> dict:
        if not username and not qq:
            raise ProberError("username 与 qq 至少提供一个")
        payload = {"b50": True}
        if username:
            payload["username"] = username
        else:
            payload["qq"] = str(qq)
        return self._request("POST", "/query/player", payload)

    def get_music_data(self, max_age: float = 86400) -> List[dict]:
        path = os.path.join(self.cache_dir, "music_data.json")
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        try:
            data = self._request("GET", "/music_data")
        except ProberError:
            if os.path.exists(path):          # 网络失败时退回旧缓存
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            raise
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return data

    def get_dev_records(self, username: Optional[str] = None, qq: Optional[str] = None) -> dict:
        """开发者接口：获取玩家完整成绩（需在水鱼申请 Developer-Token）。"""
        if not self.developer_token:
            raise ProberError("未配置 developer_token")
        q = f"username={username}" if username else f"qq={qq}"
        return self._request("GET", f"/dev/player/records?{q}",
                             headers={"Developer-Token": self.developer_token})

    # ---- 曲绘 ----------------------------------------------------------------
    @staticmethod
    def _cover_ids(song_id: int) -> List[int]:
        ids = []
        if 10000 < song_id <= 11000:
            ids.append(song_id - 10000)
        ids.append(song_id)
        if song_id > 10000 and song_id - 10000 not in ids:
            ids.append(song_id - 10000)
        return ids

    def fetch_cover(self, song_id: int) -> Optional[str]:
        cover_dir = os.path.join(self.cache_dir, "covers")
        for cid in self._cover_ids(song_id):
            local = os.path.join(cover_dir, f"{cid:05d}.png")
            if os.path.exists(local):
                return local
        if not self.download_covers:
            return None
        for cid in self._cover_ids(song_id):
            local = os.path.join(cover_dir, f"{cid:05d}.png")
            try:
                req = urllib.request.Request(self.COVER_URL.format(cid),
                                             headers={"User-Agent": "X1NP-Bot-B50/1.0"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    content = resp.read()
                with open(local, "wb") as f:
                    f.write(content)
                return local
            except Exception:
                continue
        return None

    # ---- 组装 ----------------------------------------------------------------
    def fetch_b50(self, *, username: Optional[str] = None, qq: Optional[str] = None) -> B50Data:
        raw = self.query_player_b50(username=username, qq=qq)
        try:
            music = {str(m["id"]): m for m in self.get_music_data()}
        except ProberError:
            music = {}
        data = parse_divingfish_b50(raw, music, self.play_count_provider)
        data.player.qq = str(qq) if qq else None

        with ThreadPoolExecutor(max_workers=8) as pool:
            scores = data.all_scores
            for s, path in zip(scores, pool.map(lambda s: self.fetch_cover(s.song_id), scores)):
                s.cover_path = path
        return data


def _max_dx(music: Dict[str, dict], song_id: int, level_index: int) -> Optional[int]:
    m = music.get(str(song_id))
    if not m:
        return None
    try:
        return sum(m["charts"][level_index]["notes"]) * 3
    except (KeyError, IndexError, TypeError):
        return None


def parse_divingfish_b50(raw: dict, music: Optional[Dict[str, dict]] = None,
                         play_count_provider: Optional[PlayCountProvider] = None) -> B50Data:
    """把水鱼 /query/player (b50=true) 的返回解析为 B50Data。"""
    music = music or {}

    def conv(r: dict) -> Score:
        sid, li = int(r["song_id"]), int(r["level_index"])
        return Score(
            song_id=sid,
            title=r.get("title", ""),
            type=r.get("type", "SD"),
            level_index=li,
            level=r.get("level", ""),
            ds=float(r.get("ds", 0)),
            achievements=float(r.get("achievements", 0)),
            dx_score=int(r.get("dxScore", 0)),
            max_dx_score=r.get("max_dx_score") or _max_dx(music, sid, li),
            fc=r.get("fc", "") or "",
            fs=r.get("fs", "") or "",
            ra=r.get("ra"),
            rate=r.get("rate"),
            play_count=r.get("play_count") if r.get("play_count") is not None
            else (play_count_provider(sid, li) if play_count_provider else None),
        )

    charts = raw.get("charts", {})
    player = Player(
        username=raw.get("username", ""),
        nickname=raw.get("nickname", raw.get("username", "")),
        rating=int(raw.get("rating", 0)),
        additional_rating=raw.get("additional_rating"),
        plate_name=raw.get("plate", "") or "",
    )
    b35 = sorted((conv(r) for r in charts.get("sd", [])), key=lambda s: (-s.ra, -s.achievements))
    b15 = sorted((conv(r) for r in charts.get("dx", [])), key=lambda s: (-s.ra, -s.achievements))
    data = B50Data(player=player, b35=b35, b15=b15)
    if not player.rating:
        player.rating = data.b35_sum + data.b15_sum
    return data


# ---------------------------------------------------------------------------
# 本地 JSON（格式与水鱼返回一致，便于 Bot 先自行请求再交给生成器）
# ---------------------------------------------------------------------------
class LocalJsonSource(ScoreSource):
    def __init__(self, path: str, play_count_provider: Optional[PlayCountProvider] = None):
        self.path = path
        self.play_count_provider = play_count_provider

    def fetch_b50(self, *, username=None, qq=None) -> B50Data:
        with open(self.path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return parse_divingfish_b50(raw, None, self.play_count_provider)


def json_play_count_provider(path: str) -> Optional[PlayCountProvider]:
    """从 JSON 读取 PC 数：{"11451-3": 12, "834-4": 30}  (key = 曲目ID-难度序号)"""
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        table = json.load(f)
    return lambda sid, li: table.get(f"{sid}-{li}")
