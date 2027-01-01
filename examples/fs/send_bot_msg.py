"""飞书机器人（webhook）发消息示例。

运行前提：[fs] 配置 webhook_key，或构造时直接传入 webhook_key；
        send_image 和带图片的 send_post 还需 [fs] 配置 app_id、app_secret。
运行方式：python examples/fs/send_bot_msg.py
"""

from pathlib import Path

from pten.fs_messager import FsBotMsgSender

if __name__ == "__main__":
    # 不传参数时按查找链定位配置文件：
    # PTEN_KEYS_FILE 环境变量 → ./pten_keys.ini → ~/.pten/pten_keys.ini
    bot = FsBotMsgSender()

    # 不发本地图片时（文本/富文本/卡片）可直接传入 webhook_key：
    # bot = FsBotMsgSender(webhook_key="your-webhook-key")

    # 文本消息
    response = bot.send_text("hello from pten")
    print(response)

    # 卡片消息(interactive)；template 为头部配色，默认 blue，
    # 可选 red/orange/yellow/green/indigo/grey 等，content 支持 lark_md 语法
    response = bot.send_card(
        title="构建通知", content="**build #123** 成功", template="green"
    )
    print(response)

    # image_path 可传文件路径或已编码的 JPEG/PNG 字节，任选一种
    image_path = Path("path/to/image.png")

    # 富文本消息：文字和图片显示在同一条消息里
    response = bot.send_post(
        title="相机截图", content="相机 0", image_path=image_path
    )
    print(response)

    # 图片消息
    response = bot.send_image(image_path)
    # response = bot.send_image(image_path.read_bytes())
    print(response)
