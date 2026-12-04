"""通过 mai-arcade 从机台读取完整成绩（SGWCMAID 扫码）。

上游项目：https://github.com/xzadudu179/mai-arcade （MIT）

插件不直接实现机台协议，而是把上游编译出来的 ``mai-arcade-server.exe`` 作为本机
子进程拉起来，再用 HTTP 调用它的操作接口：

    POST /v1/op/verify  {"sgid": "..."}                      只读取分，返回 userId
    POST /v1/op/sync    {"sgid": "...", "site": "divingfish",
                         "credential": "<水鱼 Import-Token>"} 取分并写入水鱼

服务默认只监听 127.0.0.1，令牌随机生成、只放在环境变量里；二维码只通过 POST
请求体传递，不会出现在命令行参数或日志中。服务是常驻的，所以 verify 拿到的成绩
会被 sync 复用，一次扫码只登录一次机台。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from .errors import B50Error, NotConfigured, UpstreamError

LOGGER = logging.getLogger("astrbot_plugin_maimai_b50")

SGID_PATTERN = re.compile(r"SGWCMAID\d{12}[0-9A-Fa-f]{64}")
HEALTH_TIMEOUT = 20.0

# 机台/查分器错误码 -> 给用户看的说明
ERROR_MESSAGES: dict[str, tuple[str, str]] = {
    "sgid_format": ("二维码格式不正确。", "请从公众号复制完整内容：84 个字符、SGWCMAID 开头、后面是 12 位时间戳和 64 位十六进制。"),
    "sgid_expired": ("二维码已过期。", "二维码有效期约 10 分钟，请重新从公众号获取。"),
    "already_logged_in": ("这个账号还在登录状态。", "机台会话约 15 分钟自动释放，请稍后再试。"),
    "empty_response": ("机台服务器没有返回内容。", "可能是协议版本更新或本机 IP 被临时限制，稍后再试。"),
    "timeout": ("连接机台服务器超时。", "稍后再试。"),
    "aime_unavailable": ("机台账号服务暂时不可用。", "稍后再试。"),
    "aime_qr_rejected": ("机台拒绝了这张二维码。", "二维码可能已过期或不存在，请重新获取。"),
    "aime_bad_signature": ("机台拒绝了请求签名。", "请检查本机时间是否准确。"),
    "site_credential_invalid": ("水鱼 Import-Token 无效。", "到水鱼「编辑个人资料」重新生成，并填到插件配置的 divingfish_import_token。"),
    "site_upload_failed": ("水鱼拒绝了本次成绩上传。", "确认 Import-Token 属于要更新的水鱼账号，或稍后再试。"),
    "site_scores_unmappable": ("机台成绩无法映射到曲目库。", "可能曲库还没更新，稍后再试。"),
    "rate_limited": ("机台服务限流了。", "请等一会儿再试。"),
    "busy": ("机台服务正忙。", "稍后再试。"),
    "write_disabled": ("机台服务的写入权限没有开启。", "请联系插件维护者检查 arcade 配置。"),
}


def normalize_sgid(text: str) -> str | None:
    """从消息里取出合法的 SGWCMAID；不是二维码就返回 None。"""
    if not text:
        return None
    match = SGID_PATTERN.search(str(text).strip())
    return match.group(0) if match else None


class ArcadeService:
    def __init__(
        self,
        bin_path: Path,
        data_dir: Path,
        *,
        protocol_version: str = "1.55",
        op_timeout: float = 240.0,
        log_level: str = "info",
        rate_burst: int = 30,
    ) -> None:
        self.bin_path = Path(bin_path)
        self.data_dir = Path(data_dir)
        self.log_dir = self.data_dir / "logs"
        self.protocol_version = protocol_version
        self.op_timeout = max(30.0, float(op_timeout))
        self.log_level = log_level or "info"
        self.rate_burst = max(6, int(rate_burst))

        self._proc: asyncio.subprocess.Process | None = None
        self._port = 0
        self._token = ""
        self._client: httpx.AsyncClient | None = None
        self._health_client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()
        self._log_file = None

    # ---------------------------------------------------------------- 生命周期

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    async def ensure_running(self) -> None:
        async with self._lock:
            if self.running and await self._healthy():
                return
            await self._stop_locked()
            await self._start_locked()

    async def _start_locked(self) -> None:
        if not self.bin_path.is_file():
            raise NotConfigured(
                "找不到机台服务程序。",
                f"请确认插件目录下有 {self.bin_path}（来自 mai-arcade 项目）。",
            )
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._port = _free_port()
        self._token = secrets.token_urlsafe(32)

        env = os.environ.copy()
        env["MAI_ARCADE_TOKEN"] = self._token
        log_path = self.log_dir / "mai-arcade.log"
        self._log_file = open(log_path, "ab", buffering=0)
        self._log_file.write(
            f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} start on {self.base_url} =====\n".encode("utf-8")
        )
        cmd = [
            str(self.bin_path),
            "--listen",
            f"127.0.0.1:{self._port}",
            "--allow-write",
            "--no-ws",
            "--token-env",
            "MAI_ARCADE_TOKEN",
            "--version",
            self.protocol_version,
            "--log-level",
            self.log_level,
            "--rate-burst",
            str(self.rate_burst),
            "--rate-interval",
            "2m",
            "--op-timeout",
            "15m",
            "--session-timeout",
            "10m",
            "--timeout",
            "30s",
        ]
        creationflags = 0
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=self._log_file,
                stderr=self._log_file,
                env=env,
                creationflags=creationflags,
            )
        except OSError as exc:
            self._close_log()
            raise NotConfigured("机台服务启动失败。", f"{exc}（程序：{self.bin_path}）") from exc

        deadline = time.monotonic() + HEALTH_TIMEOUT
        while time.monotonic() < deadline:
            if self._proc.returncode is not None:
                code = self._proc.returncode
                self._close_log()
                raise NotConfigured("机台服务启动后立即退出。", f"退出码 {code}，详见 {log_path}")
            if await self._healthy():
                LOGGER.info("机台服务已启动：%s（协议 %s）", self.base_url, self.protocol_version)
                return
            await asyncio.sleep(0.25)

        await self._stop_locked()
        raise NotConfigured("机台服务启动超时。", f"请查看日志：{log_path}")

    async def stop(self) -> None:
        async with self._lock:
            await self._stop_locked()

    async def _stop_locked(self) -> None:
        if self._proc is not None:
            if self._proc.returncode is None:
                try:
                    self._proc.terminate()
                    await asyncio.wait_for(self._proc.wait(), timeout=5)
                except (ProcessLookupError, asyncio.TimeoutError):
                    try:
                        self._proc.kill()
                    except ProcessLookupError:
                        pass
                    try:
                        await asyncio.wait_for(self._proc.wait(), timeout=3)
                    except asyncio.TimeoutError:
                        pass
            self._proc = None
        self._close_log()
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None
        if self._health_client is not None and not self._health_client.is_closed:
            await self._health_client.aclose()
        self._health_client = None

    def _close_log(self) -> None:
        if self._log_file is not None:
            try:
                self._log_file.close()
            except OSError:
                pass
            self._log_file = None

    async def _healthy(self) -> bool:
        if not self._port:
            return False
        if self._health_client is None or self._health_client.is_closed:
            self._health_client = httpx.AsyncClient(timeout=httpx.Timeout(2.0))
        try:
            resp = await self._health_client.get(f"{self.base_url}/healthz")
            return resp.status_code == 200 and bool(resp.json().get("ok"))
        except (httpx.HTTPError, ValueError):
            return False

    # ------------------------------------------------------------------ 接口

    async def verify(self, sgid: str) -> dict:
        """只读取分，返回 userId / scoreCount / withComboStatus 等统计。"""
        return _normalize_result(await self._post("verify", {"sgid": sgid}))

    async def sync(self, sgid: str, credential: str) -> dict:
        """取分并写入水鱼，返回 userId / scoreCount / warnings。"""
        return _normalize_result(
            await self._post("sync", {"sgid": sgid, "site": "divingfish", "credential": credential})
        )

    async def _post(self, op: str, payload: dict) -> dict:
        await self.ensure_running()
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(self.op_timeout, connect=10.0))
        url = f"{self.base_url}/v1/op/{op}"
        try:
            resp = await self._client.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {self._token}"},
            )
        except httpx.TimeoutException as exc:
            raise B50Error("机台服务响应超时。", "游戏服务器可能较慢，请稍后再试。") from exc
        except httpx.HTTPError as exc:
            raise UpstreamError("连接机台服务失败。", f"{exc.__class__.__name__}") from exc

        try:
            data = resp.json()
        except ValueError as exc:
            raise UpstreamError("机台服务返回了非 JSON 内容。", f"HTTP {resp.status_code}") from exc

        if resp.status_code == 401:
            raise NotConfigured("机台服务鉴权失败。", "这是插件内部问题，请重启 AstrBot。")
        if not data.get("ok"):
            raise self._error_to_b50(data.get("error") or {}, resp.status_code)
        result = data.get("data")
        if not isinstance(result, dict):
            raise UpstreamError("机台服务返回的数据格式不对。", f"操作 {op}")
        return result

    @staticmethod
    def _error_to_b50(error: dict, status: int) -> B50Error:
        code = str(error.get("code") or "")
        message = str(error.get("message") or "").strip()
        hint = str(error.get("hint") or "").strip()
        base, extra = ERROR_MESSAGES.get(code, ("", ""))
        if base:
            text = base
            if message and message not in base:
                text = f"{base}\n{message}"
            return B50Error(text, extra)
        text = message or f"机台服务返回错误（HTTP {status}）。"
        return B50Error(text, hint)

    def stats(self) -> dict:
        return {
            "running": self.running,
            "port": self._port,
            "binary": self.bin_path.is_file(),
            "version": self.protocol_version,
        }


def _normalize_result(data: dict) -> dict:
    """机台服务返回的 Go 字段是 UserID/ScoreCount；统一成插件使用的 camelCase。"""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    for src, dst in (
        ("UserID", "userId"),
        ("ScoreCount", "scoreCount"),
        ("Warnings", "warnings"),
        ("Profile", "profile"),
        ("PlayCounts", "playCounts"),
    ):
        if src in out and dst not in out:
            out[dst] = out[src]
    return out


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


__all__ = ["ArcadeService", "normalize_sgid", "SGID_PATTERN"]
