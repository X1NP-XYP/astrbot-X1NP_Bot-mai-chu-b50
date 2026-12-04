"""``/x1np`` 与 ``/x1nptest`` 指令测试：管理员鉴权、自定义配置、桥接请求、页脚与帮助图。"""

from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))
if str(PLUGIN_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT.parent))

OUT_DIR = PLUGIN_ROOT / "tests" / "_out" / "x1np"
os.environ.setdefault("ASTRBOT_ROOT", str(OUT_DIR / "astrbot_root"))

from astrbot_plugin_maimai_b50.b50.fonts import FontSet  # noqa: E402
from astrbot_plugin_maimai_b50.b50.models import MaiPlayer, MaiScore  # noqa: E402
from astrbot_plugin_maimai_b50.b50.service import B50Service, ServiceOptions  # noqa: E402
from astrbot_plugin_maimai_b50.main import (  # noqa: E402
    DEFAULT_HELP_IMAGE_PATH,
    X1NP_DONE_TEXT,
    X1NP_REFUSAL,
    X1NP_UNCONFIGURED,
    mask_sgid,
)

SGID = "SGWCMAID" + "170000000000" + "AB" * 32
OWNER = "100000001"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    status = 200
    reply = {"ok": True, "sgid": SGID}
    last_auth = None
    calls = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        Handler.calls += 1
        Handler.last_auth = self.headers.get("Authorization")
        body = json.dumps(Handler.reply, ensure_ascii=False).encode("utf-8")
        self.send_response(Handler.status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FakeMessageObj:
    message_id = "987654"


class FakeEvent:
    def __init__(self, text, sender=OWNER):
        self.text = text
        self.sender = sender
        self.unified_msg_origin = "test:PrivateMessage:1"
        self.message_obj = FakeMessageObj()
        self.sent = []
        self.stopped = False

    def get_message_str(self):
        return self.text

    def get_sender_id(self):
        return self.sender

    def get_self_id(self):
        return "100000002"

    def get_messages(self):
        return []

    def is_private_chat(self):
        return True

    def stop_event(self):
        self.stopped = True

    async def send(self, chain):
        self.sent.append(chain)


class MaskTest(unittest.TestCase):
    def test_mask_keeps_prefix_and_12_digits(self):
        masked = mask_sgid(SGID)
        expected_prefix = "SGWCMAID" + SGID[8:20]
        self.assertTrue(masked.startswith(expected_prefix))
        self.assertEqual(masked[:20], expected_prefix)
        self.assertTrue(set(masked[20:]) == {"*"})
        self.assertEqual(len(masked), len(SGID))
        self.assertNotIn(SGID[20:], masked)

    def test_short_text(self):
        self.assertEqual(mask_sgid("SGWCMAID123"), "SGWCMAID123")


class X1npTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def _make_plugin(self, **overrides):
        from astrbot_plugin_maimai_b50.main import MaimaiB50Plugin

        cfg = {
            "x1np_owner_qq": OWNER,
            "x1np_bridge_url": f"http://127.0.0.1:{self.port}",
            "x1np_timeout_seconds": 15,
            "cooldown_seconds": 0,
        }
        cfg.update(overrides)
        plugin = MaimaiB50Plugin(context=None, config=cfg)
        plugin._bindings.clear()
        plugin._save_bindings()
        return plugin

    def setUp(self):
        Handler.status = 200
        Handler.reply = {"ok": True, "sgid": SGID}
        Handler.last_auth = None
        Handler.calls = 0
        self.plugin = self._make_plugin()

    async def asyncTearDown(self):
        await self.plugin.terminate()

    async def test_owner_without_token_prompts_binding(self):
        # 取码成功后进入和 /b50 <二维码> 相同的更新链路；没绑定凭证时先提示绑定
        event = FakeEvent("/x1np")
        await self.plugin.x1np(event)
        text = event.sent[0].chain[0].text
        self.assertIn("Import-Token", text)
        self.assertIn("/绑定水鱼token", text)

    async def test_unconfigured_owner_refuses_without_calling_bridge(self):
        plugin = self._make_plugin(x1np_owner_qq="")
        try:
            ev1 = FakeEvent("/x1np")
            await plugin.x1np(ev1)
            self.assertEqual(ev1.sent[0].chain[0].text, X1NP_UNCONFIGURED)

            ev2 = FakeEvent("/x1nptest")
            await plugin.x1nptest(ev2)
            self.assertEqual(ev2.sent[0].chain[0].text, X1NP_UNCONFIGURED)
            self.assertEqual(Handler.calls, 0)
        finally:
            await plugin.terminate()

    async def test_other_user_refused(self):
        event = FakeEvent("/x1np", sender="111111")
        await self.plugin.x1np(event)
        self.assertEqual(event.sent[0].chain[0].text, X1NP_REFUSAL)

    async def test_x1nptest_owner_masked(self):
        event = FakeEvent("/x1nptest")
        await self.plugin.x1nptest(event)
        text = event.sent[0].chain[0].text
        self.assertIn(mask_sgid(SGID), text)
        self.assertIn("测试模式", text)
        self.assertNotIn(SGID, text)

    async def test_x1nptest_other_refused(self):
        event = FakeEvent("/x1nptest", sender="111111")
        await self.plugin.x1nptest(event)
        self.assertEqual(event.sent[0].chain[0].text, X1NP_REFUSAL)

    async def test_custom_refusal_done_and_cmd_desc(self):
        plugin = self._make_plugin(
            x1np_refusal_text="自定义拒绝语",
            x1np_done_text="自定义完成语",
            x1np_cmd_desc="自定义主指令描述",
            x1np_test_cmd_desc="自定义测试指令描述",
        )
        try:
            event = FakeEvent("/x1np", sender="222222")
            await plugin.x1np(event)
            self.assertEqual(event.sent[0].chain[0].text, "自定义拒绝语")
            self.assertEqual(plugin._x1np_done_text, "自定义完成语")
            help_text = plugin._build_help_text()
            self.assertIn("自定义主指令描述", help_text)
            self.assertIn("自定义测试指令描述", help_text)
        finally:
            await plugin.terminate()

    async def test_bundled_help_image_resolved_by_default(self):
        self.assertEqual(self.plugin._help_image_path, DEFAULT_HELP_IMAGE_PATH)
        self.assertTrue(DEFAULT_HELP_IMAGE_PATH.is_file())

    async def test_x1np_guard_blocks_before_bridge(self):
        import time

        self.plugin._set_binding(OWNER, "last_arcade_success_at", time.time())
        self.plugin._set_binding(OWNER, "last_arcade_success_user_id", 123)
        self.plugin._set_binding(OWNER, "arcade_user_id", 123)
        event = FakeEvent("/x1np")
        await self.plugin.x1np(event)
        self.assertEqual(event.sent[0].chain[0].text, "请勿重复上传成绩，10分钟后再试")
        self.assertEqual(Handler.calls, 0)

    async def test_bridge_error(self):
        Handler.reply = {"ok": False, "error": "本地桥接窗口未就绪"}
        event = FakeEvent("/x1np")
        await self.plugin.x1np(event)
        self.assertIn("本地桥接窗口未就绪", event.sent[0].chain[0].text)

    async def test_bridge_bad_sgid(self):
        Handler.reply = {"ok": True, "sgid": "SGWCMAID123"}
        event = FakeEvent("/x1np")
        await self.plugin.x1np(event)
        self.assertIn("不合法", event.sent[0].chain[0].text)

    async def test_bridge_http_error(self):
        Handler.status = 500
        event = FakeEvent("/x1np")
        await self.plugin.x1np(event)
        self.assertIn("HTTP 500", event.sent[0].chain[0].text)

    async def test_bridge_token_sent(self):
        self.plugin._x1np_token_value = "secret-token"
        event = FakeEvent("/x1np")
        await self.plugin.x1np(event)
        self.assertEqual(Handler.last_auth, "Bearer secret-token")

    async def test_done_text_constant(self):
        self.assertIn("自动获取二维码并更新 B50 分表完成", X1NP_DONE_TEXT)

    async def test_magical_footer_default_and_custom(self):
        from PIL import Image

        player = MaiPlayer(
            name="Tester",
            rating=15000,
            b35=[
                MaiScore(
                    song_id=1,
                    title="Song 1",
                    level_index=3,
                    level="14",
                    achievements=100.5,
                    dx_score=2000,
                    rating=300,
                    rate="sssp",
                    ds=14.0,
                    chart_type="SD",
                )
            ],
            b15=[],
            username="tester",
        )
        captured: list[str | None] = []

        def fake_render(*args, **kwargs):
            captured.append(kwargs.get("footer_text"))
            out = Path(args[3])
            out.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (10, 10)).save(out, "PNG")
            return out

        async def fake_fetch(**kwargs):
            return player

        async def fake_jackets(p):
            return {}

        svc_default = B50Service(
            OUT_DIR / "footer_default",
            ServiceOptions(fetch_assets=False, magical_use_custom_footer=False, magical_footer_text="Custom Footer"),
        )
        svc_default.fonts = FontSet(None, None)
        svc_default.fetch_maimai = fake_fetch
        svc_default._maimai_jackets = fake_jackets

        svc_custom = B50Service(
            OUT_DIR / "footer_custom",
            ServiceOptions(fetch_assets=False, magical_use_custom_footer=True, magical_footer_text="Custom Footer"),
        )
        svc_custom.fonts = FontSet(None, None)
        svc_custom.fetch_maimai = fake_fetch
        svc_custom._maimai_jackets = fake_jackets

        try:
            with patch("astrbot_plugin_maimai_b50.b50.service.render_maimai_magical", side_effect=fake_render):
                await svc_default.query_maimai(username="tester")
                await svc_custom.query_maimai(username="tester")
        finally:
            await svc_default.close()
            await svc_custom.close()

        self.assertEqual(captured, [None, "Custom Footer"])

    async def test_no_commercial_logo_and_custom_logo_forwarding(self):
        from PIL import Image
        from astrbot_plugin_maimai_b50.b50.magical.models import B50Data, Player
        from astrbot_plugin_maimai_b50.b50.magical.render import B50Renderer

        logo_asset = PLUGIN_ROOT / "b50" / "magical" / "assets" / "logo.png"
        self.assertFalse(logo_asset.exists())

        sample_data = B50Data(
            player=Player(username="tester", nickname="Tester", rating=15000),
            b35=[],
            b15=[],
        )
        img_default = B50Renderer(base_dir=str(PLUGIN_ROOT / "b50"), logo_path=None, logo_text="").render(sample_data)
        self.assertGreater(img_default.width, 0)
        img_custom = B50Renderer(base_dir=str(PLUGIN_ROOT / "b50"), logo_path=None, logo_text="MY CUSTOM B50").render(sample_data)
        self.assertGreater(img_custom.width, 0)

        player = MaiPlayer(name="Tester", rating=15000, b35=[], b15=[], username="tester")
        captured: list[tuple[str | None, str]] = []

        def fake_render(*args, **kwargs):
            captured.append((kwargs.get("logo_path"), kwargs.get("logo_text")))
            out = Path(args[3])
            out.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (10, 10)).save(out, "PNG")
            return out

        async def fake_fetch(**kwargs):
            return player

        async def fake_jackets(p):
            return {}

        svc = B50Service(
            OUT_DIR / "logo_forward",
            ServiceOptions(fetch_assets=False, magical_logo_image="/tmp/custom.png", magical_logo_text="MY LOGO"),
        )
        svc.fonts = FontSet(None, None)
        svc.fetch_maimai = fake_fetch
        svc._maimai_jackets = fake_jackets
        try:
            with patch("astrbot_plugin_maimai_b50.b50.service.render_maimai_magical", side_effect=fake_render):
                await svc.query_maimai(username="tester")
        finally:
            await svc.close()

        self.assertEqual(captured, [("/tmp/custom.png", "MY LOGO")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
