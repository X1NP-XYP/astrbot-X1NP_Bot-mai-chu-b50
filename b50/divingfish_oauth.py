"""水鱼账号 OAuth（设备码 + on-behalf-of）客户端。

流程：
1. ``POST /oauth/device_authorization`` 拿 user_code，让用户在水鱼账号页确认一次；
2. 轮询 ``/oauth/token``（grant_type=device_code）拿到设备 access token；
3. 从 access token 的 JWT 里取 ``sub``，并用 ``/player/records`` 拿到 username；
4. 之后每次上传前用 on-behalf-of 换一个 5 分钟有效的 access token，
   以 ``Authorization: Bearer`` 调用查分器，不再需要用户提供 Import-Token。
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any

import httpx

from .errors import B50Error, NotConfigured, UpstreamError

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
ON_BEHALF_GRANT = "urn:diving-fish:params:oauth:grant-type:on-behalf-of"
DEFAULT_SCOPE = "prober.records.read prober.records.write"
DEVICE_SCOPE = "prober.profile.read prober.records.read prober.records.write"

API_BASE = "https://www.diving-fish.com/api/maimaidxprober"


class DivingFishOAuth:
    def __init__(
        self,
        auth_base: str = "https://auth.diving-fish.com",
        client_id: str = "",
        client_secret: str = "",
        *,
        timeout: float = 30.0,
    ) -> None:
        self.auth_base = (auth_base or "https://auth.diving-fish.com").rstrip("/")
        self.client_id = (client_id or "").strip()
        self.client_secret = (client_secret or "").strip()
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=10.0),
                follow_redirects=True,
                headers={"User-Agent": "AstrBot-MaimaiB50/1.0", "Accept": "application/json"},
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    def _require_config(self) -> None:
        if not self.configured:
            raise NotConfigured(
                "水鱼 OAuth 没有配置。",
                "请在插件配置里填 divingfish_client_id / divingfish_client_secret。",
            )

    async def start_device(self, scope: str = DEVICE_SCOPE) -> dict:
        self._require_config()
        client = await self._get_client()
        try:
            resp = await client.post(
                f"{self.auth_base}/oauth/device_authorization",
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "scope": scope,
                },
            )
        except httpx.HTTPError as exc:
            raise UpstreamError("连接水鱼账号服务失败。", f"网络错误：{exc.__class__.__name__}") from exc
        if resp.status_code != 200:
            raise UpstreamError(
                f"水鱼设备授权失败（HTTP {resp.status_code}）。",
                _oauth_error_text(resp),
            )
        data = resp.json()
        if not data.get("device_code") or not data.get("user_code"):
            raise UpstreamError("水鱼设备授权返回内容不完整。")
        return data

    async def poll_device(self, device_code: str, interval: int = 5, timeout: float = 600.0) -> dict:
        self._require_config()
        client = await self._get_client()
        deadline = time.monotonic() + max(10.0, timeout)
        wait = max(2, int(interval or 5))
        while time.monotonic() < deadline:
            try:
                resp = await client.post(
                    f"{self.auth_base}/oauth/token",
                    data={
                        "grant_type": DEVICE_GRANT,
                        "device_code": device_code,
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                    },
                )
            except httpx.HTTPError as exc:
                raise UpstreamError("轮询水鱼授权状态失败。", f"网络错误：{exc.__class__.__name__}") from exc
            data = _json_or_empty(resp)
            if resp.status_code == 200 and data.get("access_token"):
                return data
            error = str(data.get("error") or "")
            if error == "authorization_pending":
                await asyncio.sleep(wait)
                continue
            if error == "slow_down":
                wait += 5
                await asyncio.sleep(wait)
                continue
            if error == "access_denied":
                raise B50Error("水鱼授权被拒绝。", "请重新发送 /绑定水鱼 再试。")
            if error == "expired_token":
                raise B50Error("水鱼授权码已过期。", "请重新发送 /绑定水鱼 获取新的授权码。")
            raise UpstreamError(
                f"水鱼授权失败（HTTP {resp.status_code}）。",
                _oauth_error_text(resp),
            )
        raise B50Error("等待水鱼授权超时。", "请重新发送 /绑定水鱼 获取新的授权码。")

    async def token_for_subject(self, subject: str, scope: str = DEFAULT_SCOPE) -> str:
        self._require_config()
        subject = (subject or "").strip()
        if not (subject.startswith("sub:") or subject.startswith("username:") or subject.startswith("ref:")):
            raise B50Error("水鱼授权标识格式不对。", "请重新 /绑定水鱼。")
        client = await self._get_client()
        try:
            resp = await client.post(
                f"{self.auth_base}/oauth/token",
                data={
                    "grant_type": ON_BEHALF_GRANT,
                    "subject": subject,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "scope": scope,
                },
            )
        except httpx.HTTPError as exc:
            raise UpstreamError("换取水鱼上传令牌失败。", f"网络错误：{exc.__class__.__name__}") from exc
        data = _json_or_empty(resp)
        token = str(data.get("access_token") or "").strip()
        if resp.status_code == 200 and token:
            return token
        if str(data.get("error") or "") in {"invalid_grant", "unauthorized_client"}:
            raise B50Error(
                "这个水鱼账号还没有授权给本应用。",
                "请发送 /绑定水鱼 完成一次账号授权。",
            )
        raise UpstreamError(
            f"换取水鱼上传令牌失败（HTTP {resp.status_code}）。",
            _oauth_error_text(resp),
        )

    async def identity_from_token(self, access_token: str) -> dict:
        """用设备 access token 取 sub / username / nickname。"""
        client = await self._get_client()
        headers = {"Authorization": f"Bearer {access_token}"}
        sub = _decode_jwt_sub(access_token)
        username = ""
        nickname = ""
        try:
            resp = await client.get(f"{API_BASE}/player/records", headers=headers, timeout=60.0)
            if resp.status_code == 200:
                data = resp.json()
                username = str(data.get("username") or "").strip()
                nickname = str(data.get("nickname") or "").strip()
        except (httpx.HTTPError, ValueError):
            pass
        if not username:
            try:
                resp = await client.get(f"{self.auth_base}/oauth/userinfo", headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    username = str(data.get("preferred_username") or data.get("name") or "").strip()
            except (httpx.HTTPError, ValueError):
                pass
        if not sub and not username:
            raise UpstreamError("没能从水鱼授权结果里读到账号标识。", "请重新 /绑定水鱼。")
        return {"sub": sub, "username": username, "nickname": nickname or username}


def _json_or_empty(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _oauth_error_text(resp: httpx.Response) -> str:
    data = _json_or_empty(resp)
    error = str(data.get("error") or "")
    desc = str(data.get("error_description") or "")
    return f"{error}: {desc}".strip(": ") or f"HTTP {resp.status_code}"


def _decode_jwt_sub(token: str) -> str:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return str(data.get("sub") or "").strip()
    except Exception:  # noqa: BLE001 - JWT 解析失败按无 sub 处理
        return ""


__all__ = ["DivingFishOAuth", "DEVICE_SCOPE", "DEFAULT_SCOPE"]
