"""AstrBot 插件：舞萌 DX / 中二节奏 Best 50 查分图。

指令
----
* ``/maib50 [水鱼用户名|QQ]`` —— 水鱼查分器，舞萌 DX（Best 35 + Best 15）
* ``/chub50 [好友码|QQ]`` —— 落雪查分器，中二节奏（Best 30 + Selection 10 + New 20）
* 纯文本触发：``查查b``、``wmb50``、``b50``、``查查z``、``zeb50`` 等
* ``/更新 <SGWCMAID>`` —— 扫码取分并更新水鱼，只绑定账号、不出图
* ``/b50 <SGWCMAID>`` —— 扫码取分 → 更新水鱼 → 生成新的 B50 分表
* ``/解绑ID`` —— 解除 QQ 与舞萌机台账号的绑定
* ``/b50绑定 水鱼 <用户名>``、``/b50绑定 中二 <好友码>``
* ``/b50解绑``、``/b50状态``、``/b50帮助``
* ``/x1np`` —— 调用本地二维码桥接服务自动取码，更新水鱼并生成 B50（仅限已配置的管理员 QQ）

数据源固定为：舞萌 → 水鱼查分器，中二 → 落雪查分器。
机台扫码取分由 mai-arcade（https://github.com/xzadudu179/mai-arcade，MIT）提供。
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from astrbot.api import logger as astrbot_logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import At, Image, Plain, Reply
from astrbot.api.star import Context, Star, register

from .b50.arcade import ArcadeService, normalize_sgid
from .b50.divingfish_oauth import DivingFishOAuth
from .b50.errors import B50Error
from .b50.review import (
    REVIEW_DOMAIN_PROMPT,
    build_rating_recommendations,
    diff_records,
    format_b50_samples,
    format_changes,
    format_rating_recommendations,
)
from .b50.service import B50Service, ServiceOptions

PLUGIN_NAME = "astrbot_plugin_maimai_b50"
VERSION = "1.10.0"
LOGGER = logging.getLogger(PLUGIN_NAME)

# 未配置管理员 QQ 或无权限调用 /x1np 时的默认回复
X1NP_UNCONFIGURED = "尚未在插件配置中设置自动取码管理员 QQ（x1np_owner_qq），请先在控制台填写后再使用。"
X1NP_REFUSAL = (
    "该自动取码传分指令仅限管理员 QQ 调用；"
    "如需手动更新 B50，请使用 /b50 <SGWCMAID> 或 查查b <SGWCMAID>。"
)
X1NP_DONE_TEXT = "自动获取二维码并更新 B50 分表完成！"
DEFAULT_X1NP_CMD_DESC = (
    "调用本地二维码桥接服务自动获取玩家二维码 → 同步水鱼成绩 → 生成 B50 分表（仅限已配置的管理员 QQ 调用）"
)
DEFAULT_X1NP_TEST_CMD_DESC = (
    "调用本地二维码桥接服务验证取码链路并回显打码结果，不更新成绩（仅限已配置的管理员 QQ 调用）"
)


def mask_sgid(sgid: str) -> str:
    """只保留 SGWCMAID 与紧随其后的 12 位时间戳，其余打码。"""
    sgid = (sgid or "").strip()
    if len(sgid) <= 20:
        return sgid
    return f"{sgid[:20]}{'*' * (len(sgid) - 20)}"


DEFAULT_HELP_IMAGE_PATH = Path(__file__).resolve().parent / "docs" / "maimai-b50-guide.png"

HELP_TEXT_TEMPLATE = """舞萌 / 中二 Best50 查分

【舞萌 DX · 水鱼查分器】
  /maib50 [水鱼用户名|QQ号]
  也可以直接发：查查b、wmb50、b50

【中二节奏 · 落雪查分器】
  /chub50 [好友码|QQ号]
  也可以直接发：查查z、zeb50、中二b50

【扫码更新成绩（舞萌）】
  /更新 <SGWCMAID>   扫码取分并更新水鱼，只绑定账号、不出图
  /b50 <SGWCMAID>    扫码取分 → 更新水鱼 → 生成新的 B50 分表
  /解绑ID            解除 QQ 与舞萌机台账号的绑定
  /登出              查看机台会话/自动登出状态与上传保护
  二维码来自「舞萌|中二」服务号 → 玩家二维码，约 10 分钟有效；
  第一次使用会把机台账号绑定到你的 QQ，防止拿别人的二维码乱更新。
  成功更新后 10 分钟内会拒绝重复上传：请勿重复上传成绩，10分钟后再试

【绑定】
  /b50绑定 水鱼 <水鱼用户名>
  /b50绑定 中二 <好友码>
  /绑定水鱼                       私聊完成一次水鱼账号 OAuth 授权（推荐，不需要 token）
  /解绑水鱼                       解除水鱼 OAuth 授权
  /绑定水鱼token <Import-Token>   私聊机器人发送，绑定自己的水鱼导入 token（兜底）
  /解绑水鱼token                  删除自己的导入 token
  /b50解绑 [水鱼|中二|全部]
  /b50状态    查看密钥、机台服务与缓存状态
  /b50锐评 [开|关]  开关 B50 成绩锐评（有变化评变化，没变化随机抽 5 首）

【管理员自动取码传分（需配置本地桥接服务）】
  /x1np       {x1np_desc}
  /x1nptest   {x1np_test_desc}

不写参数时：优先用已绑定的账号，否则用发指令的 QQ 号去查。
群聊里用纯文本指令时不需要 @ 机器人；私聊直接发即可。"""

HELP_TEXT = HELP_TEXT_TEMPLATE.format(
    x1np_desc=DEFAULT_X1NP_CMD_DESC,
    x1np_test_desc=DEFAULT_X1NP_TEST_CMD_DESC,
)

# 纯文本触发（正则过滤器不受 wake_prefix 限制，群里不 @ 也能触发）
MAI_PATTERN = r"^(?:查查b|查b|查b50|wmb50|舞萌b50|b50)(?:\s+(?P<arg>.+))?$"
CHU_PATTERN = r"^(?:查查z|查z|zeb50|中二b50|chu50)(?:\s+(?P<arg>.+))?$"
UPDATE_PATTERN = r"^/?(?:更新|update)\s+(?P<arg>SGWCMAID\S+)$"
UNBIND_ID_PATTERN = r"^/?解绑\s*[Ii][Dd]$"

BEIJING = timezone(timedelta(hours=8))


def _now_cn() -> str:
    return datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def _data_root() -> Path:
    from astrbot.core.utils.astrbot_path import get_astrbot_data_path

    return Path(get_astrbot_data_path())


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if value is None:
        return default
    return bool(value)


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@register(
    PLUGIN_NAME,
    "x1np",
    "舞萌 DX / 中二节奏 Best50 查分图（水鱼 + 落雪）",
    VERSION,
)
class MaimaiB50Plugin(Star):
    def __init__(self, context: Context, config: dict | None = None) -> None:
        super().__init__(context, config)
        self.config: dict = config if isinstance(config, dict) else {}
        self.data_dir = _data_root() / "plugin_data" / PLUGIN_NAME
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.bindings_path = self.data_dir / "bindings.json"
        self._timeout = _as_float(self._get("request_timeout", 15), 15.0)
        self._cooldown = max(0, _as_int(self._get("cooldown_seconds", 15), 15))
        self._keep_files = max(4, _as_int(self._get("keep_render_files", 20), 20))
        self._plain_trigger = _as_bool(self._get("enable_plain_trigger", True), True)
        self._last_query: dict[str, float] = {}
        self._arcade_last: dict[str, float] = {}
        self._bindings: dict[str, dict] = self._load_bindings()

        self._fish_token = str(self._get("divingfish_import_token", "") or "").strip()
        self._arcade_enabled = _as_bool(self._get("arcade_enabled", True), True)
        self._arcade_cooldown = max(0, _as_int(self._get("arcade_cooldown_seconds", 180), 180))
        self._arcade_update_cooldown = max(
            0, _as_int(self._get("arcade_update_cooldown_seconds", 600), 600)
        )
        self._arcade_allowed = {
            item.strip()
            for item in str(self._get("arcade_allowed_qqs", "") or "").replace("，", ",").split(",")
            if item.strip()
        }

        # /x1np：本地二维码桥接服务（仅限配置的管理员 QQ）
        self._x1np_owner = str(self._get("x1np_owner_qq", "") or "").strip()
        self._x1np_bridge = str(self._get("x1np_bridge_url", "http://127.0.0.1:6197") or "").rstrip("/")
        self._x1np_timeout = max(10, _as_int(self._get("x1np_timeout_seconds", 180), 180))
        token_file = str(self._get("x1np_bridge_token_file", "") or "").strip()
        self._x1np_token_file = Path(token_file) if token_file else self.data_dir / "x1np_bridge_token"
        self._x1np_token_value = str(self._get("x1np_bridge_token", "") or "").strip()
        self._x1np_cmd_desc = str(self._get("x1np_cmd_desc", DEFAULT_X1NP_CMD_DESC) or DEFAULT_X1NP_CMD_DESC).strip()
        self._x1np_test_cmd_desc = str(
            self._get("x1np_test_cmd_desc", DEFAULT_X1NP_TEST_CMD_DESC) or DEFAULT_X1NP_TEST_CMD_DESC
        ).strip()
        self._x1np_refusal = str(self._get("x1np_refusal_text", X1NP_REFUSAL) or X1NP_REFUSAL).strip()
        self._x1np_done_text = str(self._get("x1np_done_text", X1NP_DONE_TEXT) or X1NP_DONE_TEXT).strip()
        help_img_cfg = str(self._get("help_image_path", "") or "").strip()
        self._help_image_path = Path(help_img_cfg).expanduser() if help_img_cfg else DEFAULT_HELP_IMAGE_PATH

        self.oauth = DivingFishOAuth(
            auth_base=str(self._get("divingfish_auth_base", "https://auth.diving-fish.com") or "https://auth.diving-fish.com"),
            client_id=str(self._get("divingfish_client_id", "") or ""),
            client_secret=str(self._get("divingfish_client_secret", "") or ""),
        )

        options = ServiceOptions(
            lxns_token=str(self._get("lxns_developer_token", "") or "").strip(),
            lxns_user_token=str(self._get("lxns_user_token", "") or "").strip(),
            lxns_user_token_qq=str(self._get("lxns_user_token_qq", "") or "").strip(),
            divingfish_base=str(self._get("divingfish_api_base", "https://www.diving-fish.com/api/maimaidxprober")),
            lxns_base=str(self._get("lxns_api_base", "https://maimai.lxns.net/api/v0")),
            lxns_assets_base=str(self._get("lxns_assets_base", "https://assets2.lxns.net")),
            divingfish_covers_base=str(self._get("divingfish_covers_base", "https://www.diving-fish.com/covers")),
            timeout=self._timeout,
            data_cache_seconds=_as_int(self._get("data_cache_seconds", 60), 60),
            font_main=str(self._get("font_main", "") or ""),
            font_num=str(self._get("font_num", "") or ""),
            background=str(self._get("background_image", "") or ""),
            show_song_id=_as_bool(self._get("show_song_id", False), False),
            fetch_assets=_as_bool(self._get("fetch_assets", True), True),
            magical_title=str(self._get("magical_title", "") or ""),
            magical_title_rarity=str(self._get("magical_title_rarity", "normal") or "normal"),
            magical_version_name=str(self._get("magical_version_name", "PRISM PLUS/2026") or "PRISM PLUS/2026"),
            magical_logo_image=str(self._get("magical_logo_image", "") or "").strip(),
            magical_logo_text=str(self._get("magical_logo_text", "") or "").strip(),
            magical_use_custom_footer=_as_bool(self._get("magical_use_custom_footer", False), False),
            magical_footer_text=str(
                self._get("magical_footer_text", "Generated By AstrBot B50") or "Generated By AstrBot B50"
            ),
        )
        self.service = B50Service(self.data_dir, options)

        bin_cfg = str(self._get("arcade_bin", "") or "").strip()
        if bin_cfg:
            bin_path = Path(bin_cfg).expanduser()
        else:
            bin_path = Path(__file__).resolve().parent / "bin" / (
                "mai-arcade-server.exe" if sys.platform == "win32" else "mai-arcade-server"
            )
        self.arcade = ArcadeService(
            bin_path,
            self.data_dir,
            protocol_version=str(self._get("arcade_protocol_version", "1.55") or "1.55"),
            op_timeout=_as_float(self._get("arcade_timeout_seconds", 240), 240.0),
            log_level=str(self._get("arcade_log_level", "info") or "info"),
            rate_burst=_as_int(self._get("arcade_rate_burst", 30), 30),
        )
        astrbot_logger.info(
            "[%s] 已加载：字体 %s，落雪开发者密钥 %s，个人密钥 %s，水鱼 Import-Token %s，机台服务 %s",
            PLUGIN_NAME,
            self.service.fonts.main_path or "默认",
            "已配置" if options.lxns_token else "未配置",
            "已配置" if options.lxns_user_token else "未配置",
            "已配置" if self._fish_token else "未配置",
            "可用" if bin_path.is_file() else f"缺少程序 {bin_path}",
        )
        astrbot_logger.info(
            "[%s] 水鱼 OAuth：%s（client_id %s）",
            PLUGIN_NAME,
            "已配置" if self.oauth.configured else "未配置",
            self.oauth.client_id or "-",
        )

    # ------------------------------------------------------------------ 配置

    def _get(self, key: str, default: Any = None) -> Any:
        if key in self.config:
            return self.config[key]
        return default

    async def terminate(self) -> None:
        try:
            await self.arcade.stop()
        except Exception as exc:  # 卸载时尽力而为
            astrbot_logger.warning("[%s] 关闭机台服务失败：%s", PLUGIN_NAME, exc)
        try:
            await self.oauth.close()
        except Exception:  # noqa: BLE001
            pass
        await self.service.close()

    # ------------------------------------------------------------------ 绑定

    def _load_bindings(self) -> dict[str, dict]:
        if not self.bindings_path.is_file():
            return {}
        try:
            data = json.loads(self.bindings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_bindings(self) -> None:
        try:
            tmp = self.bindings_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._bindings, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.bindings_path)
        except OSError as exc:
            astrbot_logger.warning("[%s] 保存绑定失败：%s", PLUGIN_NAME, exc)

    def _binding(self, qq: str) -> dict:
        return self._bindings.get(str(qq), {})

    def _set_binding(self, qq: str, key: str, value: Any) -> None:
        self._set_bindings(qq, {key: value})

    def _set_bindings(self, qq: str, updates: dict[str, Any]) -> None:
        entry = dict(self._bindings.get(str(qq), {}))
        for key, value in updates.items():
            if value in (None, ""):
                entry.pop(key, None)
            else:
                entry[key] = value
        if entry:
            self._bindings[str(qq)] = entry
        else:
            self._bindings.pop(str(qq), None)
        self._save_bindings()

    # ------------------------------------------------------------------ 工具

    @staticmethod
    def _extract_arg(event: AstrMessageEvent) -> str:
        text = (event.get_message_str() or "").strip()
        text = text.lstrip("/／").strip()
        parts = text.split(None, 1)
        return parts[1].strip() if len(parts) > 1 else ""

    @staticmethod
    def _mentioned_qq(event: AstrMessageEvent) -> str:
        try:
            for message in event.get_messages():
                if isinstance(message, At) and str(message.qq) not in {str(event.get_self_id()), "all"}:
                    return str(message.qq)
        except Exception:  # 不同平台适配器的消息段实现不完全一致
            pass
        return ""

    def _cooldown_left(self, event: AstrMessageEvent) -> int:
        if self._cooldown <= 0:
            return 0
        key = event.unified_msg_origin or str(event.get_sender_id())
        last = self._last_query.get(key, 0.0)
        left = int(self._cooldown - (time.time() - last))
        return left if left > 0 else 0

    def _mark_query(self, event: AstrMessageEvent) -> None:
        if self._cooldown > 0:
            key = event.unified_msg_origin or str(event.get_sender_id())
            self._last_query[key] = time.time()
            if len(self._last_query) > 512:
                cutoff = time.time() - 3600
                self._last_query = {k: v for k, v in self._last_query.items() if v > cutoff}

    async def _send_chain(self, event: AstrMessageEvent, chain: MessageChain) -> bool:
        """发送消息；QQ/OneBot 短暂断线时不要让插件整个 handler 崩掉。"""
        try:
            await event.send(chain)
            return True
        except Exception as exc:  # noqa: BLE001 - 平台断线/超时都可能抛出
            astrbot_logger.warning(
                "[%s] 发送消息失败（QQ/OneBot 可能断开）：%s",
                PLUGIN_NAME,
                exc,
            )
            return False

    async def _reply(self, event: AstrMessageEvent, text: str, image_path: Path | None = None) -> None:
        chain = MessageChain([Plain(text)])
        if image_path is not None:
            chain.chain.append(Image.fromFileSystem(str(image_path)))
        await self._send_chain(event, chain)
        event.stop_event()

    def _build_help_text(self) -> str:
        return HELP_TEXT_TEMPLATE.format(
            x1np_desc=self._x1np_cmd_desc,
            x1np_test_desc=self._x1np_test_cmd_desc,
        )

    async def _reply_help(self, event: AstrMessageEvent) -> None:
        """发送功能说明图片并 @ 指令发送人；图片缺失时回退文本。"""
        sender = str(event.get_sender_id() or "").strip()
        if self._help_image_path.is_file():
            chain = MessageChain()
            if sender:
                chain.chain.append(At(qq=sender))
            chain.chain.append(Image.fromFileSystem(str(self._help_image_path)))
            await self._send_chain(event, chain)
            event.stop_event()
            return
        await self._reply(event, self._build_help_text())

    async def _reply_quote(self, event: AstrMessageEvent, text: str) -> None:
        """引用用户刚发的那条消息再回复（二维码消息需要这样回执）。"""
        chain = MessageChain()
        message_id = None
        try:
            message_id = getattr(event.message_obj, "message_id", None)
        except Exception:
            message_id = None
        if message_id:
            chain.chain.append(Reply(id=str(message_id)))
        chain.chain.append(Plain(text))
        await self._send_chain(event, chain)
        event.stop_event()

    # ------------------------------------------------------------ 机台扫码取分

    def _arcade_cooldown_left(self, sender: str) -> int:
        if self._arcade_cooldown <= 0:
            return 0
        last = self._arcade_last.get(str(sender), 0.0)
        left = int(self._arcade_cooldown - (time.time() - last))
        return left if left > 0 else 0

    def _mark_arcade(self, sender: str) -> None:
        if self._arcade_cooldown <= 0:
            return
        self._arcade_last[str(sender)] = time.time()
        if len(self._arcade_last) > 256:
            cutoff = time.time() - 3600
            self._arcade_last = {k: v for k, v in self._arcade_last.items() if v > cutoff}

    def _update_guard_left(self, sender: str) -> int:
        """成功取分后的 10 分钟上传保护；返回剩余秒数。"""
        if self._arcade_update_cooldown <= 0:
            return 0
        binding = self._binding(sender)
        last_at = _as_float(binding.get("last_arcade_success_at"), 0.0)
        if last_at <= 0:
            return 0
        left = int(self._arcade_update_cooldown - (time.time() - last_at))
        if left <= 0:
            return 0
        last_uid = _as_int(binding.get("last_arcade_success_user_id"), 0)
        bound_uid = _as_int(binding.get("arcade_user_id"), 0)
        # 已经绑定到另一个账号时允许更新；没绑定时按“可能是同一个号”保守拦截。
        if bound_uid and last_uid and bound_uid != last_uid:
            return 0
        return left

    def _record_arcade_success(self, sender: str, user_id: int, username: str = "") -> None:
        self._set_binding(sender, "last_arcade_success_at", time.time())
        self._set_binding(sender, "last_arcade_success_user_id", int(user_id or 0))
        self._set_binding(sender, "last_arcade_success_username", str(username or ""))

    def _arcade_extras(self, sender: str) -> dict[str, Any]:
        binding = self._binding(sender)
        return {
            "profile": binding.get("arcade_profile") or {},
            "play_counts": binding.get("arcade_play_counts") or {},
        }

    async def _fetch_records_for_review(self, credential: str) -> list[dict] | None:
        try:
            return await self.service.divingfish.fetch_records(credential)
        except B50Error as exc:
            astrbot_logger.info("[%s] 读取变化成绩失败：%s", PLUGIN_NAME, exc.message)
            return None

    async def _current_persona(self, event: AstrMessageEvent) -> str:
        context = self.context
        if context is None:
            return ""
        manager = getattr(context, "persona_manager", None)
        if manager is None:
            return ""
        try:
            conversation = None
            conversations = getattr(context, "conversation_manager", None)
            if conversations is not None:
                conversation_id = await conversations.get_curr_conversation_id(event.unified_msg_origin)
                if conversation_id:
                    conversation = await conversations.get_conversation(
                        event.unified_msg_origin, conversation_id
                    )
            persona_id = getattr(conversation, "persona_id", None) if conversation is not None else None
            platform_name = event.get_platform_name() if hasattr(event, "get_platform_name") else ""
            persona_id, persona, _, _ = await manager.resolve_selected_persona(
                umo=event.unified_msg_origin,
                conversation_persona_id=persona_id,
                platform_name=platform_name or "",
                provider_settings=None,
            )
            if persona:
                return str(persona.get("prompt") or "")
            if persona_id and persona_id != "[%None]":
                try:
                    db_persona = await manager.get_persona(persona_id)
                    if db_persona and getattr(db_persona, "system_prompt", ""):
                        return str(db_persona.system_prompt)
                except Exception:  # noqa: BLE001
                    pass
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.debug("[%s] 解析当前人格失败：%s", PLUGIN_NAME, exc)
        try:
            persona = await manager.get_default_persona_v3(event.unified_msg_origin)
            if persona:
                return str(persona.get("prompt") or "")
        except Exception:  # noqa: BLE001
            pass
        return ""

    @staticmethod
    def _provider_id(provider: Any) -> str:
        cfg = getattr(provider, "provider_config", None)
        if isinstance(cfg, dict):
            return str(cfg.get("id") or "")
        return ""

    async def _resolve_review_providers(self, context: Any, umo: str) -> list[Any]:
        """返回主模型 + 配置中的备用聊天模型列表（去重且均支持 text_chat）。"""
        candidates: list[Any] = []
        seen_ids: set[str] = set()
        seen_objs: set[int] = set()

        def _append(provider: Any) -> None:
            if provider is None or not hasattr(provider, "text_chat"):
                return
            obj_id = id(provider)
            pid = self._provider_id(provider)
            if obj_id in seen_objs or (pid and pid in seen_ids):
                return
            seen_objs.add(obj_id)
            if pid:
                seen_ids.add(pid)
            candidates.append(provider)

        try:
            getter = getattr(context, "get_using_provider_async", None)
            if getter is not None:
                _append(await getter(umo))
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.info("[%s] 获取主 LLM Provider 失败：%s", PLUGIN_NAME, exc)

        fallback_ids: list[str] = []
        get_config = getattr(context, "get_config", None)
        if callable(get_config):
            try:
                cfg = get_config(umo=umo) or {}
                if isinstance(cfg, dict):
                    runner_cfg = (cfg.get("agent_runner") or {}).get("config") or {}
                    model_cfg = runner_cfg.get("model") or {}
                    ids = model_cfg.get("fallback_provider_ids") or []
                    if isinstance(ids, list):
                        fallback_ids.extend(str(x) for x in ids if x)
            except Exception as exc:  # noqa: BLE001
                astrbot_logger.debug("[%s] 读取备用模型配置失败：%s", PLUGIN_NAME, exc)

        get_by_id = getattr(context, "get_provider_by_id", None)
        if callable(get_by_id):
            for fid in fallback_ids:
                try:
                    _append(get_by_id(fid))
                except Exception as exc:  # noqa: BLE001
                    astrbot_logger.debug("[%s] 获取备用模型 %s 失败：%s", PLUGIN_NAME, fid, exc)

        return candidates

    async def _generate_review(
        self,
        event: AstrMessageEvent,
        player: Any,
        changes: list[dict],
        *,
        no_change: bool = True,
    ) -> str:
        context = self.context
        if context is None:
            return ""
        if changes:
            user_prompt = format_changes(changes, player.name, player.rating)
        else:
            scores = list(getattr(player, "b35", []) or []) + list(getattr(player, "b15", []) or [])
            if not scores:
                return ""
            samples = random.sample(scores, min(5, len(scores)))
            user_prompt = format_b50_samples(
                samples, player.name, player.rating, no_change=no_change
            )

        music_data: list[dict] = []
        service = getattr(self, "service", None)
        divingfish = getattr(service, "divingfish", None) if service is not None else None
        fetch_music = getattr(divingfish, "fetch_music_data", None) if divingfish is not None else None
        if callable(fetch_music):
            try:
                cache_path = (
                    self.data_dir / "cache" / "maimai_music_data.json"
                    if hasattr(self, "data_dir")
                    else None
                )
                music_data = await fetch_music(cache_path=cache_path)
            except Exception as exc:  # noqa: BLE001
                astrbot_logger.debug("[%s] 获取水鱼曲库用于吃分推荐失败：%s", PLUGIN_NAME, exc)
        rec = build_rating_recommendations(player, music_data)
        rec_block = format_rating_recommendations(rec)
        if rec_block:
            user_prompt = f"{user_prompt}\n{rec_block}"

        candidates = await self._resolve_review_providers(context, event.unified_msg_origin)
        if not candidates:
            return ""
        persona = await self._current_persona(event)
        system_prompt = (persona.strip() + "\n\n" if persona.strip() else "") + REVIEW_DOMAIN_PROMPT
        astrbot_logger.info(
            "[%s] 生成锐评：%s",
            PLUGIN_NAME,
            f"{len(changes)} 条变化" if changes else "当前 B50 随机 5 首",
        )
        text = ""
        last_error: str | None = None
        for idx, provider in enumerate(candidates):
            if idx > 0:
                astrbot_logger.warning(
                    "[%s] 锐评主模型不可用，切换备用模型：%s",
                    PLUGIN_NAME,
                    self._provider_id(provider) or f"candidate#{idx}",
                )
            try:
                response = await asyncio.wait_for(
                    provider.text_chat(prompt=user_prompt, system_prompt=system_prompt),
                    timeout=45,
                )
                candidate_text = str(getattr(response, "completion_text", "") or "").strip()
                if candidate_text:
                    text = candidate_text
                    break
                last_error = "模型返回空内容"
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
        if not text:
            astrbot_logger.info("[%s] 生成锐评失败：%s", PLUGIN_NAME, last_error or "未知错误")
            return ""
        text = text.strip().strip('"').strip("“”").strip()
        if text.startswith("锐评："):
            text = text[3:].strip()
        elif text.startswith("锐评:"):
            text = text[3:].strip()
        # 保留「吃分推荐：」分段，同时把每段内的多余空白压整洁
        if "吃分推荐：" in text:
            head, tail = text.split("吃分推荐：", 1)
            head_clean = " ".join(head.split())
            tail_clean = " ".join(tail.split())
            text = f"{head_clean}\n吃分推荐：{tail_clean}" if head_clean else f"吃分推荐：{tail_clean}"
        elif "吃分推荐:" in text:
            head, tail = text.split("吃分推荐:", 1)
            head_clean = " ".join(head.split())
            tail_clean = " ".join(tail.split())
            text = f"{head_clean}\n吃分推荐：{tail_clean}" if head_clean else f"吃分推荐：{tail_clean}"
        else:
            text = " ".join(text.split())
        astrbot_logger.info("[%s] 锐评生成成功：%s 字", PLUGIN_NAME, len(text))
        return text[:800]

    async def _handle_arcade(
        self,
        event: AstrMessageEvent,
        sgid: str,
        *,
        with_b50: bool,
        done_text: str | None = None,
        enforce_allowlist: bool = True,
    ) -> None:
        sender = str(event.get_sender_id())
        if not self._arcade_enabled:
            await self._reply(event, "机台扫码取分功能没有开启（arcade_enabled=false）。")
            return
        if enforce_allowlist and self._arcade_allowed and sender not in self._arcade_allowed:
            await self._reply(event, "扫码更新功能仅限指定 QQ 使用。")
            return
        if self._update_guard_left(sender):
            await self._reply(event, "请勿重复上传成绩，10分钟后再试")
            return

        binding = self._binding(sender)
        # 主逻辑：用户授权过水鱼 OAuth 就按 sub/username 换 5 分钟 Bearer 令牌；
        # 没授权时才回落到 Import-Token（旧用户/兜底）。
        credential = ""
        oauth_sub = str(binding.get("divingfish_oauth_sub") or "").strip()
        oauth_user = str(binding.get("divingfish_oauth_username") or "").strip()
        if self.oauth.configured and (oauth_sub or oauth_user):
            subject = f"sub:{oauth_sub}" if oauth_sub else f"username:{oauth_user}"
            try:
                token = await self.oauth.token_for_subject(subject)
                credential = f"Bearer {token}"
            except B50Error as exc:
                astrbot_logger.info("[%s] 水鱼 OAuth 换票失败：%s", PLUGIN_NAME, exc.message)
        if not credential:
            credential = str(binding.get("divingfish_import_token") or "").strip()
        if not credential and self._arcade_allowed and sender in self._arcade_allowed:
            credential = self._fish_token
        # /x1np 是管理员自动取码指令，允许直接使用全局 token
        if not credential and not enforce_allowlist and self._fish_token:
            credential = self._fish_token
        if not credential:
            if self.oauth.configured:
                await self._reply(
                    event,
                    "还没有水鱼授权，无法上传成绩。\n"
                    "请私聊机器人发送：/绑定水鱼 完成一次水鱼账号授权（之后不需要再提供 Import-Token）。",
                )
            else:
                await self._reply(
                    event,
                    "还没有可用的水鱼 Import-Token，无法更新成绩。\n"
                    "请私聊机器人发送：/绑定水鱼token <Import-Token>\n"
                    "（水鱼查分器 →「编辑个人资料」→ 生成 Import-Token）",
                )
            return

        left = self._arcade_cooldown_left(sender)
        if left > 0:
            await self._reply(event, f"更新太频繁啦，{left} 秒后再试。")
            return

        # 出图要用水鱼数据：先确认能查到该用户的水鱼账号，避免白白消耗一张二维码
        if with_b50 and not (binding.get("divingfish") or binding.get("divingfish_token_username")):
            try:
                await self.service.fetch_maimai(qq=sender)
            except B50Error as exc:
                await self._reply(
                    event,
                    "生成 B50 需要能查到你的水鱼账号：请先 /b50绑定 水鱼 <你的水鱼用户名>，"
                    "或私聊 /绑定水鱼token <Import-Token>。\n"
                    + exc.user_text(),
                )
                return

        ack = (
            "二维码信息获取成功！B50正在生成中"
            if with_b50
            else "二维码信息获取成功！请前往公众号获取一个新的二维码，以防不必要的意外发生"
        )
        await self._reply_quote(event, ack)

        try:
            info = await self.arcade.verify(sgid)
        except B50Error as exc:
            await self._reply(event, exc.user_text())
            return
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.error("[%s] 机台校验异常：%s\n%s", PLUGIN_NAME, exc, traceback.format_exc())
            await self._reply(event, "读取机台账号时出错，请稍后再试。")
            return

        user_id = _as_int(info.get("userId"), 0)
        if user_id <= 0:
            await self._reply(event, "没有从机台读到账号信息，请重新获取二维码后再试。")
            return

        bound = _as_int(self._binding(sender).get("arcade_user_id"), 0)
        if bound and bound != user_id:
            await self._reply(event, "请使用与本人QQ账号绑定的账号，如需解绑请输入/解绑ID")
            return

        profile = info.get("profile") or info.get("Profile") or {}
        play_counts = info.get("playCounts") or info.get("PlayCounts") or {}
        extra_updates: dict[str, Any] = {}
        if isinstance(profile, dict) and profile:
            extra_updates["arcade_profile"] = profile
        if isinstance(play_counts, dict) and play_counts:
            extra_updates["arcade_play_counts"] = play_counts
        if extra_updates:
            self._set_bindings(sender, extra_updates)

        review_enabled = _as_bool(binding.get("b50_review_enabled"), False) and with_b50
        old_records: list[dict] | None = None
        if review_enabled:
            old_records = await self._fetch_records_for_review(credential)

        self._mark_arcade(sender)
        try:
            result = await self.arcade.sync(sgid, credential)
        except B50Error as exc:
            await self._reply(event, exc.user_text())
            return
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.error("[%s] 机台同步异常：%s\n%s", PLUGIN_NAME, exc, traceback.format_exc())
            await self._reply(event, "更新水鱼成绩时出错，请稍后再试。")
            return

        user_id = _as_int(result.get("userId"), user_id)
        self._set_binding(sender, "arcade_user_id", user_id)
        self._set_binding(sender, "arcade_bound_at", _now_cn())
        score_count = _as_int(result.get("scoreCount"), 0)
        warnings = result.get("warnings")
        binding = self._binding(sender)
        display_user = str(binding.get("divingfish_token_username") or binding.get("divingfish") or "")
        self._record_arcade_success(sender, user_id, display_user)

        changes: list[dict] = []
        changes_known = False
        if review_enabled:
            new_records = await self._fetch_records_for_review(credential)
            if old_records is not None and new_records is not None:
                changes_known = True
                try:
                    changes = diff_records(old_records, new_records)
                except Exception as exc:  # noqa: BLE001
                    astrbot_logger.info("[%s] 计算成绩变化失败：%s", PLUGIN_NAME, exc)
                    changes = []

        if not with_b50:
            text = (
                f"水鱼成绩已更新：{score_count} 条（机台账号 ID {user_id}）。\n"
                "本次只更新成绩、不生成 B50；需要出图请用 /b50 <新二维码>。"
            )
            if warnings:
                text += f"\n提示：{warnings}"
            await self._reply(event, text)
            return

        stamp = _now_cn()
        binding = self._binding(sender)
        token_username = str(binding.get("divingfish_token_username") or "").strip()
        if token_username or binding.get("divingfish"):
            username, qq = token_username or str(binding["divingfish"]), None
        else:
            username, qq = None, sender
        try:
            self.service.invalidate_maimai(username=username, qq=qq)
            player = await self.service.fetch_maimai(username=username, qq=qq)
            path = await self.service.query_maimai(
                username=username,
                qq=qq,
                tag=sender,
                updated_at=stamp,
                extras=self._arcade_extras(sender),
            )
        except B50Error as exc:
            await self._reply(
                event,
                f"成绩已更新（{score_count} 条），但读取水鱼 B50 失败：\n{exc.user_text()}",
            )
            return

        self.service.prune(self._keep_files)
        short_stamp = stamp[5:]  # MM-DD HH:MM:SS
        if done_text:
            caption = f"{done_text}\n本次 B50 分表更新时间：{short_stamp}（北京时间）"
        else:
            caption = (
                f"舞萌 DX · {player.name} · DX Rating {player.rating}（水鱼查分器）\n"
                f"本次 B50 分表更新时间：{stamp}（北京时间）"
            )
        if warnings:
            caption += f"\n提示：{warnings}"
        if review_enabled:
            review = await self._generate_review(
                event, player, changes, no_change=changes_known
            )
            if review:
                caption += f"\n\n锐评：{review}"
        await self._reply(event, caption, path)

    async def _unbind_arcade(self, event: AstrMessageEvent) -> None:
        sender = str(event.get_sender_id())
        if not self._binding(sender).get("arcade_user_id"):
            await self._reply(event, "你还没有绑定舞萌机台账号。")
            return
        self._set_binding(sender, "arcade_user_id", None)
        self._set_binding(sender, "arcade_bound_at", None)
        self._set_bindings(sender, {"arcade_profile": None, "arcade_play_counts": None})
        await self._reply(event, "已解除舞萌账号与你的 QQ 的绑定，现在可以绑定新的账号了。")

    # ------------------------------------------------------------ /x1np 桥接

    def _bridge_token(self) -> str:
        if self._x1np_token_value:
            return self._x1np_token_value
        try:
            if self._x1np_token_file.is_file():
                return self._x1np_token_file.read_text(encoding="utf-8").strip()
        except OSError:
            pass
        return ""

    async def _fetch_x1np_sgid(self) -> str:
        token = self._bridge_token()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        url = f"{self._x1np_bridge}/qr"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self._x1np_timeout, connect=5.0)) as client:
                resp = await client.post(url, json={"source": "astrbot"}, headers=headers)
        except httpx.TimeoutException as exc:
            raise B50Error(
                "等待二维码桥接服务超时。",
                "请确认本地二维码桥接服务仍在运行，或稍后再试。",
            ) from exc
        except httpx.HTTPError as exc:
            raise B50Error(
                "连接二维码桥接服务失败。",
                "请确认本地二维码桥接服务已安装并启动，且 x1np_bridge_url 配置正确。",
            ) from exc

        if resp.status_code == 401:
            raise B50Error("二维码桥接服务鉴权失败。", "检查 x1np_bridge_token 或令牌文件是否与桥接服务一致。")
        if resp.status_code != 200:
            raise B50Error(f"二维码桥接服务返回 HTTP {resp.status_code}。", "稍后再试，或查看桥接服务日志。")

        try:
            data = resp.json()
        except ValueError as exc:
            raise B50Error("二维码桥接服务返回的内容不是 JSON。") from exc
        if not isinstance(data, dict) or not data.get("ok"):
            raise B50Error(str(data.get("error") if isinstance(data, dict) else "") or "获取二维码失败。")

        sgid = normalize_sgid(str(data.get("sgid") or ""))
        if not sgid:
            raise B50Error(
                "桥接服务返回的二维码内容不合法。",
                "确认微信里拿到的是 SGWCMAID 开头的完整二维码。",
            )
        return sgid

    async def _handle(self, event: AstrMessageEvent, game: str) -> None:
        arg = self._extract_arg(event)
        if arg in {"帮助", "help", "?", "？"}:
            await self._reply_help(event)
            return

        if game == "maimai":
            sgid = normalize_sgid(arg) or normalize_sgid(event.get_message_str())
            if sgid:
                await self._handle_arcade(event, sgid, with_b50=True)
                return

        left = self._cooldown_left(event)
        if left > 0:
            await self._reply(event, f"查询太频繁啦，{left} 秒后再试。")
            return

        sender = str(event.get_sender_id())
        binding = self._binding(sender)
        mention = self._mentioned_qq(event)
        if mention and not arg:
            arg = mention

        try:
            if game == "maimai":
                token_username = str(binding.get("divingfish_token_username") or "").strip()
                if arg:
                    if arg.isdigit() and len(arg) <= 12:
                        username, qq = None, arg
                    else:
                        username, qq = arg, None
                elif token_username or binding.get("divingfish"):
                    username, qq = token_username or str(binding["divingfish"]), None
                else:
                    username, qq = None, sender
                self._mark_query(event)
                path = await self.service.query_maimai(
                    username=username,
                    qq=qq,
                    tag=sender,
                    extras=self._arcade_extras(sender),
                )
                player = await self.service.fetch_maimai(username=username, qq=qq)
                caption = f"舞萌 DX · {player.name} · DX Rating {player.rating}（水鱼查分器）"
            else:
                friend_code: int | None = None
                qq: str | None = None
                if arg:
                    if arg.isdigit() and len(arg) >= 12:
                        friend_code = int(arg)
                    elif arg.isdigit():
                        qq = arg
                    else:
                        await self._reply(event, "中二节奏只支持好友码或已绑定的 QQ 号，例如：/chub50 888888888888888")
                        return
                elif binding.get("chunithm"):
                    friend_code = int(binding["chunithm"])
                else:
                    qq = sender
                self._mark_query(event)
                path = await self.service.query_chunithm(qq=qq, friend_code=friend_code, tag=sender)
                player = await self.service.fetch_chunithm(qq=qq, friend_code=friend_code)
                caption = f"中二节奏 · {player.name} · Rating {player.total_rating:.2f}（落雪查分器）"
        except B50Error as exc:
            astrbot_logger.info("[%s] 查询失败：%s", PLUGIN_NAME, exc.message)
            await self._reply(event, exc.user_text())
            return
        except Exception as exc:  # noqa: BLE001 - 兜底，避免把异常抛给 AstrBot 变成报错消息
            astrbot_logger.error("[%s] 查询异常：%s\n%s", PLUGIN_NAME, exc, traceback.format_exc())
            await self._reply(event, f"查询出错了：{exc.__class__.__name__}。请稍后再试，或查看 AstrBot 日志。")
            return

        self.service.prune(self._keep_files)
        if game == "maimai" and _as_bool(binding.get("b50_review_enabled"), False):
            review = await self._generate_review(event, player, [], no_change=True)
            if review:
                caption += f"\n\n锐评：{review}"
        await self._reply(event, caption, path)

    # ---------------------------------------------------------------- commands

    @filter.command("maib50")
    async def maib50(self, event: AstrMessageEvent):
        """舞萌 DX Best 50（水鱼查分器）"""
        await self._handle(event, "maimai")

    @filter.command("chub50")
    async def chub50(self, event: AstrMessageEvent):
        """中二节奏 Best 50（落雪查分器）"""
        await self._handle(event, "chunithm")

    @filter.command("b50绑定", alias={"b50bind"})
    async def bind(self, event: AstrMessageEvent):
        arg = self._extract_arg(event)
        sender = str(event.get_sender_id())
        if not arg:
            entry = self._binding(sender)
            token_state = (
                f"已绑定（{entry.get('divingfish_token_username') or '未知账号'}）"
                if entry.get("divingfish_import_token")
                else "未绑定"
            )
            oauth_state = (
                f"已授权（{entry.get('divingfish_oauth_username') or '未知账号'}）"
                if entry.get("divingfish_oauth_sub") or entry.get("divingfish_oauth_username")
                else "未授权"
            )
            await self._reply(
                event,
                "当前绑定：\n"
                f"  水鱼：{entry.get('divingfish') or '未绑定'}\n"
                f"  水鱼 OAuth：{oauth_state}\n"
                f"  水鱼 Import-Token：{token_state}\n"
                f"  中二：{entry.get('chunithm') or '未绑定'}\n"
                "绑定方式：/b50绑定 水鱼 <用户名>、/b50绑定 中二 <好友码>；"
                "Import-Token 请私聊 /绑定水鱼token <token>",
            )
            return

        parts = arg.replace("：", " ").split(None, 1)
        target = parts[0].lower()
        value = parts[1].strip() if len(parts) > 1 else ""
        if not value:
            await self._reply(event, "用法：/b50绑定 水鱼 <水鱼用户名> 或 /b50绑定 中二 <好友码>")
            return

        if target in {"水鱼", "df", "divingfish", "舞萌", "maimai"}:
            self._set_binding(sender, "divingfish", value)
            await self._reply(event, f"已绑定水鱼查分器账号：{value}\n之后直接发 /maib50 就会查这个账号。")
        elif target in {"中二", "chu", "chunithm", "落雪", "lxns"}:
            if not value.isdigit():
                await self._reply(event, "中二节奏的好友码应该是纯数字，例如 888888888888888。")
                return
            self._set_binding(sender, "chunithm", int(value))
            await self._reply(event, f"已绑定中二节奏好友码：{value}\n之后直接发 /chub50 就会查这个账号。")
        else:
            await self._reply(event, "第一个参数只能是「水鱼」或「中二」。")

    @filter.command("绑定水鱼", alias={"水鱼授权", "水鱼登录"})
    async def bind_fish_oauth(self, event: AstrMessageEvent):
        """私聊完成一次水鱼账号 OAuth 设备授权，之后上传不再需要 Import-Token。"""
        sender = str(event.get_sender_id())
        if not event.is_private_chat():
            await self._reply(event, "水鱼账号授权请私聊机器人发送：/绑定水鱼")
            return
        if not self.oauth.configured:
            await self._reply(event, "水鱼 OAuth 没有配置，请联系管理员填写 client_id / client_secret。")
            return

        try:
            info = await self.oauth.start_device()
        except B50Error as exc:
            await self._reply(event, f"启动水鱼授权失败：\n{exc.user_text()}")
            return
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.error("[%s] 启动水鱼 OAuth 异常：%s\n%s", PLUGIN_NAME, exc, traceback.format_exc())
            await self._reply(event, "启动水鱼授权时出错，请稍后再试。")
            return

        uri = info.get("verification_uri_complete") or info.get("verification_uri")
        code = info.get("user_code") or ""
        await event.send(
            MessageChain(
                [
                    Plain(
                        f"请打开下面的链接完成水鱼账号授权：\n{uri}\n"
                        f"如果页面要求输入代码：{code}\n"
                        "授权后机器人会自动继续，10 分钟内有效。"
                    )
                ]
            )
        )

        try:
            token = await self.oauth.poll_device(
                str(info["device_code"]),
                int(info.get("interval") or 5),
                float(info.get("expires_in") or 600),
            )
            identity = await self.oauth.identity_from_token(str(token["access_token"]))
        except B50Error as exc:
            await self._reply(event, f"水鱼授权失败：\n{exc.user_text()}")
            return
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.error("[%s] 水鱼 OAuth 授权异常：%s\n%s", PLUGIN_NAME, exc, traceback.format_exc())
            await self._reply(event, "水鱼授权时出错，请稍后再试。")
            return

        username = str(identity.get("username") or "").strip()
        sub = str(identity.get("sub") or "").strip()
        nickname = str(identity.get("nickname") or "").strip()
        self._set_bindings(
            sender,
            {
                "divingfish_oauth_sub": sub or None,
                "divingfish_oauth_username": username or None,
                "divingfish_oauth_nickname": nickname or None,
                "divingfish_oauth_bound_at": _now_cn(),
            },
        )
        if not self._binding(sender).get("divingfish") and username:
            self._set_binding(sender, "divingfish", username)
        nickname_text = f"（{nickname}）" if nickname and nickname != username else ""
        await self._reply(
            event,
            f"水鱼 OAuth 授权成功。\n"
            f"账号：{username or '未知'}{nickname_text}\n"
            f"sub：{sub or '未知'}\n"
            "之后 /更新、/b50 <二维码>、/x1np 会直接用 OAuth 上传，不再需要 Import-Token。",
        )

    @filter.command("解绑水鱼", alias={"水鱼解绑", "解除水鱼授权"})
    async def unbind_fish_oauth(self, event: AstrMessageEvent):
        sender = str(event.get_sender_id())
        entry = self._binding(sender)
        if not (entry.get("divingfish_oauth_sub") or entry.get("divingfish_oauth_username")):
            await self._reply(event, "你还没有绑定水鱼 OAuth。")
            return
        self._set_bindings(
            sender,
            {
                "divingfish_oauth_sub": None,
                "divingfish_oauth_username": None,
                "divingfish_oauth_nickname": None,
                "divingfish_oauth_bound_at": None,
            },
        )
        await self._reply(
            event,
            "已解除水鱼 OAuth 授权。\n"
            "如果之前还绑定过 Import-Token，它会继续作为兜底；否则请重新 /绑定水鱼。",
        )

    @filter.command("绑定水鱼token", alias={"水鱼token", "导入token", "绑定token"})
    async def bind_fish_token(self, event: AstrMessageEvent):
        """私聊绑定自己的水鱼 Import-Token，用于扫码更新成绩。"""
        sender = str(event.get_sender_id())
        if not event.is_private_chat():
            await self._reply(
                event,
                "Import-Token 是账号密钥，请私聊机器人发送：/绑定水鱼token <Import-Token>\n"
                "在群里发会被其他人看到。",
            )
            return

        arg = self._extract_arg(event).strip().strip("\"'")
        if not arg:
            entry = self._binding(sender)
            if entry.get("divingfish_import_token"):
                await self._reply(
                    event,
                    f"已绑定水鱼 Import-Token（账号：{entry.get('divingfish_token_username') or '未知'}，"
                    f"绑定时间：{entry.get('divingfish_token_set_at') or '未知'}）。\n"
                    "更换：/绑定水鱼token <新token>；删除：/解绑水鱼token",
                )
            else:
                await self._reply(
                    event,
                    "用法：/绑定水鱼token <Import-Token>\n"
                    "水鱼查分器 →「编辑个人资料」→ 生成 Import-Token。请私聊发送，群里发会被别人看到。",
                )
            return

        if len(arg) < 8:
            await self._reply(event, "这个 token 看起来太短了，请确认复制完整。")
            return

        try:
            info = await self.service.divingfish.check_import_token(arg)
        except B50Error as exc:
            await self._reply(event, exc.user_text())
            return
        except Exception as exc:  # noqa: BLE001
            astrbot_logger.error("[%s] 校验 Import-Token 异常：%s\n%s", PLUGIN_NAME, exc, traceback.format_exc())
            await self._reply(event, "校验 Import-Token 时出错，请稍后再试。")
            return

        self._set_bindings(
            sender,
            {
                "divingfish_import_token": arg,
                "divingfish_token_username": info["username"],
                "divingfish_token_nickname": info.get("nickname") or "",
                "divingfish_token_set_at": _now_cn(),
            },
        )
        # 没有单独绑定水鱼用户名时，用 token 所属账号作为查询账号，出图更方便
        if not self._binding(sender).get("divingfish"):
            self._set_binding(sender, "divingfish", info["username"])

        nickname = f"（{info['nickname']}）" if info.get("nickname") else ""
        await self._reply(
            event,
            f"已绑定水鱼 Import-Token。\n"
            f"账号：{info['username']}{nickname}\n"
            f"现有成绩：{info['records']} 条\n"
            "之后 /更新、/b50 <二维码> 会写进这个账号，其他群友互不影响。",
        )

    @filter.command("解绑水鱼token", alias={"删除水鱼token", "解绑token"})
    async def unbind_fish_token(self, event: AstrMessageEvent):
        sender = str(event.get_sender_id())
        if not self._binding(sender).get("divingfish_import_token"):
            await self._reply(event, "你还没有绑定水鱼 Import-Token。")
            return
        self._set_bindings(
            sender,
            {
                "divingfish_import_token": None,
                "divingfish_token_username": None,
                "divingfish_token_nickname": None,
                "divingfish_token_set_at": None,
            },
        )
        await self._reply(event, "已删除你的水鱼 Import-Token；扫码更新不会再写这个账号。")

    @filter.command("b50解绑", alias={"b50unbind"})
    async def unbind(self, event: AstrMessageEvent):
        arg = self._extract_arg(event).lower()
        sender = str(event.get_sender_id())
        if arg in {"水鱼", "df", "divingfish", "舞萌", "maimai"}:
            self._set_binding(sender, "divingfish", None)
            await self._reply(event, "已解绑水鱼账号。")
        elif arg in {"中二", "chu", "chunithm", "落雪", "lxns"}:
            self._set_binding(sender, "chunithm", None)
            await self._reply(event, "已解绑中二好友码。")
        else:
            self._bindings.pop(sender, None)
            self._save_bindings()
            await self._reply(event, "已解绑全部账号。")

    @filter.command("b50帮助", alias={"b50help", "查分帮助"})
    async def help_command(self, event: AstrMessageEvent):
        await self._reply_help(event)

    @filter.command("b50锐评", alias={"锐评", "b50review"})
    async def toggle_review(self, event: AstrMessageEvent):
        """开关 B50 锐评：开启后 /b50、/x1np 会把本次变化的成绩交给 LLM 锐评。"""
        sender = str(event.get_sender_id())
        arg = self._extract_arg(event).strip().lower()
        current = _as_bool(self._binding(sender).get("b50_review_enabled"), False)
        if arg in {"开", "开启", "启用", "on", "true", "1"}:
            enabled = True
        elif arg in {"关", "关闭", "停用", "off", "false", "0"}:
            enabled = False
        elif arg:
            await self._reply(event, "用法：/b50锐评 或 /b50锐评 开|关")
            return
        else:
            enabled = not current
        self._set_binding(sender, "b50_review_enabled", enabled)
        state = "开启" if enabled else "关闭"
        extra = (
            "\n之后每次 /b50、/x1np 生成 B50 时，会结合本次成绩与当前 DX Rating，"
            "用当前人格生成简短锐评与吃分推荐，和分表一起发出。"
            if enabled
            else "\n之后的 B50 只发分表，不再调用模型生成锐评与吃分推荐。"
        )
        await self._reply(event, f"B50 锐评已{state}。{extra}")

    @filter.command("b50状态", alias={"b50status"})
    async def status(self, event: AstrMessageEvent):
        stats = self.service.stats()
        assets = stats["assets"]
        arcade = self.arcade.stats()
        entry = self._binding(str(event.get_sender_id()))
        my_token = (
            f"已绑定（{entry.get('divingfish_token_username') or '未知账号'}）"
            if entry.get("divingfish_import_token")
            else "未绑定"
        )
        my_oauth = (
            f"已授权（{entry.get('divingfish_oauth_username') or '未知账号'} / sub {entry.get('divingfish_oauth_sub') or '-'}）"
            if entry.get("divingfish_oauth_sub") or entry.get("divingfish_oauth_username")
            else "未授权"
        )
        text = (
            "查分插件状态：\n"
            f"  落雪开发者密钥：{'已配置' if stats['lxns_token'] else '未配置（中二节奏不可用）'}\n"
            f"  全局水鱼 Import-Token：{'已配置' if self._fish_token else '未配置'}\n"
            f"  我的水鱼 OAuth：{my_oauth}\n"
            f"  我的水鱼 Import-Token：{my_token}\n"
            f"  B50 锐评：{'开启' if _as_bool(entry.get('b50_review_enabled'), False) else '关闭'}\n"
            f"  机台服务：{'运行中' if arcade['running'] else '未启动'}"
            f"（程序{'存在' if arcade['binary'] else '缺失'}，协议 {arcade['version']}）\n"
            f"  我的舞萌机台绑定：{entry.get('arcade_user_id') or '未绑定'}\n"
            f"  曲绘缓存：{assets['files']} 张 / {assets['mb']} MB\n"
            f"  本次运行生成的图片：{stats['render_files']} 张\n"
            f"  数据缓存：{stats['cache_entries']} 条\n"
            f"  纯文本触发：{'开启' if self._plain_trigger else '关闭'}\n"
            f"  查询冷却：{self._cooldown} 秒 · 扫码更新冷却：{self._arcade_cooldown} 秒"
        )
        await self._reply(event, text)

    # ------------------------------------------------------------ 纯文本触发

    @filter.regex(MAI_PATTERN)
    async def text_maimai(self, event: AstrMessageEvent):
        if not self._plain_trigger:
            return
        await self._handle(event, "maimai")

    @filter.regex(CHU_PATTERN)
    async def text_chunithm(self, event: AstrMessageEvent):
        if not self._plain_trigger:
            return
        await self._handle(event, "chunithm")

    @filter.regex(UPDATE_PATTERN)
    async def text_update(self, event: AstrMessageEvent):
        """``/更新 <SGWCMAID>`` 或纯文本「更新 <SGWCMAID>」：只绑定并更新成绩。"""
        if not self._plain_trigger:
            return
        text = event.get_message_str() or ""
        sgid = normalize_sgid(text)
        if not sgid:
            await self._reply(event, "没有识别到二维码字符串。用法：/更新 SGWCMAID...（完整 84 个字符）")
            return
        await self._handle_arcade(event, sgid, with_b50=False)

    @filter.regex(UNBIND_ID_PATTERN)
    async def text_unbind_id(self, event: AstrMessageEvent):
        """``/解绑ID``：解除 QQ 与舞萌机台账号的绑定。"""
        if not self._plain_trigger:
            return
        await self._unbind_arcade(event)

    # ---------------------------------------------------------------- 预留接口

    @filter.command("x1nptest")
    async def x1nptest(self, event: AstrMessageEvent):
        """/x1nptest：校验管理员 QQ 权限后请求本地二维码桥接服务并回显打码结果，不更新成绩。"""
        sender = str(event.get_sender_id())
        if not self._x1np_owner:
            await self._reply(event, X1NP_UNCONFIGURED)
            return
        if sender != self._x1np_owner:
            await self._reply(event, self._x1np_refusal)
            return
        try:
            sgid = await self._fetch_x1np_sgid()
        except B50Error as exc:
            astrbot_logger.info("[%s] /x1nptest 获取二维码失败：%s", PLUGIN_NAME, exc.message)
            await self._reply(event, f"自动获取二维码失败：\n{exc.user_text()}")
            return

        masked = mask_sgid(sgid)
        astrbot_logger.info("[%s] /x1nptest 收到二维码：%s", PLUGIN_NAME, masked)
        await self._reply(
            event,
            f"二维码获取成功：{masked}\n（测试模式：只验证取码链路，不更新成绩）",
        )

    @filter.command("x1np")
    async def x1np(self, event: AstrMessageEvent):
        """/x1np：校验管理员 QQ 权限与防重传冷却后，请求本地桥接服务取码并完成「更新水鱼 → 生成 B50」。"""
        sender = str(event.get_sender_id())
        if not self._x1np_owner:
            await self._reply(event, X1NP_UNCONFIGURED)
            return
        if sender != self._x1np_owner:
            await self._reply(event, self._x1np_refusal)
            return
        if self._update_guard_left(sender):
            await self._reply(event, "请勿重复上传成绩，10分钟后再试")
            return
        try:
            sgid = await self._fetch_x1np_sgid()
        except B50Error as exc:
            astrbot_logger.info("[%s] /x1np 获取二维码失败：%s", PLUGIN_NAME, exc.message)
            await self._reply(event, f"自动获取二维码失败：\n{exc.user_text()}")
            return

        masked = mask_sgid(sgid)
        astrbot_logger.info("[%s] /x1np 收到二维码：%s", PLUGIN_NAME, masked)

        # 和 /b50 <二维码> 走同一条更新链路，只是换成本指令的完成文案与时间格式
        await self._handle_arcade(
            event,
            sgid,
            with_b50=True,
            done_text=self._x1np_done_text,
            enforce_allowlist=False,
        )

    @filter.command("登出")
    async def arcade_logout(self, event: AstrMessageEvent):
        """``/登出``：说明机台会话已自动登出，并显示 10 分钟上传保护。"""
        sender = str(event.get_sender_id())
        binding = self._binding(sender)
        last_at = _as_float(binding.get("last_arcade_success_at"), 0.0)
        left = self._update_guard_left(sender)
        lines = ["机台会话在每次取分/更新结束后由 mai-arcade 自动登出，当前没有保持中的账号会话。"]
        if last_at > 0:
            when = datetime.fromtimestamp(last_at, BEIJING).strftime("%m-%d %H:%M:%S")
            uid = _as_int(binding.get("last_arcade_success_user_id"), 0)
            uname = str(binding.get("last_arcade_success_username") or "").strip()
            who = f"账号 ID {uid}" + (f"（{uname}）" if uname else "")
            lines.append(f"最近一次成功更新：{when}（北京时间），{who}。")
        if left:
            lines.append(f"10 分钟上传保护中：还需等待 {left} 秒。")
        else:
            lines.append("当前可以正常发起新的二维码更新。")
        await self._reply(event, "\n".join(lines))
