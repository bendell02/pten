import base64
import json
import logging
from hashlib import md5
from pathlib import Path

import pytest

from pten.base_api import ValidationError
from pten.keys import Keys
from pten.wwmessager import AppMsgSender, BotMsgSender, is_image

from .conftest import assert_ww_response


def test_bot_msg_sender(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    current_dir = Path(__file__).resolve().parent

    response = bot.send_text(content="hello world")
    assert_ww_response(response)

    markdown_content = '<font color="info">Hello world</font>'
    response = bot.send_markdown(markdown_content)
    assert_ww_response(response)

    image_path = str(current_dir) + "/sample_data/sample_image.png"
    response = bot.send_image(image_path)
    assert_ww_response(response)

    voice_path = str(current_dir) + "/sample_data/sample_voice.amr"
    response = bot.send_voice(voice_path)
    assert_ww_response(response)

    title = "中秋节礼品领取"
    description = "今年中秋节公司有豪礼相送"
    link_url = "www.qq.com"
    picurl = "http://res.mail.qq.com/node/ww/wwopenmng/images/independent/doc/test_pic_msg1.png"
    response = bot.send_news(title, description, link_url, picurl)
    assert_ww_response(response)

    file_path = str(current_dir) + "/sample_data/sample_file.txt"
    response = bot.send_file(file_path)
    assert_ww_response(response)


def test_bot_image_bytes(mocker):
    post = mocker.patch("requests.post")
    post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}
    image = (Path(__file__).parent / "sample_data" / "sample_image.png").read_bytes()
    BotMsgSender("pten_keys_example.ini").send_image(image)
    post.assert_called_once()
    body = json.loads(post.call_args.kwargs["data"])
    assert base64.b64decode(body["image"]["base64"]) == image
    assert body["image"]["md5"] == md5(image).hexdigest()


def test_app_image_bytes(mocker, tmp_path):
    get = mocker.patch("requests.get")
    get.return_value.json.return_value = {"errcode": 0, "access_token": "fake_token"}
    post = mocker.patch("requests.post")
    post.return_value.json.return_value = {
        "errcode": 0,
        "errmsg": "ok",
        "media_id": "id",
    }
    keys = Keys("pten_keys_example.ini")
    keys.TOKEN_PATH = tmp_path / "pten_token.json"
    image = b"\xff\xd8\xff\xe0JPEG"
    AppMsgSender(keys=keys).send_image(image, touser=["test"])
    upload, send = post.call_args_list
    assert upload.kwargs["files"]["file"] == ("image.jpg", image)
    assert upload.kwargs["params"] == {"type": "image"}
    body = json.loads(send.kwargs["data"])
    assert body["image"] == {"media_id": "id"}
    assert body["touser"] == "test"


@pytest.mark.parametrize("suffix", [".jpeg", ".JPG", ".JpEg", ".PNG"])
def test_image_path_suffix(tmp_path, suffix):
    path = tmp_path / ("image" + suffix)
    path.write_bytes(b"sample image")
    assert is_image(path)


@pytest.mark.parametrize("sender_cls", [AppMsgSender, BotMsgSender])
def test_invalid_image_prevents_send(mocker, sender_cls):
    sender = sender_cls("pten_keys_example.ini")
    http_call = mocker.patch.object(sender.api, "http_call")
    oversized = b"\xff\xd8\xff" + bytes(2 * 1024 * 1024)
    for image in (None, bytearray(b"invalid"), b"", b"invalid", oversized):
        with pytest.raises(ValidationError):
            sender.send_image(image)
    http_call.assert_not_called()


def test_bot_msg_sender_webhook_key(mocker):
    # 直接传 webhook_key 时透传到 BotApi，覆盖配置文件里的值
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    custom_key = "custom-webhook-key-from-sender"
    bot = BotMsgSender("pten_keys_example.ini", webhook_key=custom_key)
    bot.send_text(content="hello")

    # webhook_key 经 BotApi 替换进 URL，且为传入值而非配置文件里的值
    request_url = mock_post.call_args.args[0]
    assert f"key={custom_key}" in request_url


def test_bot_msg_sender_webhook_key_only(mocker):
    # 只传 webhook_key、不给 keys_filepath：查找链找不到配置文件也能构造并发送
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender(webhook_key="key-without-config")
    bot.send_text(content="hello")

    assert "key=key-without-config" in mock_post.call_args.args[0]


def test_app_msg_sender(mocker):
    mock_get = mocker.patch("requests.get")
    mock_get.return_value.json.return_value = {
        "errcode": 0,
        "errmsg": "ok",
        "access_token": "fake_token",
    }

    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {
        "errcode": 0,
        "errmsg": "ok",
        "chatid": "chatid",
    }

    app = AppMsgSender("pten_keys_example.ini")
    current_dir = Path(__file__).resolve().parent

    response = app.send_text("hello world from app")
    assert_ww_response(response)

    markdown_content = '<font color="info">Hello world</font>'
    response = app.send_markdown(markdown_content)
    assert_ww_response(response)

    image_path = str(current_dir) + "/sample_data/sample_image.png"
    response = app.send_image(image_path)
    assert_ww_response(response)

    voice_path = str(current_dir) + "/sample_data/sample_voice.amr"
    response = app.send_voice(voice_path)
    assert_ww_response(response)

    video_path = str(current_dir) + "/sample_data/sample_video.mp4"
    response = app.send_video(video_path)
    assert_ww_response(response)

    title = "中秋节礼品领取"
    description = "今年中秋节公司有豪礼相送"
    link_url = "www.qq.com"
    picurl = "http://res.mail.qq.com/node/ww/wwopenmng/images/independent/doc/test_pic_msg1.png"
    response = app.send_news(title, description, link_url, picurl)
    assert_ww_response(response)

    file_path = str(current_dir) + "/sample_data/sample_file.txt"
    response = app.send_file(file_path)
    assert_ww_response(response)

    title = "Hello"
    image_path = str(current_dir) + "/sample_data/sample_image.png"
    content = '<a href="https://www.qq.com">Hello World</a>'
    author = "author"
    content_source_url = "https://www.qq.com"
    digest = "description"
    response = app.send_mpnews(
        title, image_path, content, author, content_source_url, digest
    )
    assert_ww_response(response)

    title = "Hello"
    description = "description"
    url = "https://www.qq.com"
    response = app.send_card(title, description, url, touser=["PengYong"])
    assert_ww_response(response)

    name = "chatid"
    owner = "owner"
    userlist = ["user1", "user2"]
    chatid = "chatid"
    show_chat = True
    response = app.create_chat(name, owner, userlist, chatid, show_chat)
    assert_ww_response(response)

    chatid = "chatid"
    response = app.send_text(content="hello world from app", chatid=chatid)
    assert_ww_response(response)


def test_send_template_card(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    sender = BotMsgSender("pten_keys_example.ini")  # or sender = AppMsgSender()

    # template_card_text_notice
    template_card = {
        "card_type": "text_notice",
        "source": {
            "icon_url": "https://wework.qpic.cn/wwpic/252813_jOfDHtcISzuodLa_1629280209/0",
            "desc": "企业微信",
            "desc_color": 0,
        },
        "main_title": {
            "title": "欢迎使用企业微信",
            "desc": "您的好友正在邀请您加入企业微信",
        },
        "emphasis_content": {"title": "100", "desc": "数据含义"},
        "sub_title_text": "下载企业微信还能抢红包！",
        "card_action": {"type": 1, "url": "https://work.weixin.qq.com/?from=openApi"},
    }
    response = sender.send_template_card(template_card)
    assert_ww_response(response)

    # template_card_news_notice
    template_card = {
        "card_type": "news_notice",
        "source": {
            "icon_url": "https://wework.qpic.cn/wwpic/252813_jOfDHtcISzuodLa_1629280209/0",
            "desc": "企业微信",
            "desc_color": 0,
        },
        "main_title": {
            "title": "欢迎使用企业微信",
            "desc": "您的好友正在邀请您加入企业微信",
        },
        "card_image": {
            "url": "https://wework.qpic.cn/wwpic/354393_4zpkKXd7SrGMvfg_1629280616/0",
            "aspect_ratio": 2.25,
        },
        "image_text_area": {
            "type": 1,
            "url": "https://work.weixin.qq.com",
            "title": "欢迎使用企业微信",
            "desc": "您的好友正在邀请您加入企业微信",
            "image_url": "https://wework.qpic.cn/wwpic/354393_4zpkKXd7SrGMvfg_1629280616/0",
        },
        "vertical_content_list": [
            {"title": "惊喜红包等你来拿", "desc": "下载企业微信还能抢红包！"}
        ],
        "horizontal_content_list": [
            {"keyname": "邀请人", "value": "张三"},
            {
                "keyname": "企微官网",
                "value": "点击访问",
                "type": 1,
                "url": "https://work.weixin.qq.com/?from=openApi",
            },
        ],
        "jump_list": [
            {
                "type": 1,
                "url": "https://work.weixin.qq.com/?from=openApi",
                "title": "企业微信官网",
            }
        ],
        "card_action": {"type": 1, "url": "https://work.weixin.qq.com/?from=openApi"},
    }
    response = sender.send_template_card(template_card)
    assert_ww_response(response)


def test_send_logs_message_content(mocker, caplog):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    with caplog.at_level(logging.INFO, logger="pten"):
        response = bot.send_text(content="hello log")

    assert_ww_response(response)
    assert "发送机器人消息" in caplog.text
    assert "hello log" in caplog.text


def test_send_logs_masks_binary_fields(mocker, caplog):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    current_dir = Path(__file__).resolve().parent
    with caplog.at_level(logging.INFO, logger="pten"):
        response = bot.send_image(str(current_dir) + "/sample_data/sample_image.png")

    assert_ww_response(response)
    # base64 图片与 md5 不落日志，只记占位符
    assert '"base64": "<略>"' in caplog.text
    assert '"md5": "<略>"' in caplog.text


def test_send_logs_truncates_long_content(mocker, caplog):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    long_content = "报" * 600
    with caplog.at_level(logging.INFO, logger="pten"):
        response = bot.send_text(content=long_content)

    assert_ww_response(response)
    # 超长内容截断，正文不完整出现在日志里
    assert long_content not in caplog.text
    assert "...<共 " in caplog.text


def test_app_send_logs_message_content(mocker, caplog):
    mock_get = mocker.patch("requests.get")
    mock_get.return_value.json.return_value = {
        "errcode": 0,
        "errmsg": "ok",
        "access_token": "fake_token",
    }
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    app = AppMsgSender("pten_keys_example.ini")
    with caplog.at_level(logging.INFO, logger="pten"):
        response = app.send_text("hello from app", touser=["user1"])

    assert_ww_response(response)
    assert "发送应用消息" in caplog.text
    assert "hello from app" in caplog.text
    assert "user1" in caplog.text


def test_bot_rate_limiter_config():
    # 企业微信机器人配额：每分钟 20 条
    bot = BotMsgSender("pten_keys_example.ini")
    assert bot.rate_limiter.windows == ((20, 60),)


def test_bot_send_waits_on_rate_limiter(mocker):
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    mock_wait = mocker.patch.object(bot.rate_limiter, "wait")
    response = bot.send_text(content="hello")

    assert_ww_response(response)
    # _send 在发请求前经限速器等待
    mock_wait.assert_called_once()


def test_bot_rate_limiter_shared_via_keys():
    # 服务端配额按 webhook_key 计数而非按客户端实例：注入同一 Keys 且
    # webhook_key 相同时，多个 sender 实例共享同一限速器；不同 key 各限各的
    keys = Keys("pten_keys_example.ini")
    bot1 = BotMsgSender(keys=keys)
    bot2 = BotMsgSender(keys=keys)
    bot3 = BotMsgSender(keys=keys, webhook_key="another-webhook-key")
    assert bot1.rate_limiter is bot2.rate_limiter
    assert bot1.rate_limiter is not bot3.rate_limiter


def test_send_text_empty_content_raises(mocker):
    # 校验失败不再返回自造 errcode 404 dict：抛 ValidationError 且不发请求
    mock_post = mocker.patch("requests.post")

    bot = BotMsgSender("pten_keys_example.ini")
    with pytest.raises(ValidationError) as exc:
        bot.send_text("")

    assert exc.value.errMsg == bot.errmsgs["text_error"]
    assert mock_post.call_count == 0


def test_send_default_data_not_shared(mocker):
    # 回归：_send 的 data 默认值曾是共享可变 dict，省略调用会跨调用残留键
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    bot._send(msg_type="text")
    first_body = json.loads(mock_post.call_args.kwargs["data"])
    bot._send(msg_type="image")
    second_body = json.loads(mock_post.call_args.kwargs["data"])

    assert first_body == {"msgtype": "text"}
    assert second_body == {"msgtype": "image"}


def test_send_text_mentioned_lists_default_to_empty(mocker):
    # mentioned_list 默认值改 None 后消息体里仍是 []，线上格式不变
    mock_post = mocker.patch("requests.post")
    mock_post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}

    bot = BotMsgSender("pten_keys_example.ini")
    bot.send_text("hello")

    body = json.loads(mock_post.call_args.kwargs["data"])
    assert body["text"]["mentioned_list"] == []
    assert body["text"]["mentioned_mobile_list"] == []


def test_create_chat_requires_two_users(mocker):
    # userlist 默认 None 归一为 []：人数不足抛 ValidationError 且不发请求
    mock_post = mocker.patch("requests.post")

    app = AppMsgSender("pten_keys_example.ini")
    with pytest.raises(ValidationError):
        app.create_chat(name="n", owner="o")
    assert mock_post.call_count == 0
