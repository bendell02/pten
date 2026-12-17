from pten.utils import brief_for_log, brief_text, mask_args, mask_url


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
