"""需要真实凭证（pten_keys.ini）的集成测试用例汇总。"""

import configparser
import datetime
import struct
import threading
import time
import zlib

import pytest
from apscheduler.schedulers.blocking import BlockingScheduler
from lunardate import LunarDate

from pten import fs_api, logger
from pten.fs_api import FsBotApi, FsCorpApi
from pten.fs_bitable import FsBitable
from pten.fs_messager import FsAppMsgSender, FsBotMsgSender
from pten.keys import Keys
from pten.notice import LLM, Birthday, Weather
from pten.tools import Box, Choice, Image, Jev, Noul, Score
from pten.wwapi import BOT_API_TYPE, BotApi
from pten.wwcrypt import WXBizMsgCrypt
from pten.wwmessager import BotMsgSender

from .conftest import assert_fs_response, enable_long_time_tests, use_real_keys


def _real_client_or_skip(factory, *args, **kwargs):
    """构造对象；配置缺失（文件找不到/缺段缺键）时跳过，其它异常照常抛出。

    Keys 查找链中没有任何文件、或文件里缺对应段/键时，构造会抛
    FileNotFoundError / configparser.Error——这是“环境未配置”，应 skip；
    LLM 类把配置不全（缺 base_url/api_key/model）转成 ValueError，故一并捕获；
    其它异常（代码回归、网络、鉴权失败等）应照常抛出，不被吞掉。
    """
    try:
        return factory(*args, **kwargs)
    except (FileNotFoundError, configparser.Error, ValueError) as e:
        pytest.skip(f"Keys config unavailable: {e}")


# ---------------------------------------------------------------------------
# test_wwapi.py —— 企业微信 Bot webhook
# ---------------------------------------------------------------------------
def test_ww_bot_api():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    api = BotApi()
    response = api.http_call(
        BOT_API_TYPE["WEBHOOK_SEND"],
        {"msgtype": "text", "text": {"content": "hello from bot"}},
    )
    assert response["errcode"] == 0
    assert response["errmsg"] == "ok"


def test_ww_bot_msg_sender_webhook_key():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    # 直接传 webhook_key（key 取自真实配置文件，也可自行输入）
    try:
        webhook_key = Keys().get_bot_weebhook_key("ww")
    except (FileNotFoundError, configparser.Error) as e:
        pytest.skip(f"Keys config unavailable: {e}")

    bot = BotMsgSender(webhook_key=webhook_key)
    response = bot.send_text("hello from bot via webhook_key")
    assert response["errcode"] == 0
    assert response["errmsg"] == "ok"


# ---------------------------------------------------------------------------
# test_wwcrypt.py —— 回调消息加解密（依赖真实 corpid / app_token / app_aes_key）
# ---------------------------------------------------------------------------
@pytest.fixture()
def wwcpt():
    try:
        keys = Keys()
        CORP_ID = keys.get_key("ww", "corpid")
        API_TOKEN = keys.get_key("ww", "app_token")
        API_AES_KEY = keys.get_key("ww", "app_aes_key")
    except (FileNotFoundError, configparser.Error) as e:
        pytest.skip(f"Keys config unavailable: {e}")

    wwcpt = WXBizMsgCrypt(API_TOKEN, API_AES_KEY, CORP_ID)
    return wwcpt


def test_ww_VerifyURL(wwcpt):
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    msg_signature = "fa256ca984aa648c058fe106d9fb766cb5271299"
    timestamp = "1740712860"
    nonce = "1741290221"
    echostr = "ZiukUpbK6YHaHAQ2FFKciqqehcgztxpA0qd4PHf4jCS/xZ4Yw0IF+utac04PF4HqB7bKNF+7h1qsaZRKUjoZWA=="
    echo_str_expected = b"7805676074021366686"
    ret, echo_str_decrypted = wwcpt.VerifyURL(msg_signature, timestamp, nonce, echostr)
    assert ret == 0
    assert echo_str_decrypted == echo_str_expected


def test_ww_DecryptMsg(wwcpt):
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    sPostData = "<xml><ToUserName><![CDATA[wwdb36ffe501dc44ba]]></ToUserName><Encrypt><![CDATA[Lc2M6ZsoQ08Us9UdegINhn4NOAj64Rtecn8onJ544OsSgkLX5O16XqtnO0xkc0cE3fzgy5vXZd/CZPtmAJlXaR1qfIINKm+w3J8LP17WnuD98MvkwHO5Vje1n69GouXU+fYujCtsd2TM8L7exzuooJXJao1mqpvUqHMUArvRvo+XVcyXSbBhWB+rzj8zcVSwu4JSzPxwdqVk2Q3GNVVxaDw8DfH0nhivjEeLdlD0IaDCw2pNn62lLpHZvZ52T+AV1HvIj+OZ4QvQ6cw3Ntr9gtpAuaA/HQbqXNT7pYCUss4KqmFAGjkVAH88ceF5iL7DrI4oPTTTzZ43DD3YK07bRdJU7w5j/H+b2oRFru8Q+RQFnh+jsTQIGR39gWHRr1qYJZr8ixeKuA2OZYLe84yRkhZA8EFUdUwIgW9lPyDK4Ew=]]></Encrypt><AgentID><![CDATA[1000005]]></AgentID></xml>"
    msg_signature = "89ab6f020ae9cf2792f04e6b535f92806dcaee14"
    timestamp = "1740718337"
    nonce = "1741092583"
    ret, sMsg = wwcpt.DecryptMsg(sPostData, msg_signature, timestamp, nonce)
    sMsg_expected = b"<xml><ToUserName><![CDATA[wwdb36ffe501dc44ba]]></ToUserName><FromUserName><![CDATA[PengYong]]></FromUserName><CreateTime>1740718337</CreateTime><MsgType><![CDATA[text]]></MsgType><Content><![CDATA[hello]]></Content><MsgId>7476328330859679818</MsgId><AgentID>1000005</AgentID></xml>"

    assert ret == 0
    assert sMsg == sMsg_expected


# ---------------------------------------------------------------------------
# test_notice.py —— LLM / 天气 / 生日定时提醒
# ---------------------------------------------------------------------------
def test_llm_real():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    llm = _real_client_or_skip(LLM)
    content = llm.get_completion("你好")
    print(content)
    assert content != ""


def test_jev_real():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    jev = _real_client_or_skip(Jev)
    ticket = "Hi, I've been trying to connect my Stripe account for 3 days and the integration keeps failing. I'm losing sales. Please help ASAP."
    questions = {
        "is_urgent": Noul(
            instructions="The message conveys urgency or time-sensitivity",
        ),
        "department": Choice(
            instructions="Which team should handle this",
            criteria={
                "billing": "Payment or subscription issues",
                "technical": "Bugs or integration problems",
                "sales": "Pricing or account questions",
            },
        ),
        "frustration": Score(
            instructions="How frustrated the customer appears",
            criteria=[
                "Calm, just stating facts",
                "Frustrated but civil",
                "Very angry, strong language",
            ],
        ),
    }
    response = jev.ask(ticket, questions)
    answers = response.answers
    assert answers["department"].choice in {"billing", "technical", "sales"}
    assert 0 <= answers["frustration"].score <= 2  # 3 个等级 → 0~2
    assert 0 <= answers["is_urgent"].noul <= 1
    print("is_urgent:", response.answers["is_urgent"].noul)
    print("department:", response.answers["department"].choice)
    print("frustration:", response.answers["frustration"].score)


def _box_png():
    """生成 128x128 的 PNG：白底，正中央 64x64 红色方块（占 1/4~3/4）。

    纯 stdlib（zlib + struct）手工打包 PNG，供 Box 真实测试用，
    目标位置已知，便于校验返回的框比例是否合理。
    """
    width = height = 128

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    row_white = b"\x00" + b"\xff\xff\xff" * width
    # 每行像素前须置一个 filter 字节 0；红方块占列 32~96、行 32~96
    row_marked = (
        b"\x00" + b"\xff\xff\xff" * 32 + b"\xff\x00\x00" * 64 + b"\xff\xff\xff" * 32
    )
    raw = b"".join(row_marked if 32 <= y < 96 else row_white for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_jev_box_real():
    # Box 真实调用：定位合成图片里的红色方块（pten 应自动带 images 请求头）
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    jev = _real_client_or_skip(Jev)
    questions = {
        "square_visible": Noul(instructions="Is there a red square in `photo`?"),
        "square": Box(instructions="the red square in `photo`"),
    }
    response = jev.ask({"photo": Image(_box_png())}, questions)
    answers = response.answers
    assert 0 <= answers["square_visible"].noul <= 1

    box = answers["square"].box
    for edge in ("top", "bottom", "left", "right"):
        assert 0 <= getattr(box, edge) <= 1
    assert box.left < box.right  # 左右、上下边各为图片宽高比例，顺序固定
    assert box.top < box.bottom
    print("square_visible:", answers["square_visible"].noul)
    print("square box:", box.top, box.right, box.bottom, box.left)
    print("square confidence:", answers["square"].confidence)


def test_ww_weather_report():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    weather = Weather()
    bot = BotMsgSender()
    weather.set_report_func(bot.send_text)
    weather.add_city("深圳", "Shenzhen")
    weather.add_city("九江", "Jiujiang")
    weather.add_city("吉安", "Jian")
    weather.report_weather()


def test_ww_birthday():
    if not enable_long_time_tests:
        pytest.skip("enable_long_time_tests is False")

    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    scheduler = BlockingScheduler()
    birthday = Birthday()
    birthday.set_scheduler(scheduler)
    bot = BotMsgSender()
    birthday.set_report_func(bot.send_text)

    now = datetime.datetime.now()
    lunar_date = LunarDate.fromSolarDate(now.year, now.month, now.day)
    birthday.add_lunar_schedule(
        lunar_date.month,
        lunar_date.day,
        now.hour,
        now.minute + 1,
        who="test_luar_date",
    )

    birthday.add_solar_schedule(
        now.month, now.day, now.hour, now.minute + 1, who="test_solar_date"
    )

    def stop_scheduler():
        sleep_seconds = 61
        logger.warning(f"Scheduler will stop after {sleep_seconds} seconds")
        time.sleep(sleep_seconds)
        scheduler.shutdown(wait=False)

    stop_thread = threading.Thread(target=stop_scheduler)
    stop_thread.start()

    scheduler.start()


# ---------------------------------------------------------------------------
# test_fs_api.py —— 飞书 tenant_access_token
# ---------------------------------------------------------------------------
def test_fs_tenant_access_token():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    api = _real_client_or_skip(FsCorpApi)
    token = api.get_access_token()
    # 飞书的 tenant_access_token 以 t- 开头
    assert token and token.startswith("t-")


def test_fs_bot_api():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    api = FsBotApi()
    response = api.http_call(
        fs_api.BOT_API_TYPE["WEBHOOK_SEND"],
        {"msg_type": "text", "content": {"text": "hello from bot"}},
    )
    print(response)
    assert_fs_response(response)


# ---------------------------------------------------------------------------
# test_fs_messager.py —— 飞书机器人卡片 / 应用消息
# ---------------------------------------------------------------------------
def test_fs_bot_send_card():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bot = _real_client_or_skip(FsBotMsgSender)

    response = bot.send_card(
        title="飞书卡片",
        content="**hello** world for pytest\n\n[https://www.baidu.com](https://www.baidu.com)",
        template="red",
    )
    print(response)
    assert_fs_response(response)


def test_fs_bot_send_image(tmp_path):
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bot = _real_client_or_skip(FsBotMsgSender)
    image_path = tmp_path / "pten_bot_test_image.png"
    image_path.write_bytes(_box_png())

    response = bot.send_image(image_path)
    print(response)
    assert_fs_response(response)


def test_fs_bot_send_post(tmp_path):
    """通过飞书群机器人发送一条包含标题、文字和本地图片的富文本消息。"""
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bot = _real_client_or_skip(FsBotMsgSender)
    image_path = tmp_path / "pten_bot_post.png"
    image_path.write_bytes(_box_png())

    response = bot.send_post(
        title="pten 飞书富文本测试",
        content="这段文字和下方的测试图片应显示在同一条消息中。",
        image_path=image_path,
    )
    assert_fs_response(response)


def test_fs_bot_msg_sender_webhook_key():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    # 直接传 webhook_key（key 取自真实配置文件，也可自行输入）
    try:
        webhook_key = Keys().get_bot_weebhook_key("fs")
    except (FileNotFoundError, configparser.Error) as e:
        pytest.skip(f"Keys config unavailable: {e}")

    bot = FsBotMsgSender(webhook_key=webhook_key)
    response = bot.send_text("hello from bot via webhook_key")
    print(response)
    assert_fs_response(response)


def test_fs_app_msg_sender():
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    app = _real_client_or_skip(FsAppMsgSender)
    response = app.send_text("hello world from app")
    print(response)
    assert_fs_response(response)


def test_fs_app_msg_sender_image(tmp_path):
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    app = _real_client_or_skip(FsAppMsgSender)
    image_path = tmp_path / "pten_test_image.png"
    image_path.write_bytes(_box_png())

    response = app.send_image(image_path)
    print(response)
    assert_fs_response(response)


# ---------------------------------------------------------------------------
# test_fs_bitable.py —— 飞书多维表格真实接口
# ---------------------------------------------------------------------------
@pytest.fixture()
def fs_bitable_real():
    """构造真实凭证的 FsBitable；配置缺失时跳过，其它异常照常抛出。"""
    return _real_client_or_skip(FsBitable)


def _bitable_ids(bitable, *options):
    """从 [fs_bitable] 段读取真实资源 ID，未配置该段则跳过。"""
    try:
        keys = bitable.keys.get_keys("fs_bitable", list(options))
    except configparser.Error:
        pytest.skip("[fs_bitable] not configured in pten_keys.ini")
    return keys.values()


def test_fs_bitable_crud_chain(fs_bitable_real):
    """用真实凭证跑通多维表格的 4 个写操作。

    依次执行：创建多维表格 → 新增数据表 → 新增记录 → 删除记录，每步断言成功并提取下一步所需的 ID。
    注意：创建出的多维表格 app 与数据表不会被清理（删除 app 走云文档接口，超出本次范围），
    故 app 名带时间戳便于事后人工识别与清理。
    """
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real
    ts = time.strftime("%Y%m%d%H%M%S")

    # 1. 创建多维表格（含一张空数据表）
    resp = bitable.create_app(name=f"pten_autotest_{ts}")
    assert_fs_response(resp)
    app = resp["data"]["app"]
    app_token = app["app_token"]
    assert app_token
    print(f"[bitable] created app: {app.get('url')} (app_token={app_token})")

    # 2. 新增一个数据表（首字段为文本索引字段）
    resp = bitable.create_table(
        app_token=app_token,
        name=f"autotest_{ts}",
        fields=[{"field_name": "名称", "type": 1}],
    )
    assert_fs_response(resp)
    table_id = resp["data"]["table_id"]
    assert table_id
    print(f"[bitable] created table: table_id={table_id}")

    # 3. 新增一条记录
    resp = bitable.create_record(
        app_token=app_token,
        table_id=table_id,
        fields={"名称": f"record_{ts}"},
    )
    assert_fs_response(resp)
    record_id = resp["data"]["record"]["record_id"]
    assert record_id
    print(f"[bitable] created record: record_id={record_id}")

    # 4. 删除该记录
    resp = bitable.delete_record(
        app_token=app_token, table_id=table_id, record_id=record_id
    )
    assert_fs_response(resp)
    assert resp["data"]["deleted"] is True
    print(f"[bitable] deleted record: record_id={record_id}")


def test_fs_bitable_list_tables(fs_bitable_real):
    """列出数据表：新建一张表后，list_tables 的结果应包含该 table_id。"""
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real

    # 依赖已有的 app_token 与 table_id，确保 list_tables 能返回该 table_id
    app_token, table_id = _bitable_ids(bitable, "app_token", "table_id")

    resp = bitable.list_tables(app_token=app_token)
    assert_fs_response(resp)
    table_ids = [t["table_id"] for t in resp["data"].get("items", [])]
    assert table_id in table_ids
    print(f"[bitable] list_tables: {table_ids}")


def test_fs_bitable_list_fields(fs_bitable_real):
    """列出字段：对预置数据表调用 list_fields，应返回包含「名称」字段的字段清单。"""
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real

    # 依赖已有的 app_token 与 table_id（同 list_tables，表内须含「名称」字段）
    app_token, table_id = _bitable_ids(bitable, "app_token", "table_id")

    resp = bitable.list_fields(app_token=app_token, table_id=table_id)
    assert_fs_response(resp)
    items = resp["data"].get("items", [])
    assert items, "list_fields 返回的字段列表为空"
    # 每项应含字段名 / 类型 / 字段 ID
    for field in items:
        assert "field_name" in field
        assert "type" in field
        assert "field_id" in field
    field_names = [f["field_name"] for f in items]
    # add_record / update_record 用例均向「名称」字段写值，此处校验该字段确实存在
    assert "名称" in field_names
    print(f"[bitable] list_fields: {field_names}")


def test_fs_bitable_validate_record_fields(fs_bitable_real):
    """字段预校验：对预置数据表，已知字段「名称」应通过；未知字段应抛 ValueError。"""
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real

    app_token, table_id = _bitable_ids(bitable, "app_token", "table_id")

    # 已知可写字段：校验通过，返回空列表（默认 raise_on_error=True 也不抛错）
    issues = bitable.validate_record_fields(
        app_token=app_token, table_id=table_id, fields={"名称": "x"}
    )
    assert issues == []

    # 未知字段：校验不过，抛 ValueError
    with pytest.raises(ValueError):
        bitable.validate_record_fields(
            app_token=app_token, table_id=table_id, fields={"不存在的字段": "x"}
        )
    print("[bitable] validate_record_fields: pass")


def test_fs_bitable_delete_table(fs_bitable_real):
    """删除数据表：新建一张表后 delete_table 应成功。

    app 创建时自带一张默认表，故删自建表不会触发“多维表格中只剩最后一张表时不允许删除”。
    """
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real

    # 依赖已有的 app_token 与待删 table_id，确保 delete_table 能成功
    app_token, table_id = _bitable_ids(bitable, "app_token", "delete_table_id")

    resp = bitable.delete_table(app_token=app_token, table_id=table_id)
    assert_fs_response(resp)
    print(f"[bitable] delete_table: table_id={table_id}")


def test_fs_bitable_add_record(fs_bitable_real):
    """新增记录：新建表与记录后，create_record 应返回新的 record_id。"""
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real

    # 依赖已有的 app_token 与 table_id，确保 create_record 能成功
    app_token, table_id = _bitable_ids(bitable, "app_token", "table_id")

    ts = time.strftime("%Y%m%d%H%M%S")
    resp = bitable.create_record(
        app_token=app_token, table_id=table_id, fields={"名称": f"record_{ts}"}
    )
    assert_fs_response(resp)
    record_id = resp["data"]["record"]["record_id"]
    assert record_id
    print(f"[bitable] create_record: record_id={record_id}")


def test_fs_bitable_update_record(fs_bitable_real):
    """更新记录：新建表与记录后，update_record 应返回同一 record_id（增量更新）。"""
    if not use_real_keys:
        pytest.skip("use_real_keys is False")

    bitable = fs_bitable_real

    # 依赖已有的 app_token、table_id 与 record_id，确保 update_record 能成功
    app_token, table_id, record_id = _bitable_ids(
        bitable, "app_token", "table_id", "record_id"
    )

    ts = time.strftime("%Y%m%d%H%M%S")

    resp = bitable.update_record(
        app_token=app_token,
        table_id=table_id,
        record_id=record_id,
        fields={"名称": f"updated_{ts}"},
    )
    assert_fs_response(resp)
    assert resp["data"]["record"]["record_id"] == record_id
    print(f"[bitable] update_record: record_id={record_id}")
