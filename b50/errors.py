"""插件内部异常。

所有异常都带一条可以直接发给用户看的中文说明（``message``）以及可选的排查建议
（``hint``），命令处理函数只需要捕获 :class:`B50Error` 即可。
"""

from __future__ import annotations


class B50Error(Exception):
    """可以展示给用户的错误。"""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def user_text(self) -> str:
        if self.hint:
            return f"{self.message}\n{self.hint}"
        return self.message


class NotConfigured(B50Error):
    """缺少必要的密钥/配置。"""


class PlayerNotFound(B50Error):
    """查分器里没有这个玩家。"""


class PrivacyBlocked(B50Error):
    """玩家没在查分器里打开第三方读取授权。"""


class RateLimited(B50Error):
    """查分器限流。"""


class UpstreamError(B50Error):
    """查分器返回了无法处理的内容。"""
