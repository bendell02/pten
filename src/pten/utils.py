"""
pten.utils
~~~~~~~~~~~~~~~~

公共工具函数，供包内各模块共享（区别于 tools/ 子包的对外工具）。
"""

import json
import re
from typing import Optional

# 值不应写进日志的参数名（大小写不敏感、整体匹配）：token 与各类 secret
SENSITIVE_KEYS = frozenset(
    {
        "access_token",
        "suite_access_token",
        "provider_access_token",
        "corpsecret",
        "app_secret",
        "suite_secret",
        "provider_secret",
        "suite_ticket",
        "permanent_code",
        "api_key",
        "encoding_aeskey",
    }
)

# URL 查询串额外屏蔽 webhook key（参数名 key）；请求体里的 key 是别的
# 东西（如模板卡片按钮），不屏蔽
SENSITIVE_URL_PARAMS = SENSITIVE_KEYS | {"key"}

MASKED = "<masked>"

# 参数名锚定在 ?/& 之后、= 之前，page_token / keys 之类含敏感子串的不误伤
_SENSITIVE_QUERY_RE = re.compile(
    r"([?&](?:" + "|".join(sorted(SENSITIVE_URL_PARAMS)) + r")=)[^&#]*",
    re.IGNORECASE,
)


def mask_url(url: str) -> str:
    """把 URL 查询串中敏感参数的值屏蔽为 ``<masked>``，供调试日志用。

    只处理查询串；路径里的凭证（如飞书 webhook key）靠调用方传替换前的
    模板 URL 天然规避。
    """
    return _SENSITIVE_QUERY_RE.sub(rf"\1{MASKED}", url)


def mask_args(args):
    """递归把请求体数据中敏感字段名（如 ``app_secret``）的值替换为 ``<masked>``，返回副本。"""
    if isinstance(args, dict):
        return {
            k: MASKED if str(k).lower() in SENSITIVE_KEYS else mask_args(v)
            for k, v in args.items()
        }
    if isinstance(args, (list, tuple)):
        return [mask_args(item) for item in args]
    return args


def brief_text(text: str, max_len: int = 200) -> str:
    """超长文本截断并附「...<共 N 字符>」，供 prompt 等用户内容写日志简述。"""
    # 日志辅助函数不给主调用链引入失败模式：非 str（None/bytes 等）归一为 str
    if not isinstance(text, str):
        text = str(text)
    if len(text) > max_len:
        return text[:max_len] + f"...<共 {len(text)} 字符>"
    return text


def brief_for_log(
    data: dict,
    masked_keys: Optional[set] = None,
    max_len: int = 500,
) -> str:
    """
    把消息体压成适合写日志的简述：屏蔽二进制大字段，超长时截断

    :param data: 待记录的消息体
    :param masked_keys: 屏蔽为占位符「<略>」的字段名集合，缺省为
        {"base64", "md5", "media_id", "thumb_media_id"}（base64 编码的图片、
        上传后的 media_id 等不宜整段落日志的大字段）
    :param max_len: 简述最大长度，超出部分截断并附「...<共 N 字符>」，缺省 500
    """
    if masked_keys is None:
        masked_keys = {"base64", "md5", "media_id", "thumb_media_id"}

    def walk(value):
        if isinstance(value, dict):
            return {
                k: "<略>" if k in masked_keys else walk(v) for k, v in value.items()
            }
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    text = json.dumps(walk(data), ensure_ascii=False, default=str)
    return brief_text(text, max_len)
