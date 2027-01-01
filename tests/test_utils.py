import threading
import time

import pytest

from pten.utils import (
    RateLimiter,
    brief_for_log,
    brief_text,
    is_valid_image,
    mask_args,
    mask_url,
)


@pytest.mark.parametrize(
    "size, valid", [(5, False), (6, True), (10, True), (11, False)]
)
def test_image_size_limits(tmp_path, size, valid):
    data = b"\xff\xd8\xff".ljust(size, b"\0")
    path = tmp_path / "Photo.JPG"
    path.write_bytes(data)
    for source in (path, data):
        assert (
            is_valid_image(source, path_suffixes={".jpg"}, min_size=6, max_size=10)
            is valid
        )


def test_brief_for_log_keeps_text_content():
    brief = brief_for_log({"msg_type": "text", "content": {"text": "你好，world"}})
    # ensure_ascii=False，中文原样输出而不是 \uXXXX 转义
    assert "你好，world" in brief


def test_brief_for_log_masks_binary_fields():
    data = {
        "msgtype": "image",
        "image": {"base64": "aGVsbG8=", "md5": "d41d8cd98f00b204e9800998ecf8427e"},
    }
    brief = brief_for_log(data)
    assert '"base64": "<略>"' in brief
    assert '"md5": "<略>"' in brief
    assert "aGVsbG8=" not in brief


def test_brief_for_log_masks_fields_nested_in_list():
    # 列表元素里的字段同样要走到（如 news.articles[].thumb_media_id）
    data = {"news": {"articles": [{"title": "t", "thumb_media_id": "abc"}]}}
    brief = brief_for_log(data)
    assert '"thumb_media_id": "<略>"' in brief
    assert "abc" not in brief


def test_brief_for_log_truncates_long_content():
    data = {"text": {"content": "长" * 600}}
    brief = brief_for_log(data)
    assert "...<共 " in brief
    assert "长" * 600 not in brief


def test_brief_for_log_custom_masked_keys_and_max_len():
    # masked_keys / max_len 可按调用覆盖：屏蔽指定字段、放宽或收紧长度
    data = {"token": "secret_value", "content": {"text": "你好"}}
    brief = brief_for_log(data, masked_keys={"token"}, max_len=20)
    assert '"token": "<略>"' in brief
    assert "secret_value" not in brief
    assert "...<共 " in brief


def test_brief_text():
    assert brief_text("hello") == "hello"
    brief = brief_text("长" * 300, 200)
    assert "长" * 201 not in brief
    assert "...<共 300 字符>" in brief


def test_brief_text_non_str():
    # 非 str 输入归一为 str，日志函数不给主调用链抛 TypeError
    assert brief_text(None) == "None"
    assert brief_text(12345) == "12345"


def test_mask_url_masks_sensitive_params():
    # 敏感值屏蔽；corpid / debug 等非敏感参数保留便于排查
    masked = mask_url("https://x/cgi-bin/gettoken?corpid=ww1&corpsecret=SEC")
    assert "corpsecret=<masked>" in masked
    assert "corpid=ww1" in masked

    masked = mask_url("https://x/cgi-bin/webhook/send?key=REAL-KEY&debug=1")
    assert "REAL-KEY" not in masked
    assert "debug=1" in masked


def test_mask_url_keeps_lookalike_params():
    # page_token / keys 之类含敏感子串的参数名整体不匹配，不受影响
    url = "https://x/api?page_token=PT&keys=k1&monkey=1"
    assert mask_url(url) == url


def test_mask_args_masks_secret_fields():
    args = {"app_id": "cli_x", "app_secret": "SEC", "items": [{"api_key": "K"}]}
    masked = mask_args(args)
    assert masked["app_id"] == "cli_x"
    assert masked["app_secret"] == "<masked>"
    assert masked["items"][0]["api_key"] == "<masked>"
    assert args["app_secret"] == "SEC"  # 不改动原数据


def test_mask_args_masks_encoding_aeskey():
    # 通讯录导出接口请求体：encoding_aeskey 是导出数据的加密密钥，须屏蔽
    masked = mask_args({"encoding_aeskey": "AES-KEY", "block_size": 100})
    assert masked == {"encoding_aeskey": "<masked>", "block_size": 100}


def test_mask_args_keeps_body_key_field():
    # 请求体里的 key 字段（如模板卡片按钮）不是 webhook key，不屏蔽
    args = {"template_card": {"button": {"key": "btn_ok"}}}
    assert mask_args(args) == args


class FakeClock:
    """可控时钟 + sleep：sleep 直接推进时钟并记录等待时长，供限速器做确定性断言"""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_rate_limiter_allows_within_limit():
    clock = FakeClock()
    limiter = RateLimiter((20, 60), clock=clock.monotonic, sleep=clock.sleep)
    for _ in range(20):
        limiter.wait()
    # 窗口内全部直接放行，不触发等待
    assert clock.sleeps == []
    assert len(limiter._stamps[0]) == 20


def test_rate_limiter_sleeps_when_exceeding_limit():
    clock = FakeClock()
    limiter = RateLimiter((20, 60), clock=clock.monotonic, sleep=clock.sleep)
    for _ in range(20):
        limiter.wait()
    limiter.wait()  # 第 21 条：窗口已满，等到最旧时间戳滑出（60 - 0 秒）
    assert len(clock.sleeps) == 1
    assert clock.sleeps[0] == pytest.approx(60 + RateLimiter._SLEEP_MARGIN)


def test_rate_limiter_records_timestamp_after_sleep():
    # 回归：旧 Queue 实现把 sleep 之前的时间戳记进队列，超限睡醒后窗口基于
    # 漂移的旧时间戳计算，会少睡甚至不睡、照样撞服务端频控；
    # 新实现在真正放行的时刻才记时间戳
    clock = FakeClock()
    limiter = RateLimiter((20, 60), clock=clock.monotonic, sleep=clock.sleep)
    for _ in range(20):
        limiter.wait()
    limiter.wait()  # 第 21 条：睡约 60s 后放行，时间戳记在 t≈60 而非 t=0
    assert clock.now == pytest.approx(60 + RateLimiter._SLEEP_MARGIN)

    # 新窗口从实际发出时刻起算：随后 19 条（连同第 21 条共 20 条）直接放行。
    # 旧实现里第 21 条的时间戳仍是 t=0，此处会误判窗口已滚动而不睡眠
    clock.sleeps.clear()
    for _ in range(19):
        limiter.wait()
    assert clock.sleeps == []

    # 新窗口的第 21 条：需要再等一轮窗口
    limiter.wait()
    assert len(clock.sleeps) == 1


def test_rate_limiter_multiple_windows():
    # 飞书机器人双窗口：100 条/分钟 且 5 条/秒，更紧的窗口先触发等待
    clock = FakeClock()
    limiter = RateLimiter((100, 60), (5, 1), clock=clock.monotonic, sleep=clock.sleep)
    for _ in range(5):
        limiter.wait()
    assert clock.sleeps == []
    limiter.wait()  # 第 6 条：秒级窗口满，等约 1 秒
    assert clock.sleeps == [pytest.approx(1 + RateLimiter._SLEEP_MARGIN)]

    # 秒级窗口滚动后（分钟窗口远未满）继续直接放行
    clock.sleeps.clear()
    for _ in range(5):
        limiter.wait()
    assert len(clock.sleeps) == 1  # 只有每秒的第 6 条需要等
    assert clock.sleeps[0] == pytest.approx(1 + RateLimiter._SLEEP_MARGIN)


def test_rate_limiter_rejects_bad_windows():
    with pytest.raises(ValueError):
        RateLimiter()
    with pytest.raises(ValueError):
        RateLimiter((0, 60))
    with pytest.raises(ValueError):
        RateLimiter((20, 0))


def test_rate_limiter_windows_property():
    limiter = RateLimiter((100, 60), (5, 1))
    assert limiter.windows == ((100, 60), (5, 1))


def test_rate_limiter_concurrent_threads():
    # 4 线程共享 (2, 0.3s) 限速：前 2 条立即放行，其余睡醒后仍须在锁内
    # 重新抢额度（「清理→判额→记录」原子），总耗时受窗口约束、恰好各放行一次
    limiter = RateLimiter((2, 0.3))
    passed = []
    passed_guard = threading.Lock()

    def worker():
        limiter.wait()
        with passed_guard:
            passed.append(True)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
        assert not t.is_alive()
    elapsed = time.monotonic() - start
    # 至少等一轮窗口滚动；留出时钟与调度抖动余量
    assert elapsed >= 0.25
    assert len(passed) == 4
    # 窗口内时间戳不超额累计：过期条目滑出后被清理
    assert 1 <= len(limiter._stamps[0]) <= 2
