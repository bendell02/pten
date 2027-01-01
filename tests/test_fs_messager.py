import json
import logging
from pathlib import Path, PurePath

import pytest

from pten.base_api import ApiException, ValidationError
from pten.fs_messager import FsAppMsgSender, FsBotMsgSender
from pten.keys import Keys

from .conftest import assert_fs_response, create_fs_mock_response

SAMPLE_IMAGE = Path(__file__).parent / "sample_data" / "sample_image.png"


class CustomPath:
    def __init__(self, value):
        self.value = value

    def __fspath__(self):
        return self.value


@pytest.fixture(
    params=[
        str(SAMPLE_IMAGE),
        SAMPLE_IMAGE,
        PurePath(SAMPLE_IMAGE),
        CustomPath(str(SAMPLE_IMAGE)),
    ],
    ids=["str", "Path", "PurePath", "custom-pathlike"],
)
def image_path(request):
    return request.param


def test_bot_msg_sender(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}

    bot = FsBotMsgSender("pten_keys_example.ini")

    response = bot.send_text(content="hello world")
    print(response)
    assert_fs_response(response)


def test_send_card(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}

    bot = FsBotMsgSender("pten_keys_example.ini")

    response = bot.send_card(
        title="飞书卡片",
        content="**hello** world\n\n[https://www.baidu.com](https://www.baidu.com)",
    )
    print(response)
    assert_fs_response(response)


@pytest.mark.parametrize("sender_cls", [FsBotMsgSender, FsAppMsgSender])
def test_send_post_with_image(mocker, fs_keys, sender_cls):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response(
        {"code": 0, "msg": "success", "data": {"image_key": "img_snapshot"}}
    )
    sender = sender_cls(keys=fs_keys)
    is_bot = sender_cls is FsBotMsgSender
    receiver = (
        {} if is_bot else {"receive_id": "oc_group", "receive_id_type": "chat_id"}
    )
    response = sender.send_post(
        title="相机截图", content="相机 0", image_path=SAMPLE_IMAGE, **receiver
    )
    assert_fs_response(response)

    # 获取 token、上传图片、发一条消息。
    token, upload, send = mock_post.call_args_list
    assert "tenant_access_token" in token.args[0]
    assert upload.args[0].endswith("/im/v1/images")
    assert upload.kwargs["files"]["image"][0] == SAMPLE_IMAGE.name
    body = json.loads(send.kwargs["data"])
    post = {
        "zh_cn": {
            "title": "相机截图",
            "content": [
                [{"tag": "text", "text": "相机 0"}],
                [{"tag": "img", "image_key": "img_snapshot"}],
            ],
        }
    }
    assert body["msg_type"] == "post"
    if is_bot:
        assert send.args[0].endswith("/bot/v2/hook/" + sender.api.webhook_key)
        assert body["content"] == {"post": post}
    else:
        assert send.args[0].endswith("/im/v1/messages?receive_id_type=chat_id")
        assert body["receive_id"] == "oc_group"
        assert json.loads(body["content"]) == post


@pytest.mark.parametrize("sender_cls", [FsBotMsgSender, FsAppMsgSender])
@pytest.mark.parametrize("post", [True, False])
def test_send_image_bytes(mocker, fs_keys, sender_cls, post):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response(
        {"code": 0, "msg": "success", "data": {"image_key": "img_snapshot"}}
    )
    sender = sender_cls(keys=fs_keys)
    image = SAMPLE_IMAGE.read_bytes()
    if post:
        sender.send_post(content="CAM 0", image_path=image)
    else:
        sender.send_image(image)
    _, upload, send = mock_post.call_args_list
    assert upload.kwargs["files"]["image"] == ("image.png", image)
    assert json.loads(send.kwargs["data"])["msg_type"] == ("post" if post else "image")


def test_invalid_image_bytes_prevent_upload(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    bot = FsBotMsgSender(keys=fs_keys)
    for image in (b"", b"invalid", b"\xff\xd8\xff" + bytes(10 * 1024 * 1024)):
        with pytest.raises(ValidationError):
            bot.send_post(content="CAM 0", image_path=image)
    mock_post.assert_not_called()


def test_bot_send_post_webhook_only(mocker, tmp_path):
    ini = tmp_path / "webhook.ini"
    ini.write_text("[fs]\nwebhook_key=whk-only\n", encoding="utf-8")
    bot = FsBotMsgSender(str(ini))
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}
    wait = mocker.patch.object(bot.rate_limiter, "wait")
    paragraphs = [
        [
            {"tag": "text", "text": "查看"},
            {"tag": "a", "text": "详情", "href": "https://example.com"},
        ]
    ]
    assert_fs_response(bot.send_post(content=paragraphs))
    wait.assert_called_once()
    mock_post.assert_called_once()
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["content"]["post"] == {"zh_cn": {"content": paragraphs}}

    with pytest.raises(ValidationError, match="app_id"):
        bot.send_post(content=paragraphs, image_path=SAMPLE_IMAGE)
    mock_post.assert_called_once()


def test_app_send_post_default_receiver_and_reusable_content(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response(
        {"code": 0, "msg": "success", "data": {"image_key": "img_x"}}
    )
    app = FsAppMsgSender(keys=fs_keys)
    paragraphs = [[{"tag": "text", "text": "正文"}]]
    assert_fs_response(app.send_post(content=paragraphs, image_path=str(SAMPLE_IMAGE)))
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["receive_id"] == fs_keys.get_fs_receive_id()
    assert paragraphs == [[{"tag": "text", "text": "正文"}]]
    assert json.loads(body["content"])["zh_cn"]["content"] == [
        *paragraphs,
        [{"tag": "img", "image_key": "img_x"}],
    ]


@pytest.mark.parametrize(
    "content", ["", "  ", None, [], [[]], ["text"], [[{}]], [[{"tag": 1}]]]
)
def test_send_post_invalid_content(mocker, fs_keys, content):
    mock_post = mocker.patch("requests.post")
    bot = FsBotMsgSender(keys=fs_keys)
    with pytest.raises(ValidationError, match="富文本"):
        bot.send_post(title="标题", content=content)
    mock_post.assert_not_called()


def test_send_post_validates_before_upload(
    mocker, fs_keys, fs_keys_no_receiver, tmp_path
):
    mock_post = mocker.patch("requests.post")
    with pytest.raises(ValidationError, match="receive_id"):
        FsAppMsgSender(keys=fs_keys_no_receiver).send_post(
            content="正文", image_path=SAMPLE_IMAGE
        )
    with pytest.raises(ValidationError, match="图片"):
        FsBotMsgSender(keys=fs_keys).send_post(
            content="正文", image_path=tmp_path / "missing.png"
        )
    mock_post.assert_not_called()


def test_invalid_post_node_prevents_upload(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    bot = FsBotMsgSender(keys=fs_keys)
    with pytest.raises(ValidationError, match="富文本"):
        bot.send_post(
            content=[[{"tag": "text", "text": object()}]], image_path=SAMPLE_IMAGE
        )
    mock_post.assert_not_called()


def test_send_post_none_as_empty(mocker, fs_keys):
    """None 的 title/content 与缺省 "" 等价：可发送图片单段 post，body 不含 title。"""
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response(
        {"code": 0, "msg": "success", "data": {"image_key": "img_only"}}
    )
    bot = FsBotMsgSender(keys=fs_keys)
    assert_fs_response(bot.send_post(title=None, content=None, image_path=SAMPLE_IMAGE))
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["content"]["post"] == {
        "zh_cn": {"content": [[{"tag": "img", "image_key": "img_only"}]]}
    }


def test_send_post_upload_error_stops_send(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 400, "msg": "上传失败"})
    with pytest.raises(ApiException, match="上传失败"):
        FsBotMsgSender(keys=fs_keys).send_post(content="正文", image_path=SAMPLE_IMAGE)
    assert mock_post.call_count == 2
    assert mock_post.call_args.args[0].endswith("/im/v1/images")


def test_bot_send_image(mocker, fs_keys, image_path):
    # 机器人发图片：应用身份上传（im/v1/images 取 image_key）→ webhook 发 msg_type=image；
    # 冷路径依次 3 次 POST：tenant_access_token → 上传 → 发送
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response(
        {"code": 0, "msg": "success", "data": {"image_key": "img_fake_key"}}
    )

    bot = FsBotMsgSender(keys=fs_keys)
    response = bot.send_image(image_path)

    assert_fs_response(response)
    assert mock_post.call_count == 3
    upload_call = mock_post.call_args_list[1]
    assert upload_call.args[0] == "https://open.feishu.cn/open-apis/im/v1/images"
    assert upload_call.kwargs["files"]["image_type"] == (None, "message")
    assert upload_call.kwargs["files"]["image"][0] == "sample_image.png"
    send_call = mock_post.call_args_list[2]
    assert send_call.args[0].endswith("/bot/v2/hook/" + bot.api.webhook_key)
    body = json.loads(send_call.kwargs["data"])
    assert body == {"msg_type": "image", "content": {"image_key": "img_fake_key"}}


@pytest.mark.parametrize("sender_cls", [FsBotMsgSender, FsAppMsgSender])
@pytest.mark.parametrize(
    "invalid", [object(), CustomPath(None), CustomPath(b"image.png")]
)
def test_invalid_image_path_prevents_upload(mocker, fs_keys, sender_cls, invalid):
    mock_post = mocker.patch("requests.post")
    sender = sender_cls(keys=fs_keys)
    with pytest.raises(ValidationError, match="图片"):
        sender.send_image(invalid)
    mock_post.assert_not_called()


def test_bot_send_image_without_app_credential(mocker, tmp_path):
    # 仅配 webhook_key（无 app_id/app_secret）：抛 ValidationError 且不发请求
    ini = tmp_path / "keys_webhook_only.ini"
    ini.write_text("[fs]\nwebhook_key=whk-only\n", encoding="utf-8")
    keys = Keys(str(ini))

    mock_post = mocker.patch("requests.post")
    bot = FsBotMsgSender(keys=keys)
    with pytest.raises(ValidationError) as exc:
        bot.send_image(SAMPLE_IMAGE)

    assert exc.value.errMsg == bot.errmsgs["app_credential_error"]
    assert mock_post.call_count == 0


def test_bot_msg_sender_webhook_key(mocker):
    # 直接传 webhook_key 时透传到 FsBotApi，覆盖配置文件里的值
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}

    custom_key = "custom-fs-webhook-key-from-sender"
    bot = FsBotMsgSender("pten_keys_example.ini", webhook_key=custom_key)
    bot.send_text(content="hello")

    # webhook_key 经 FsBotApi 拼进 URL 路径，且为传入值而非配置文件里的值
    request_url = mock_post.call_args.args[0]
    assert request_url.endswith(f"/bot/v2/hook/{custom_key}")


def test_app_msg_sender(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 0, "msg": "success"})

    app = FsAppMsgSender(keys=fs_keys)
    response = app.send_text("hello world from app", receive_id="ou_test")

    assert_fs_response(response)
    # 发往 im/v1/messages，receive_id_type 默认 open_id
    assert mock_post.call_args.args[0] == (
        "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id"
    )
    # im 接口要求 content 为 JSON 字符串
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body == {
        "receive_id": "ou_test",
        "msg_type": "text",
        "content": '{"text": "hello world from app"}',
    }
    # 鉴权头由 FsCorpApi 自动携带
    assert mock_post.call_args.kwargs["headers"]["Authorization"] == "Bearer t-fake"


def test_app_msg_sender_receive_id_type(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 0, "msg": "success"})

    app = FsAppMsgSender(keys=fs_keys)
    response = app.send_text(
        "hello group", receive_id="oc_test", receive_id_type="chat_id"
    )

    assert_fs_response(response)
    # receive_id_type 作为查询参数替换进 URL
    assert mock_post.call_args.args[0].endswith(
        "im/v1/messages?receive_id_type=chat_id"
    )


def test_app_msg_send_card(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 0, "msg": "success"})

    app = FsAppMsgSender(keys=fs_keys)
    response = app.send_card(
        title="飞书卡片", content="**hello** world", receive_id="ou_test"
    )

    assert_fs_response(response)
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["msg_type"] == "interactive"
    # 卡片整体序列化进 content
    card = json.loads(body["content"])
    assert card["header"]["title"]["content"] == "飞书卡片"
    assert card["elements"][0]["text"]["content"] == "**hello** world"


def test_app_msg_sender_default_receive_id(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 0, "msg": "success"})

    app = FsAppMsgSender(keys=fs_keys)
    # 未显式传 receive_id 时回退 [fs] 配置的默认接收者
    response = app.send_text("hello default receiver")

    assert_fs_response(response)
    assert mock_post.call_args.args[0].endswith(
        "im/v1/messages?receive_id_type=open_id"
    )
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["receive_id"] == fs_keys.get_key("fs", "receive_id")


def test_app_msg_sender_default_receive_id_type(mocker, tmp_path):
    # 默认接收者是群聊时，[fs] 可一并配置 receive_id_type
    ini = tmp_path / "keys_chat_default.ini"
    ini.write_text(
        "[fs]\napp_id=cli_x\napp_secret=s\n"
        "receive_id=oc_default_group\nreceive_id_type=chat_id\n",
        encoding="utf-8",
    )
    keys = Keys(str(ini))
    keys.TOKEN_PATH = tmp_path / "pten_token.json"

    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 0, "msg": "success"})

    app = FsAppMsgSender(keys=keys)
    response = app.send_text("hello group")

    assert_fs_response(response)
    assert mock_post.call_args.args[0].endswith(
        "im/v1/messages?receive_id_type=chat_id"
    )
    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["receive_id"] == "oc_default_group"


def test_app_msg_sender_no_receive_id(mocker, fs_keys_no_receiver):
    mock_post = mocker.patch("requests.post")

    app = FsAppMsgSender(keys=fs_keys_no_receiver)

    # 既没有传参也没有配置默认接收者：不发请求，直接抛 ValidationError
    with pytest.raises(ValidationError) as exc:
        app.send_text("hello world")
    assert exc.value.errMsg == app.errmsgs["receive_id_error"]
    assert mock_post.call_count == 0


def test_app_send_image(mocker, fs_keys, image_path):
    # 应用身份发图片：上传（im/v1/images 取 image_key）→ MESSAGE_SEND，content 为 JSON 字符串；
    # 冷路径依次 3 次 POST：tenant_access_token → 上传 → 发送
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response(
        {"code": 0, "msg": "success", "data": {"image_key": "img_fake_key"}}
    )

    app = FsAppMsgSender(keys=fs_keys)
    response = app.send_image(image_path, receive_id="ou_target")

    assert_fs_response(response)
    assert mock_post.call_count == 3
    upload_call = mock_post.call_args_list[1]
    assert upload_call.args[0] == "https://open.feishu.cn/open-apis/im/v1/images"
    assert upload_call.kwargs["files"]["image_type"] == (None, "message")
    assert upload_call.kwargs["files"]["image"][0] == "sample_image.png"
    send_call = mock_post.call_args_list[2]
    assert send_call.args[0].endswith("im/v1/messages?receive_id_type=open_id")
    body = json.loads(send_call.kwargs["data"])
    assert body["msg_type"] == "image"
    assert body["receive_id"] == "ou_target"
    assert json.loads(body["content"]) == {"image_key": "img_fake_key"}


def test_app_send_image_no_receive_id(mocker, fs_keys_no_receiver):
    # 既没有传参也没有配置默认接收者：抛 ValidationError 且不发任何请求（含上传）
    mock_post = mocker.patch("requests.post")

    app = FsAppMsgSender(keys=fs_keys_no_receiver)
    with pytest.raises(ValidationError) as exc:
        app.send_image(SAMPLE_IMAGE)

    assert exc.value.errMsg == app.errmsgs["receive_id_error"]
    assert mock_post.call_count == 0


def test_app_msg_sender_empty_content(mocker, fs_keys):
    mock_post = mocker.patch("requests.post")

    app = FsAppMsgSender(keys=fs_keys)

    with pytest.raises(ValidationError) as exc:
        app.send_text("", receive_id="ou_test")
    assert exc.value.errMsg == app.errmsgs["text_error"]
    assert mock_post.call_count == 0


def test_send_logs_message_content(mocker, caplog):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}

    bot = FsBotMsgSender("pten_keys_example.ini")
    with caplog.at_level(logging.INFO, logger="pten"):
        response = bot.send_text(content="hello fs log")

    assert_fs_response(response)
    assert "发送飞书机器人消息" in caplog.text
    assert "hello fs log" in caplog.text


def test_app_send_logs_message_content(mocker, caplog, fs_keys):
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = create_fs_mock_response({"code": 0, "msg": "success"})

    app = FsAppMsgSender(keys=fs_keys)
    with caplog.at_level(logging.INFO, logger="pten"):
        response = app.send_text("hello fs app", receive_id="ou_test")

    assert_fs_response(response)
    assert "发送飞书应用消息" in caplog.text
    assert "hello fs app" in caplog.text
    assert "ou_test" in caplog.text


def test_fs_bot_rate_limiter_config():
    # 飞书自定义机器人官方配额：每分钟 100 条且每秒 5 条（不再沿用企微的 20/min）
    bot = FsBotMsgSender("pten_keys_example.ini")
    assert bot.rate_limiter.windows == ((100, 60), (5, 1))


def test_fs_bot_send_waits_on_rate_limiter(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}

    bot = FsBotMsgSender("pten_keys_example.ini")
    mock_wait = mocker.patch.object(bot.rate_limiter, "wait")
    response = bot.send_text(content="hello")

    assert_fs_response(response)
    mock_wait.assert_called_once()


def test_fs_bot_rate_limiter_shared_via_keys():
    # 注入同一 Keys 且 webhook_key 相同时，多个 sender 实例共享同一限速器；
    # 不同 webhook_key 各限各的
    keys = Keys("pten_keys_example.ini")
    bot1 = FsBotMsgSender(keys=keys)
    bot2 = FsBotMsgSender(keys=keys)
    bot3 = FsBotMsgSender(keys=keys, webhook_key="another-fs-webhook-key")
    assert bot1.rate_limiter is bot2.rate_limiter
    assert bot1.rate_limiter is not bot3.rate_limiter


def test_fs_bot_send_text_empty_raises(mocker):
    # 校验失败不再返回 code -1 dict：抛 ValidationError 且不发请求
    mock_post = mocker.patch("requests.post")

    bot = FsBotMsgSender("pten_keys_example.ini")
    with pytest.raises(ValidationError) as exc:
        bot.send_text("")

    assert exc.value.errMsg == bot.errmsgs["text_error"]
    assert mock_post.call_count == 0


def test_fs_bot_send_default_data_not_shared(mocker):
    # 回归：_send 的 data 默认值曾是共享可变 dict，省略调用会跨调用残留键
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}

    bot = FsBotMsgSender("pten_keys_example.ini")
    bot._send(msg_type="text")
    first_body = json.loads(mock_post.call_args.kwargs["data"])
    bot._send(msg_type="interactive")
    second_body = json.loads(mock_post.call_args.kwargs["data"])

    assert first_body == {"msg_type": "text"}
    assert second_body == {"msg_type": "interactive"}
