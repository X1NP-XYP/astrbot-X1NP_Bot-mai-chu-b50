"""机台扫码取分相关测试。

* 二维码解析；
* 启动真实的 mai-arcade-server 子进程，验证鉴权/健康检查/错误解析（不联网、
  不消耗二维码）；
* 用假的机台服务跑一遍 /更新、/b50、/解绑ID 的消息流程（绑定、引用回复、
  更新后的 B50 图）。
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))
if str(PLUGIN_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT.parent))

OUT_DIR = PLUGIN_ROOT / "tests" / "_out" / "arcade"
os.environ.setdefault("ASTRBOT_ROOT", str(OUT_DIR / "astrbot_root"))

from PIL import Image  # noqa: E402

from b50.arcade import ArcadeService, normalize_sgid  # noqa: E402
from b50.errors import B50Error  # noqa: E402

SGID = "SGWCMAID" + "170000000000" + "AB" * 32
SGID_OTHER = "SGWCMAID" + "170000000001" + "CD" * 32


class SgidTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(normalize_sgid(SGID), SGID)

    def test_embedded(self):
        self.assertEqual(normalize_sgid(f"更新 {SGID} 谢谢"), SGID)

    def test_invalid(self):
        self.assertIsNone(normalize_sgid("SGWCMAID123"))
        self.assertIsNone(normalize_sgid(""))
        self.assertIsNone(normalize_sgid("SGWCTAID" + "1" * 76))


class NormalizeResultTest(unittest.TestCase):
    def test_go_field_names(self):
        from b50.arcade import _normalize_result

        out = _normalize_result({"UserID": 12552597, "ScoreCount": 355, "Warnings": "w"})
        self.assertEqual(out["userId"], 12552597)
        self.assertEqual(out["scoreCount"], 355)
        self.assertEqual(out["warnings"], "w")
        # 已有的小写字段不被覆盖
        out = _normalize_result({"userId": 1, "UserID": 2})
        self.assertEqual(out["userId"], 1)


class ServerLifecycleTest(unittest.IsolatedAsyncioTestCase):
    """真实二进制的启动/健康检查/错误码解析；不访问游戏服务器。"""

    async def test_start_and_error(self):
        binary = PLUGIN_ROOT / "bin" / "mai-arcade-server.exe"
        if not binary.is_file():
            self.skipTest("未找到 mai-arcade-server.exe")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        service = ArcadeService(binary, OUT_DIR / "server", protocol_version="1.55", rate_burst=10)
        try:
            await service.ensure_running()
            self.assertTrue(service.running)
            self.assertGreater(service.stats()["port"], 0)
            with self.assertRaises(B50Error) as ctx:
                # 故意少一位十六进制：服务端在本地就判定格式错误，不会访问游戏服务器
                await service._post("verify", {"sgid": "SGWCMAID" + "0" * 12 + "A" * 63})
            self.assertIn("格式", ctx.exception.message)
        finally:
            await service.stop()
        self.assertFalse(service.running)


class FakeOAuth:
    configured = True
    client_id = "test-client"
    client_secret = "test-secret"
    def __init__(self) -> None:
        self.subject = None
        self.closed = False

    async def token_for_subject(self, subject: str, scope: str = "") -> str:
        self.subject = subject
        return "oauth-token"

    async def close(self) -> None:
        self.closed = True

    async def start_device(self, scope: str = "") -> dict:
        return {
            "device_code": "dev-code",
            "user_code": "ABCD-EFGH",
            "verification_uri": "https://auth.diving-fish.com/device",
            "verification_uri_complete": "https://auth.diving-fish.com/device?user_code=ABCD-EFGH",
            "interval": 1,
            "expires_in": 600,
        }

    async def poll_device(self, device_code: str, interval: int = 5, timeout: float = 600) -> dict:
        return {"access_token": "device-token"}

    async def identity_from_token(self, access_token: str) -> dict:
        return {"sub": "900001", "username": "test_user", "nickname": "TestPlayer"}


class FakeArcade:
    def __init__(self, user_id: int = 111) -> None:
        self.user_id = user_id
        self.verify_calls = 0
        self.sync_calls = 0
        self.last_credential = None
        self.sync_result = {"userId": user_id, "site": "divingfish", "scoreCount": 1234}

    async def verify(self, sgid: str) -> dict:
        self.verify_calls += 1
        return {"userId": self.user_id, "scoreCount": 1400, "withSyncStatus": 900}

    async def sync(self, sgid: str, credential: str) -> dict:
        self.sync_calls += 1
        self.last_credential = credential
        return dict(self.sync_result)

    async def stop(self) -> None:
        return None

    def stats(self) -> dict:
        return {"running": False, "port": 0, "binary": True, "version": "1.55"}


class FakeProvider:
    def __init__(self):
        self.last_prompt = ""
        self.last_system = ""

    async def text_chat(self, prompt=None, system_prompt=None, **kwargs):
        self.last_prompt = prompt or ""
        self.last_system = system_prompt or ""
        from types import SimpleNamespace

        return SimpleNamespace(completion_text="这波鸟加，糊得很有水平。")


class FakePersonaManager:
    async def resolve_selected_persona(self, **kwargs):
        return (None, {"prompt": "你是测试人格。"}, None, False)

    async def get_default_persona_v3(self, umo=None):
        return {"prompt": "你是测试人格。"}


class FakeConversationManager:
    async def get_curr_conversation_id(self, umo):
        return None

    async def get_conversation(self, *args, **kwargs):
        return None


class FakeContext:
    def __init__(self):
        self.persona_manager = FakePersonaManager()
        self.conversation_manager = FakeConversationManager()
        self.provider = FakeProvider()

    async def get_using_provider_async(self, umo=None):
        return self.provider


class FakeMessageObj:
    def __init__(self, message_id="123456"):
        self.message_id = message_id


class FakeEvent:
    def __init__(self, text, sender="100000001", private=False):
        self.text = text
        self.sender = sender
        self.private = private
        self.unified_msg_origin = "test:PrivateMessage:1" if private else "test:GroupMessage:1"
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
        return self.private

    def stop_event(self):
        self.stopped = True

    async def send(self, chain):
        self.sent.append(chain)


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (90, 80, 160)).save(buf, "PNG")
    return buf.getvalue()


class FlowTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        cls.png = OUT_DIR / "shot.png"
        cls.png.write_bytes(_png_bytes())

    def setUp(self):
        from astrbot_plugin_maimai_b50.main import MaimaiB50Plugin

        self.plugin = MaimaiB50Plugin(
            context=None,
            config={
                "divingfish_import_token": "fish-token",
                "cooldown_seconds": 0,
                "arcade_cooldown_seconds": 0,
                "arcade_enabled": True,
            },
        )
        self.fake_arcade = FakeArcade()
        self.plugin.arcade = self.fake_arcade
        self.plugin._arcade_allowed = {"100000001"}
        self.plugin._bindings.clear()
        self.plugin._save_bindings()

        async def fake_music_data(cache_path=None, ttl_seconds=86400):
            return [
                {
                    "id": "9001",
                    "title": "Catalog B35 Song",
                    "type": "SD",
                    "ds": [6.0, 9.0, 12.5, 14.7],
                    "level": ["6", "9", "12+", "14+"],
                    "basic_info": {"is_new": False, "genre": "舞萌"},
                },
                {
                    "id": "19002",
                    "title": "Catalog B15 Song",
                    "type": "DX",
                    "ds": [6.0, 9.0, 12.5, 14.6],
                    "level": ["6", "9", "12+", "14+"],
                    "basic_info": {"is_new": True, "genre": "舞萌"},
                },
            ]

        self.plugin.service.divingfish.fetch_music_data = fake_music_data

        async def fake_fetch(**kwargs):
            from b50.models import MaiPlayer, MaiScore

            self.fetch_kwargs = kwargs
            scores = [
                MaiScore(index, f"Song {index}", 3, "14+", 100.5, 2500, 320, "sss", ds=14.7)
                for index in range(1, 36)
            ]
            dx = [
                MaiScore(10000 + index, f"DX {index}", 3, "14+", 100.0, 2400, 310, "sss", ds=14.5, chart_type="DX")
                for index in range(1, 16)
            ]
            return MaiPlayer(name="测试舞萌", rating=16000, plate="牌子", additional_rating=10, b35=scores, b15=dx)

        async def fake_query(**kwargs):
            self.query_kwargs = kwargs
            return self.png

        self.plugin.service.fetch_maimai = fake_fetch
        self.plugin.service.query_maimai = fake_query

    async def asyncTearDown(self):
        await self.plugin.terminate()

    async def test_update_binds_without_image(self):
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        # 第一条：引用回复；第二条：更新结果
        self.assertEqual(len(event.sent), 2)
        first = event.sent[0]
        self.assertEqual([type(c).__name__ for c in first.chain], ["Reply", "Plain"])
        self.assertIn("二维码信息获取成功", first.chain[1].text)
        second = event.sent[1]
        self.assertIn("已更新", second.chain[0].text)
        self.assertEqual(len(second.chain), 1)  # 不出图
        self.assertEqual(self.plugin._binding("100000001").get("arcade_user_id"), 111)
        self.assertEqual(self.fake_arcade.sync_calls, 1)

    async def test_b50_after_update(self):
        event = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle(event, "maimai")
        self.assertEqual(len(event.sent), 2)
        self.assertIn("B50正在生成中", event.sent[0].chain[1].text)
        chain = event.sent[1]
        self.assertEqual([type(c).__name__ for c in chain.chain], ["Plain", "Image"])
        self.assertIn("本次 B50 分表更新时间", chain.chain[0].text)
        self.assertIn("北京时间", chain.chain[0].text)

    async def test_arcade_profile_stored_for_render(self):
        async def fake_verify(sgid):
            return {
                "userId": 111,
                "scoreCount": 1400,
                "profile": {
                    "userName": "机台名",
                    "iconId": 101,
                    "nameplateId": 102,
                    "frameId": 1,
                    "trophyId": 1,
                },
                "playCounts": {"1-3": 12},
            }

        self.fake_arcade.verify = fake_verify
        event = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=True)
        binding = self.plugin._binding("100000001")
        self.assertEqual(binding.get("arcade_profile", {}).get("iconId"), 101)
        self.assertEqual(binding.get("arcade_play_counts", {}).get("1-3"), 12)

    async def test_x1np_done_caption(self):
        from astrbot_plugin_maimai_b50.main import X1NP_DONE_TEXT

        event = FakeEvent("/x1np")
        await self.plugin._handle_arcade(
            event,
            SGID,
            with_b50=True,
            done_text=X1NP_DONE_TEXT,
            enforce_allowlist=False,
        )
        chain = event.sent[-1]
        self.assertEqual([type(c).__name__ for c in chain.chain], ["Plain", "Image"])
        caption = chain.chain[0].text
        self.assertIn(X1NP_DONE_TEXT, caption)
        self.assertIn("北京时间", caption)
        self.assertRegex(caption, r"\d{2}-\d{2} \d{2}:\d{2}:\d{2}")

    async def test_repeat_update_blocked_for_ten_minutes(self):
        first = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle_arcade(first, SGID, with_b50=True)
        self.assertIn("本次 B50 分表更新时间", first.sent[-1].chain[0].text)
        verify_before = self.fake_arcade.verify_calls

        second = FakeEvent(f"/更新 {SGID}")
        await self.plugin._handle_arcade(second, SGID, with_b50=False)
        self.assertEqual(second.sent[-1].chain[0].text, "请勿重复上传成绩，10分钟后再试")
        self.assertEqual(self.fake_arcade.verify_calls, verify_before)

    async def test_guard_expires_after_ten_minutes(self):
        import time

        self.plugin._set_binding("100000001", "last_arcade_success_at", time.time() - 601)
        self.plugin._set_binding("100000001", "last_arcade_success_user_id", 111)
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=False)
        self.assertIn("水鱼成绩已更新", event.sent[-1].chain[0].text)

    async def test_different_account_not_blocked(self):
        import time

        self.plugin._set_binding("100000001", "last_arcade_success_at", time.time())
        self.plugin._set_binding("100000001", "last_arcade_success_user_id", 999)
        self.plugin._set_binding("100000001", "arcade_user_id", 111)
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=False)
        self.assertIn("水鱼成绩已更新", event.sent[-1].chain[0].text)

    async def test_logout_status(self):
        event = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=True)
        logout = FakeEvent("/登出")
        await self.plugin.arcade_logout(logout)
        text = logout.sent[0].chain[0].text
        self.assertIn("自动登出", text)
        self.assertIn("上传保护", text)

    async def test_oauth_credential_used(self):
        self.plugin.oauth = FakeOAuth()
        self.plugin._set_bindings(
            "100000001",
            {"divingfish_oauth_sub": "900001", "divingfish_oauth_username": "test_user"},
        )
        event = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=True)
        self.assertEqual(self.fake_arcade.last_credential, "Bearer oauth-token")
        self.assertEqual(self.plugin.oauth.subject, "sub:900001")

    async def test_bind_oauth_command(self):
        self.plugin.oauth = FakeOAuth()
        event = FakeEvent("/绑定水鱼", private=True)
        await self.plugin.bind_fish_oauth(event)
        binding = self.plugin._binding("100000001")
        self.assertEqual(binding.get("divingfish_oauth_sub"), "900001")
        self.assertEqual(binding.get("divingfish_oauth_username"), "test_user")
        self.assertIn("授权成功", event.sent[-1].chain[0].text)

    async def test_unbind_oauth(self):
        self.plugin._set_bindings(
            "100000001",
            {"divingfish_oauth_sub": "900001", "divingfish_oauth_username": "test_user"},
        )
        event = FakeEvent("/解绑水鱼")
        await self.plugin.unbind_fish_oauth(event)
        self.assertFalse(self.plugin._binding("100000001").get("divingfish_oauth_sub"))

    async def test_toggle_review(self):
        event = FakeEvent("/b50锐评")
        await self.plugin.toggle_review(event)
        self.assertTrue(self.plugin._binding("100000001").get("b50_review_enabled"))
        self.assertIn("开启", event.sent[-1].chain[0].text)
        event2 = FakeEvent("/b50锐评 关")
        await self.plugin.toggle_review(event2)
        self.assertFalse(self.plugin._binding("100000001").get("b50_review_enabled"))
        self.assertIn("关闭", event2.sent[-1].chain[0].text)

    async def test_review_integration(self):
        self.plugin.context = FakeContext()
        self.plugin._set_binding("100000001", "b50_review_enabled", True)
        old = [
            {
                "song_id": 1, "level_index": 3, "level_label": "Master", "title": "Test Song",
                "level": "14", "ds": 14.5, "type": "DX", "achievements": 98.0,
                "dxScore": 900, "fc": "", "fs": "", "ra": 280,
            }
        ]
        new = [
            {
                "song_id": 1, "level_index": 3, "level_label": "Master", "title": "Test Song",
                "level": "14", "ds": 14.5, "type": "DX", "achievements": 99.5,
                "dxScore": 1100, "fc": "ap", "fs": "fs", "ra": 300,
            }
        ]
        calls = {"n": 0}

        async def fake_fetch(credential):
            calls["n"] += 1
            return old if calls["n"] == 1 else new

        self.plugin.service.divingfish.fetch_records = fake_fetch
        event = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=True)
        caption = event.sent[-1].chain[0].text
        self.assertIn("锐评：", caption)
        self.assertIn("鸟加", caption)
        self.assertEqual(calls["n"], 2)
        self.assertIn("Test Song", self.plugin.context.provider.last_prompt)
        self.assertIn("鸟加", self.plugin.context.provider.last_system)

    async def test_review_no_change_samples_b50(self):
        self.plugin.context = FakeContext()
        self.plugin._set_binding("100000001", "b50_review_enabled", True)

        async def fake_fetch(credential):
            return []

        self.plugin.service.divingfish.fetch_records = fake_fetch
        event = FakeEvent(f"/b50 {SGID}")
        await self.plugin._handle_arcade(event, SGID, with_b50=True)
        caption = event.sent[-1].chain[0].text
        self.assertIn("锐评：", caption)
        prompt = self.plugin.context.provider.last_prompt
        self.assertIn("没有分数变化", prompt)
        self.assertGreaterEqual(prompt.count("Lv."), 5)

    async def test_query_review_samples_b50(self):
        self.plugin.context = FakeContext()
        self.plugin._set_bindings(
            "100000001",
            {"divingfish": "test_user", "b50_review_enabled": True},
        )
        event = FakeEvent("/b50")
        await self.plugin._handle(event, "maimai")
        caption = event.sent[-1].chain[0].text
        self.assertIn("锐评：", caption)
        self.assertIn("当前 B50", self.plugin.context.provider.last_prompt)

    async def test_review_falls_back_when_primary_errors(self):
        class FailingProvider:
            provider_config = {"id": "primary-402"}

            async def text_chat(self, *, prompt: str, system_prompt: str):
                raise RuntimeError("Error code: 402")

        class FallbackContext(FakeContext):
            def __init__(self):
                super().__init__()
                self.fallback_provider = FakeProvider()
                self.fallback_provider.provider_config = {"id": "deepseek-chat"}
                self.provider = FailingProvider()

            def get_config(self, umo: str = ""):
                return {
                    "agent_runner": {
                        "config": {
                            "model": {
                                "fallback_provider_ids": ["deepseek-chat"],
                            }
                        }
                    }
                }

            def get_provider_by_id(self, provider_id: str):
                if provider_id == "deepseek-chat":
                    return self.fallback_provider
                return None

        ctx = FallbackContext()
        self.plugin.context = ctx
        self.plugin._set_bindings(
            "100000001",
            {"divingfish": "test_user", "b50_review_enabled": True},
        )
        event = FakeEvent("/b50")
        await self.plugin._handle(event, "maimai")
        caption = event.sent[-1].chain[0].text
        self.assertIn("锐评：这波鸟加，糊得很有水平。", caption)
        self.assertIn("当前 B50", ctx.fallback_provider.last_prompt)

    async def test_reply_send_failure_does_not_raise(self):
        class FailingEvent(FakeEvent):
            async def send(self, chain):
                raise RuntimeError("ApiNotAvailable")

        event = FailingEvent("/b50")
        await self.plugin._reply(event, "测试")
        await self.plugin._reply_quote(event, "测试")
        self.assertTrue(event.stopped)

    async def test_binding_mismatch_blocks_sync(self):
        self.plugin._set_binding("100000001", "arcade_user_id", 999)
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        self.assertEqual(self.fake_arcade.sync_calls, 0)
        self.assertIn("请使用与本人QQ账号绑定的账号", event.sent[-1].chain[0].text)

    async def test_unbind_id(self):
        self.plugin._set_binding("100000001", "arcade_user_id", 111)
        event = FakeEvent("/解绑ID")
        await self.plugin.text_unbind_id(event)
        self.assertIn("已解除", event.sent[0].chain[0].text)
        self.assertIsNone(self.plugin._binding("100000001").get("arcade_user_id"))

    async def test_allowed_qq_restriction(self):
        self.plugin._arcade_allowed = {"999999"}
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        self.assertIn("仅限", event.sent[0].chain[0].text)
        self.assertEqual(self.fake_arcade.verify_calls, 0)

    async def test_missing_fish_token(self):
        self.plugin._fish_token = ""
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        self.assertIn("Import-Token", event.sent[0].chain[0].text)

    # ---------------------------------------------------- 每用户 Import-Token

    def _mock_token_check(self, token="user-import-token", username="fishuser"):
        async def fake_check(value):
            self.checked_token = value
            return {"username": username, "nickname": "小鱼", "rating": 15000, "records": 1234}

        self.plugin.service.divingfish.check_import_token = fake_check

    async def test_bind_token_private(self):
        self._mock_token_check()
        event = FakeEvent("/绑定水鱼token user-import-token", private=True)
        await self.plugin.bind_fish_token(event)
        self.assertEqual(self.checked_token, "user-import-token")
        self.assertIn("已绑定水鱼 Import-Token", event.sent[0].chain[0].text)
        entry = self.plugin._binding("100000001")
        self.assertEqual(entry.get("divingfish_import_token"), "user-import-token")
        self.assertEqual(entry.get("divingfish_token_username"), "fishuser")
        self.assertEqual(entry.get("divingfish"), "fishuser")

    async def test_bind_token_rejected_in_group(self):
        event = FakeEvent("/绑定水鱼token user-import-token", private=False)
        await self.plugin.bind_fish_token(event)
        self.assertIn("私聊", event.sent[0].chain[0].text)
        self.assertIsNone(self.plugin._binding("100000001").get("divingfish_import_token"))

    async def test_update_uses_user_token(self):
        self.plugin._set_bindings(
            "100000001",
            {"divingfish_import_token": "user-import-token", "divingfish_token_username": "fishuser"},
        )
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        self.assertEqual(self.fake_arcade.last_credential, "user-import-token")
        self.assertEqual(self.fake_arcade.sync_calls, 1)

    async def test_update_falls_back_to_global_token(self):
        self.plugin._arcade_allowed = {"100000001"}
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        self.assertEqual(self.fake_arcade.last_credential, "fish-token")

    async def test_global_token_not_used_without_allowlist(self):
        # allowlist 为空：全局 token 不会被任何 QQ 使用，避免写进别人的账号
        self.plugin._arcade_allowed = set()
        event = FakeEvent(f"/更新 {SGID}")
        await self.plugin.text_update(event)
        self.assertEqual(self.fake_arcade.sync_calls, 0)
        self.assertIn("Import-Token", event.sent[0].chain[0].text)

    async def test_query_uses_token_username(self):
        self.plugin._set_bindings(
            "100000001",
            {"divingfish_import_token": "user-import-token", "divingfish_token_username": "fishuser"},
        )
        event = FakeEvent("/maib50")
        await self.plugin.maib50(event)
        self.assertEqual(self.query_kwargs.get("username"), "fishuser")
        self.assertIsNone(self.query_kwargs.get("qq"))

    async def test_unbind_token(self):
        self.plugin._set_bindings(
            "100000001",
            {"divingfish_import_token": "user-import-token", "divingfish_token_username": "fishuser"},
        )
        event = FakeEvent("/解绑水鱼token")
        await self.plugin.unbind_fish_token(event)
        self.assertIn("已删除", event.sent[0].chain[0].text)
        entry = self.plugin._binding("100000001")
        self.assertIsNone(entry.get("divingfish_import_token"))
        self.assertIsNone(entry.get("divingfish_token_username"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
