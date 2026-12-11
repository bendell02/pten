"""pten.gui —— pten 的机器人消息发送控制台子包。

只有 app / __main__ 依赖 nicegui（``pip install 'pten[gui]'``），
因此 ``import pten.gui`` 不会给普通 SDK 用户引入 GUI 依赖。
"""

import re

# 异常文本脱敏：requests 的异常会带出完整 URL（查询串/路径里的 webhook key），进 UI 前抹掉
_KEY_MASK_RE = re.compile(r"(/hook/|\?key=)[^\s'\"]+")


def mask_webhook_key(text):
    """抹掉异常文本里泄露的 webhook key（``/hook/`` 路径段或 ``?key=`` 查询值）。"""
    return _KEY_MASK_RE.sub(r"\1***", text)
