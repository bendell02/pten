import threading
import time
from unittest.mock import MagicMock

from pten.keys import Keys
from pten.wwapi import (
    BOT_API_TYPE,
    CORP_API_TYPE,
    SERVICE_CORP_API_TYPE,
    BotApi,
    CorpApi,
    ServiceCorpApi,
    ServiceProviderApi,
)


def create_mock_response(else_response):
    def side_effect(url, *args, **kwargs):
        if "gettoken" in url:
            return MagicMock(
                json=lambda: {
                    "access_token": "fake_token",
                    "errcode": 0,
                    "errmsg": "ok",
                }
            )
        else:
            return MagicMock(json=lambda: else_response)

    return side_effect


def test_get_department_list(mocker):
    mock_get = mocker.patch("requests.get")
    mock_get.side_effect = create_mock_response(
        {
            "department": ["dep1", "dep2"],
            "errcode": 0,
            "errmsg": "ok",
        }
    )

    api = CorpApi("pten_keys_example.ini")
    response = api.http_call(CORP_API_TYPE["DEPARTMENT_LIST"])

    assert response["errcode"] == 0
    assert response["errmsg"] == "ok"
    assert response["department"] is not None


def test_bot_api(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    api = BotApi("pten_keys_example.ini")
    response = api.http_call(
        BOT_API_TYPE["WEBHOOK_SEND"],
        {"msgtype": "text", "text": {"content": "hello from bot"}},
    )
    assert response["errcode"] == 0
    assert response["errmsg"] == "ok"


def test_jsapi_ticket(mocker):
    mock_get = mocker.patch("requests.get")
    mock_get.side_effect = create_mock_response(
        {
            "errcode": 0,
            "errmsg": "ok",
            "ticket": "fake_ticket",
        }
    )

    api = CorpApi("pten_keys_example.ini")
    corp_jsapi_ticket = api.get_corp_jsapi_ticket()
    assert corp_jsapi_ticket == "fake_ticket"

    app_jsapi_ticket = api.get_app_jsapi_ticket()
    assert app_jsapi_ticket == "fake_ticket"


# —— ServiceCorpApi / ServiceProviderApi：token 走 Keys 缓存 ——


def _service_keys(tmp_path):
    """example 假凭证的 Keys，token 缓存重定向到 tmp_path"""
    keys = Keys("pten_keys_example.ini")
    keys.TOKEN_PATH = tmp_path / "pten_token.json"
    return keys


def _service_api(keys):
    return ServiceCorpApi(
        "suite_id",
        "suite_secret",
        "suite_ticket",
        keys=keys,
        auth_corpid="auth_corpid",
        permanent_code="permanent_code",
    )


def _service_fake_post(counts):
    """service 端点的假响应：按 URL 分发三种 token，业务端点一律成功"""
    routes = [
        ("get_suite_token", "suite", "suite_access_token"),
        ("get_corp_token", "corp", "access_token"),
        ("get_provider_token", "provider", "provider_access_token"),
    ]

    def side_effect(url, *args, **kwargs):
        body = {"errcode": 0, "errmsg": "ok"}
        for marker, name, field in routes:
            if marker in url:
                counts[name] += 1
                body[field] = f"{name}-token-{counts[name]}"
                body["expires_in"] = 7200
                break
        return MagicMock(json=lambda: body)

    return side_effect


def test_service_corp_token_cached_in_keys(tmp_path, mocker):
    # 同 Keys + 同凭证的两个实例共享缓存：suite/corp token 各只请求一次
    counts = {"suite": 0, "corp": 0, "provider": 0}
    mocker.patch("requests.post", side_effect=_service_fake_post(counts))
    keys = _service_keys(tmp_path)

    api1 = _service_api(keys)
    api2 = _service_api(keys)
    token1 = api1.get_access_token()
    token2 = api2.get_access_token()

    assert token1 == token2 == "corp-token-1"
    assert counts == {"suite": 1, "corp": 1, "provider": 0}


def test_service_corp_token_reuse_after_restart(tmp_path, mocker):
    # 重启复用：新 Keys（内存缓存为空）+ 新实例直接命中磁盘缓存，不再发请求
    counts = {"suite": 0, "corp": 0, "provider": 0}
    mocker.patch("requests.post", side_effect=_service_fake_post(counts))

    api1 = _service_api(_service_keys(tmp_path))
    assert api1.get_access_token() == "corp-token-1"

    api2 = _service_api(_service_keys(tmp_path))
    assert api2.get_access_token() == "corp-token-1"
    assert counts == {"suite": 1, "corp": 1, "provider": 0}


def test_service_corp_token_concurrent_refresh_once(tmp_path, mocker):
    # 并发冷启动：refresh_guard 保证同键只刷一次（旧实现判 None 无锁会各刷各的）
    counts = {"suite": 0, "corp": 0, "provider": 0}
    fake_post = _service_fake_post(counts)

    def slow_post(url, *args, **kwargs):
        time.sleep(0.05)  # 拉长窗口让两线程在守卫锁上重叠
        return fake_post(url, *args, **kwargs)

    mocker.patch("requests.post", side_effect=slow_post)
    api = _service_api(_service_keys(tmp_path))
    results = {}

    def run(name):
        results[name] = api.get_access_token()

    threads = [threading.Thread(target=run, args=(n,)) for n in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
        assert not t.is_alive()

    assert results == {"a": "corp-token-1", "b": "corp-token-1"}
    assert counts == {"suite": 1, "corp": 1, "provider": 0}


def test_service_suite_token_expired_retry(tmp_path, mocker):
    # 服务端判废 40014：_refresh_token 按 SUITE_ACCESS_TOKEN 占位符定位
    # refresh_suite_access_token（无条件刷新），重试后成功
    counts = {"suite": 0}
    business = {"calls": 0}

    def side_effect(url, *args, **kwargs):
        if "get_suite_token" in url:
            counts["suite"] += 1
            token = f"suite-token-{counts['suite']}"
            body = {
                "errcode": 0,
                "errmsg": "ok",
                "suite_access_token": token,
                "expires_in": 7200,
            }
        elif "get_auth_info" in url:
            business["calls"] += 1
            if "suite-token-1" in url:
                body = {"errcode": 40014, "errmsg": "invalid suite access token"}
            else:
                body = {"errcode": 0, "errmsg": "ok", "auth_info": {}}
        else:
            body = {"errcode": 0, "errmsg": "ok"}
        return MagicMock(json=lambda: body)

    mocker.patch("requests.post", side_effect=side_effect)
    api = _service_api(_service_keys(tmp_path))
    res = api.http_call(SERVICE_CORP_API_TYPE["GET_AUTH_INFO"], {"auth_corpid": "x"})

    assert res["errcode"] == 0
    assert counts["suite"] == 2  # 首取一次 + 判废刷新一次
    assert business["calls"] == 2  # 40014 一次 + 重试成功一次


def test_provider_token_cached_in_keys(tmp_path, mocker):
    # ServiceProviderApi 同型：token 走 Keys 缓存，同凭证多实例只请求一次
    counts = {"suite": 0, "corp": 0, "provider": 0}
    mocker.patch("requests.post", side_effect=_service_fake_post(counts))
    keys = _service_keys(tmp_path)

    api1 = ServiceProviderApi("corpid", "provider_secret", keys=keys)
    api2 = ServiceProviderApi("corpid", "provider_secret", keys=keys)

    assert api1.get_provider_access_token() == "provider-token-1"
    assert api2.get_provider_access_token() == "provider-token-1"
    assert counts["provider"] == 1
