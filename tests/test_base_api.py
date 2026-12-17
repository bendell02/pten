"""base_api 共享底座：请求超时与请求前准备（_prepare）。

底座被企业微信/飞书两条线的全部请求共用，这里用一个无 token 占位符的最小子类
直接驱动七种分发路径，确认每个 requests 调用都带 timeout——requests 缺省
timeout=None 表示无限等待，网络黑洞时会把调用线程永久挂死。
"""

from unittest.mock import MagicMock

import pytest

from pten.base_api import AbstractApi

API_TYPE = {
    "POST": ["/post", "POST"],
    "GET": ["/get", "GET"],
    "DELETE": ["/delete", "DELETE"],
    "PUT": ["/put", "PUT"],
    "PATCH": ["/patch", "PATCH"],
    "DELETE_BODY": ["/delete_body", "DELETE_BODY"],
    "POST_FILE": ["/post_file", "POST_FILE"],
}

# requests 动词 -> 走该动词的分发路径（DELETE 与 DELETE_BODY 都用 requests.delete）
BODY_DISPATCH = [
    ("POST", "post"),
    ("GET", "get"),
    ("DELETE", "delete"),
    ("PUT", "put"),
    ("PATCH", "patch"),
    ("DELETE_BODY", "delete"),
]


class PlainApi(AbstractApi):
    """最小子类：无 token 占位符，响应沿用底座默认的 errcode/errmsg 形状。"""

    BASE_URL = "https://example.invalid"


class TokenApi(PlainApi):
    """带 token 占位符与 _debug_url 的子类，用于验证 _prepare 的前置处理。"""

    TOKEN_PLACEHOLDERS = (("ACCESS_TOKEN", "get_access_token"),)

    def get_access_token(self):
        return "tok"

    def _debug_url(self, url):
        return url + "&debug=1"


URL_WITH_TOKEN = "https://example.invalid/get?access_token=ACCESS_TOKEN"


@pytest.fixture()
def verbs(mocker):
    """把 requests 的五个动词都 mock 成成功响应，返回 {动词名: mock} 便于断言 kwargs。"""
    response = MagicMock()
    response.json.return_value = {"errcode": 0, "errmsg": "ok"}
    return {
        name: mocker.patch(f"requests.{name}", return_value=response)
        for name in ("get", "post", "put", "patch", "delete")
    }


def test_default_timeouts():
    """缺省超时：普通请求 (连接 15s, 读取 90s)，素材上传读取放宽到 360s。"""
    assert AbstractApi.REQUEST_TIMEOUT == (15, 90)
    assert AbstractApi.FILE_TIMEOUT == (15, 360)


@pytest.mark.parametrize(
    "endpoint,verb", BODY_DISPATCH, ids=[e for e, _ in BODY_DISPATCH]
)
def test_timeout_on_every_dispatch(verbs, key_filepath_example, endpoint, verb):
    """六种 JSON/无体分发路径都要把 REQUEST_TIMEOUT 透传给 requests。"""
    api = PlainApi(key_filepath_example)

    api.http_call(API_TYPE[endpoint], {"k": "v"})

    assert verbs[verb].call_args.kwargs["timeout"] == AbstractApi.REQUEST_TIMEOUT


def test_post_file_uses_relaxed_timeout(verbs, key_filepath_example):
    """POST_FILE 上传素材体积可达数十 MB，用放宽的 FILE_TIMEOUT 而非 REQUEST_TIMEOUT。"""
    api = PlainApi(key_filepath_example)

    api.http_call(API_TYPE["POST_FILE"], {"type": "voice", "files": {"file": b"x"}})

    assert verbs["post"].call_args.kwargs["timeout"] == AbstractApi.FILE_TIMEOUT


def test_timeout_is_overridable(verbs, key_filepath_example):
    """REQUEST_TIMEOUT 是类属性，子类或实例覆写后按覆写值发请求。"""
    api = PlainApi(key_filepath_example)
    api.REQUEST_TIMEOUT = (1, 2)

    api.http_call(API_TYPE["GET"], {"k": "v"})

    assert verbs["get"].call_args.kwargs["timeout"] == (1, 2)


def test_prepare_replaces_token_and_applies_debug_url(mocker, key_filepath_example):
    """DEBUG 模式下 _prepare 替换 token 占位符，并把 _debug_url 的改写落到实际请求 URL。"""
    api = TokenApi(key_filepath_example)
    api.DEBUG_MODE = True
    debug_log = mocker.patch("pten.base_api.logger.debug")

    real_url = api._prepare(URL_WITH_TOKEN, {"a": 1})

    assert real_url == "https://example.invalid/get?access_token=tok&debug=1"
    # 日志记替换前的模板 URL（敏感参数已屏蔽），真实 token 不落日志
    logged = debug_log.call_args.args[0]
    assert "access_token=<masked>" in logged
    assert "a=1" in logged


def test_prepare_without_body_logs_url_only(mocker, key_filepath_example):
    """GET/DELETE 无请求体：args 省略或显式为 None 时日志只记 URL 本身，不触发 urlencode(None) 报错。"""
    api = TokenApi(key_filepath_example)
    api.DEBUG_MODE = True
    debug_log = mocker.patch("pten.base_api.logger.debug")

    real_url = api._prepare(URL_WITH_TOKEN)

    assert real_url == "https://example.invalid/get?access_token=tok&debug=1"
    assert debug_log.call_args.args[0] == "https://example.invalid/get?access_token=<masked>"


def test_prepare_masks_secret_in_get_url(mocker, key_filepath_example):
    """GET 取 token 的参数在进 _prepare 前已拼进 URL：corpsecret 须屏蔽，corpid 保留。"""
    api = PlainApi(key_filepath_example)
    api.DEBUG_MODE = True
    debug_log = mocker.patch("pten.base_api.logger.debug")

    url = api._append_args(
        "https://example.invalid/gettoken",
        {"corpid": "ww123", "corpsecret": "REAL-SECRET"},
    )
    api._prepare(url)

    logged = debug_log.call_args.args[0]
    assert "corpsecret=<masked>" in logged
    assert "corpid=ww123" in logged


def test_prepare_masks_secret_in_body(mocker, key_filepath_example):
    """POST 请求体里的凭证字段（如飞书的 app_secret）在调试日志中屏蔽。"""
    api = PlainApi(key_filepath_example)
    api.DEBUG_MODE = True
    debug_log = mocker.patch("pten.base_api.logger.debug")

    api._prepare(
        "https://example.invalid/post", {"app_id": "cli_x", "app_secret": "REAL-SECRET"}
    )

    logged = debug_log.call_args.args[0]
    assert "app_id=cli_x" in logged
    # <masked> 经 urlencode 后呈百分号编码形式
    assert "app_secret=%3Cmasked%3E" in logged


def test_prepare_skips_debug_when_disabled(mocker, key_filepath_example):
    """非 DEBUG 模式不改写 URL、不打日志，只替换 token 占位符。"""
    api = TokenApi(key_filepath_example)
    api.DEBUG_MODE = False
    debug_log = mocker.patch("pten.base_api.logger.debug")

    real_url = api._prepare(URL_WITH_TOKEN, {"a": 1})

    assert real_url == "https://example.invalid/get?access_token=tok"
    debug_log.assert_not_called()
