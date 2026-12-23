"""pten.gui.app
~~~~~~~~~~~~~~

NiceGUI 页面装配：机器人消息发送（企业微信 ``/``、飞书 ``/feishu``），
每页只有 webhook_key（密码样式，缺省预填配置）、消息内容、发送按钮三件组件。

本模块与 ``__main__.py`` 是 gui 子包里仅有的依赖 nicegui 的地方，
发送直接调 ``BotMsgSender`` / ``FsBotMsgSender`` 并显式传 ``webhook_key``。
"""

import os

from nicegui import run, ui

from ..base_api import ApiException, ValidationError
from ..fs_messager import FsBotMsgSender
from ..keys import Keys
from ..wwmessager import BotMsgSender
from . import mask_webhook_key

# GUI 缺省监听端口：电话键盘上 pten 的按键序列（p=7, t=8, e=3, n=6），避开常见开发端口
DEFAULT_GUI_PORT = 7836

# sender 缓存：同一 webhook key 复用同一实例，避免重复读配置与初始化
_senders = {}


def get_sender(sender_cls, webhook_key):
    """取 webhook key 对应的机器人 sender（按 ``(类, key)`` 缓存）。"""
    cache_key = (sender_cls, webhook_key)
    if cache_key not in _senders:
        _senders[cache_key] = sender_cls(webhook_key=webhook_key)
    return _senders[cache_key]


def default_webhook_key(section):
    """从配置文件预填 webhook key（读不到配置时给空串，页面靠手填）。"""
    try:
        return Keys().get_bot_weebhook_key(section) or ""
    except Exception:
        return ""


def run_app():
    """启动 GUI（本地浏览器自动打开；端口可用环境变量 ``PTEN_GUI_PORT`` 覆盖）。"""
    try:
        port = int(os.environ.get("PTEN_GUI_PORT") or DEFAULT_GUI_PORT)
    except ValueError:
        port = DEFAULT_GUI_PORT
    ui.run(
        title="pten 控制台",
        host="127.0.0.1",
        port=port,
        show=True,
        reload=False,
    )


def bot_page(title, section, sender_cls):
    """机器人发送页装配（企业微信 / 飞书两页共用）。"""
    with ui.column().classes("w-full max-w-3xl mx-auto gap-4"):
        ui.label(title).classes("text-h4")
        with ui.row().classes("gap-6"):
            ui.link("企业微信机器人", "/")
            ui.link("飞书机器人", "/feishu")
        key_input = ui.input(
            "webhook_key",
            value=default_webhook_key(section),
            password=True,
            password_toggle_button=True,
        ).classes("w-full")
        content_input = (
            ui.textarea("要发送的内容", value="").classes("w-full").props("autogrow")
        )

        send_button = ui.button("发送", icon="send")

        async def do_send():
            key = key_input.value.strip()
            content = content_input.value.strip()
            if not key or not content:
                ui.notify("请先填写 webhook_key 和要发送的内容", type="warning")
                return
            try:
                # 发送是阻塞 HTTP 调用（限速时最长睡 ~60s），放线程池避免卡住事件循环
                await run.io_bound(get_sender(sender_cls, key).send_text, content)
            except ValidationError as exc:
                info = f"参数校验失败: {exc.errMsg}"
                ui.notify(info, type="warning")
            except ApiException as exc:
                info = f"厂商返回错误: errcode {exc.errCode}, {exc.errMsg}"
                ui.notify(info, type="warning")
            except Exception as exc:
                masked = mask_webhook_key(str(exc))
                ui.notify(f"发送失败: {masked}", type="negative")
            else:
                ui.notify("发送成功", type="positive")

        send_button.on_click(do_send)


@ui.page("/")
def ww_page():
    """企业微信机器人发送页。"""
    bot_page("企业微信机器人", "ww", BotMsgSender)


@ui.page("/feishu")
def fs_page():
    """飞书机器人发送页。"""
    bot_page("飞书机器人", "fs", FsBotMsgSender)
