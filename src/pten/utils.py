"""
pten.utils
~~~~~~~~~~~~~~~~

公共工具函数，供包内各模块共享（区别于 tools/ 子包的对外工具）。
"""

import json
import re
import threading
import time
from collections import deque
from os import PathLike
from pathlib import Path

from . import logger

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
    masked_keys: set | None = None,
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


def image_bytes_filename(data: bytes) -> str | None:
    """根据图片文件头生成上传文件名，未知编码返回 None。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image.png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image.jpg"
    return None


def is_valid_image(
    source: str | PathLike[str] | bytes,
    *,
    path_suffixes: set[str],
    max_size: int,
    min_size: int = 1,
) -> bool:
    """路径按扩展名校验，字节按 JPEG/PNG 文件头校验，大小限制包含两端。"""
    if isinstance(source, bytes):
        return (
            min_size <= len(source) <= max_size
            and image_bytes_filename(source) is not None
        )
    try:
        path = Path(source)
        if path.suffix.lower() not in path_suffixes or not path.is_file():
            return False
        return min_size <= path.stat().st_size <= max_size
    except (TypeError, ValueError, OSError):
        return False


class RateLimiter:
    """滑动窗口限速器：任一 window_seconds 窗口内最多放行 max_calls 次，
    支持多个窗口同时约束（如飞书机器人的 100 条/分钟 且 5 条/秒）。

    :meth:`wait` 阻塞到当前时刻允许放行，并在真正放行的那一刻（即请求实际
    发出的时刻）才记录时间戳：不会「睡前记时间戳」导致窗口漂移，也没有
    put/full/get 复合操作的竞态。限速器自身线程安全；时间戳取单调时钟，
    不受系统时间调整影响。

    :param windows: 一个或多个 ``(max_calls, window_seconds)`` 约束，一次放行
        须同时满足所有窗口，如 ``(20, 60)`` 或 ``(100, 60), (5, 1)``
    :param clock: 取当前时间戳的单调时钟，缺省 :func:`time.monotonic`，
        可注入假时钟供测试
    :param sleep: 阻塞等待函数，缺省 :func:`time.sleep`，可注入供测试
    """

    # 限速触发后多睡这么多秒再复查，避免在临界点因时钟粒度过早醒来、反复空转
    _SLEEP_MARGIN = 0.01

    def __init__(self, *windows, clock=time.monotonic, sleep=time.sleep):
        if not windows:
            msg = "windows 不能为空，至少给出一个 (max_calls, window_seconds) 约束"
            raise ValueError(msg)
        for max_calls, window_seconds in windows:
            if max_calls < 1 or window_seconds <= 0:
                msg = f"窗口约束须满足 max_calls >= 1 且 window_seconds > 0，当前为 ({max_calls}, {window_seconds})"
                raise ValueError(msg)
        self._windows = tuple(windows)
        # 每个窗口一个单调时间戳队列，按放行先后有序
        self._stamps = [deque() for _ in windows]
        self._lock = threading.Lock()
        self._clock = clock
        self._sleep = sleep

    @property
    def windows(self):
        """已配置的窗口约束，``((max_calls, window_seconds), ...)`` 元组。"""
        return self._windows

    def wait(self):
        """阻塞到允许放行；返回前已记录本次放行的时间戳，可随即发起请求。"""
        while True:
            sleep_time = self._try_acquire()
            if sleep_time is None:
                return
            logger.debug(f"触发滑动窗口限速，等待 {sleep_time:.2f}s")
            self._sleep(sleep_time)

    def _try_acquire(self):
        """所有窗口都有余量时把当前时间戳记入各窗口并返回 None；
        否则返回建议等待的秒数（本次不记时间戳）。"""
        with self._lock:
            now = self._clock()
            sleep_time = 0.0
            for stamps, (max_calls, window_seconds) in zip(self._stamps, self._windows):
                # 丢弃已滑出窗口的时间戳
                while stamps and now - stamps[0] >= window_seconds:
                    stamps.popleft()
                if len(stamps) >= max_calls:
                    # 需等到最旧时间戳滑出窗口；多个窗口超限时取等待最久者
                    sleep_time = max(sleep_time, window_seconds - (now - stamps[0]))
            if sleep_time > 0:
                return sleep_time + self._SLEEP_MARGIN
            for stamps in self._stamps:
                stamps.append(now)
            return None
