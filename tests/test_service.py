"""端到端测试：用本地假服务器模拟水鱼/落雪，跑完整的「查询 → 取图 → 渲染」。

这样不需要真实账号，也不会打到线上查分器。
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from PIL import Image  # noqa: E402

from b50.service import B50Service, ServiceOptions  # noqa: E402

OUT_DIR = PLUGIN_ROOT / "tests" / "_out" / "service"

PNG_BYTES = io.BytesIO()


def _png() -> bytes:
    if PNG_BYTES.tell() == 0:
        image = Image.new("RGB", (48, 48), (90, 80, 160))
        image.save(PNG_BYTES, "PNG")
    return PNG_BYTES.getvalue()


def _mai_charts() -> dict:
    def chart(index: int, dx: bool) -> dict:
        return {
            "song_id": (10000 + index) if dx else index,
            "title": f"测试曲目 {index}",
            "type": "DX" if dx else "SD",
            "level_index": 3,
            "level": "14+",
            "ds": 14.6,
            "achievements": 100.5,
            "dxScore": 2400,
            "ra": 320,
            "rate": "sss",
            "fc": "ap",
            "fs": "fsd",
        }

    return {"sd": [chart(i, False) for i in range(1, 36)], "dx": [chart(i, True) for i in range(1, 16)]}


def _chu_info() -> dict:
    return {
        "name": "测试中二",
        "rating": 16.25,
        "friend_code": 999999999999999,
        "level": 77,
        "over_power": 14.5,
        "trophy": {"id": 1, "name": "测试称号", "color": "gold"},
        "character": {"id": 101},
        "name_plate": {"id": 202},
    }


def _chu_personal_info() -> dict:
    info = _chu_info()
    info["name"] = "个人接口玩家"
    info.pop("name_plate", None)
    return info


def _chu_bests() -> dict:
    def score(song_id: int, index: int, **kwargs) -> dict:
        data = {"id": song_id, "level_index": index, "score": 1_009_000, "clear": "clear", "full_combo": "alljustice"}
        data.update(kwargs)
        return data

    return {
        "bests": [score(7, 3) for _ in range(30)],
        "selections": [score(20, 4) for _ in range(10)],
        "new_bests": [score(7, 3) for _ in range(20)],
    }


def _chu_songs() -> dict:
    return {
        "songs": [
            {"id": 7, "title": "初音ミクの消失", "difficulties": [{"difficulty": 3, "level": "14+", "level_value": 14.5}]},
            {"id": 20, "title": "taboo tears you up", "difficulties": [{"difficulty": 4, "level": "15", "level_value": 15.0}]},
        ]
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # 静音
        pass

    def _json(self, payload: dict, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _image(self):
        body = _png()
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        if self.path.endswith("/query/player"):
            if not payload.get("b50"):
                self._json({"message": "bad request"}, 400)
                return
            if payload.get("username") or payload.get("qq"):
                self._json(
                    {
                        "nickname": "测试舞萌",
                        "username": payload.get("username") or "qq-user",
                        "rating": 15000,
                        "plate": "真·舞姬",
                        "additional_rating": 10,
                        "charts": _mai_charts(),
                    }
                )
                return
        self._json({"message": "not found"}, 404)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path.endswith("/chunithm/song/list"):
            self._json(_chu_songs())
        elif path.endswith("/user/chunithm/player"):
            self._json({"success": True, "code": 200, "data": _chu_personal_info()})
        elif path.endswith("/user/chunithm/player/bests"):
            self._json({"success": True, "code": 200, "data": _chu_bests()})
        elif path.endswith("/chunithm/player/qq/12345"):
            self._json({"success": True, "code": 200, "data": _chu_info()})
        elif path.endswith("/chunithm/player/999999999999999"):
            self._json({"success": True, "code": 200, "data": _chu_info()})
        elif path.endswith("/bests"):
            self._json({"success": True, "code": 200, "data": _chu_bests()})
        elif "/jacket/" in path or "/character/" in path or "/plate/" in path:
            self._image()
        else:
            self._json({"message": "not found"}, 404)


class ServiceEndToEndTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def options(self) -> ServiceOptions:
        base = f"http://127.0.0.1:{self.port}"
        return ServiceOptions(
            lxns_token="test-token",
            divingfish_base=base,
            lxns_base=f"{base}/api/v0",
            lxns_assets_base=base,
            divingfish_covers_base=base,
            timeout=10,
            data_cache_seconds=60,
            fetch_assets=True,
        )

    async def test_maimai_query(self):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        service = B50Service(OUT_DIR / "maimai", self.options())
        try:
            path = await service.query_maimai(qq="12345", tag="tester")
            self.assertTrue(path.is_file())
            with Image.open(path) as img:
                self.assertEqual(img.size, (2576, 2914))
            player = await service.fetch_maimai(qq="12345")
            self.assertEqual(player.name, "测试舞萌")
            self.assertEqual(len(player.b35), 35)
            self.assertEqual(len(player.b15), 15)
            # 第二次应命中缓存
            player2 = await service.fetch_maimai(qq="12345")
            self.assertIs(player, player2)
        finally:
            await service.close()

    async def test_chunithm_query(self):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        service = B50Service(OUT_DIR / "chunithm", self.options())
        try:
            path = await service.query_chunithm(friend_code=999999999999999, tag="tester")
            self.assertTrue(path.is_file())
            with Image.open(path) as img:
                self.assertEqual(img.size, (1600, 2038))
            player = await service.fetch_chunithm(friend_code=999999999999999)
            self.assertEqual(player.name, "测试中二")
            self.assertEqual(len(player.b30), 30)
            self.assertEqual(len(player.s10), 10)
            self.assertEqual(len(player.n20), 20)
            self.assertEqual(player.b30[0].title, "初音ミクの消失")
            self.assertAlmostEqual(player.rating, 16.25, places=2)
        finally:
            await service.close()

    async def test_chunithm_prefers_developer_when_both_configured(self):
        options = self.options()  # 自带 lxns_token="test-token"
        options.lxns_user_token = "personal-token"
        options.lxns_user_token_qq = "12345"
        service = B50Service(OUT_DIR / "both_tokens", options)
        try:
            player = await service.fetch_chunithm(friend_code=999999999999999)
            self.assertEqual(player.name, "测试中二")
            self.assertFalse(await service.lxns.personal_applies(friend_code=999999999999999))
            self.assertFalse(await service.lxns.personal_applies(qq="12345"))
        finally:
            await service.close()

    async def test_chunithm_requires_token(self):
        options = self.options()
        options.lxns_token = ""
        service = B50Service(OUT_DIR / "notoken", options)
        try:
            from b50.errors import NotConfigured

            with self.assertRaises(NotConfigured):
                await service.fetch_chunithm(friend_code=999999999999999)
        finally:
            await service.close()

    async def test_chunithm_personal_token_by_friend_code(self):
        """只配个人密钥时，用自己的好友码走 /user 接口。"""
        options = self.options()
        options.lxns_token = ""
        options.lxns_user_token = "personal-token"
        service = B50Service(OUT_DIR / "personal_fc", options)
        try:
            player = await service.fetch_chunithm(friend_code=999999999999999)
            self.assertEqual(player.name, "个人接口玩家")
            self.assertEqual(len(player.b30), 30)
            self.assertAlmostEqual(player.rating, 16.25, places=2)
        finally:
            await service.close()

    async def test_chunithm_personal_token_by_qq(self):
        options = self.options()
        options.lxns_token = ""
        options.lxns_user_token = "personal-token"
        options.lxns_user_token_qq = "12345"
        service = B50Service(OUT_DIR / "personal_qq", options)
        try:
            player = await service.fetch_chunithm(qq="12345")
            self.assertEqual(player.name, "个人接口玩家")
        finally:
            await service.close()

    async def test_chunithm_personal_token_other_qq_falls_back(self):
        """别人的 QQ 不能用个人密钥，应该落到开发者接口并因缺少密钥报错。"""
        options = self.options()
        options.lxns_token = ""
        options.lxns_user_token = "personal-token"
        options.lxns_user_token_qq = "12345"
        service = B50Service(OUT_DIR / "personal_other", options)
        try:
            from b50.errors import NotConfigured

            with self.assertRaises(NotConfigured):
                await service.fetch_chunithm(qq="54321")
        finally:
            await service.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
