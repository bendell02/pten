"""
pten.fs_messager
~~~~~~~~~~~~~~~~

This module implements the Messager class for Feishu.
"""

import configparser
import json
from os import PathLike
from pathlib import Path
from typing import NoReturn, Optional

from . import logger
from .base_api import ValidationError
from .fs_api import BOT_API_TYPE, CORP_API_TYPE, FsBotApi, FsCorpApi
from .keys import Keys
from .utils import brief_for_log, image_bytes_filename, is_valid_image

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".bmp", ".png", ".webp", ".gif", ".heic"}
IMAGE_MAX_SIZE = 10 * 1024 * 1024


def _is_image(image_path: str | PathLike[str] | bytes) -> bool:
    return is_valid_image(
        image_path, path_suffixes=IMAGE_SUFFIXES, max_size=IMAGE_MAX_SIZE
    )


class FsMsgSender:
    """
    The parent class of all the notify classes
    """

    def __init__(self, keys_filepath=None, keys: Keys = None, **kwargs):
        self.keys = keys if keys else Keys(keys_filepath)
        self.errmsgs = {
            "image_error": "图片文件不合法",
            "post_error": "富文本消息内容不合法",
            "text_error": "文本消息不合法",
            "news_error": "图文消息内容不合法",
            "markdown_error": "markdown内容不合法",
            "voice_error": "语音文件不合法",
            "video_error": "视频文件不合法",
            "file_error": "文件不合法",
            "card_error": "卡片消息不合法",
            "media_error": "media_id获取失败",
            "mpnews_error": "mp图文消息不合法",
            "taskcard_error": "任务卡片消息不合法",
            "create_chat_error": "群聊创建失败，人数不能低于2",
            "receive_id_error": "消息接收者(receive_id)不能为空",
            "app_credential_error": "上传图片需要飞书应用凭证（[fs] app_id/app_secret），当前未配置",
        }

    def _validation_error(self, msg_key) -> NoReturn:
        """校验失败统一出口：按 errmsgs 取文案，记日志并抛 ValidationError。"""
        msg = self.errmsgs[msg_key]
        logger.error(msg)
        raise ValidationError(msg)

    def _get_media_id(self, media_type: str, p_media: str | PathLike[str] | bytes):
        """
        上传素材到飞书后端换取媒体 key（图片为 image_key），由各 sender 实现
        :param media_type: 素材类型，如 image
        :param p_media: 素材文件路径或图片字节
        :return: 素材 key
        """
        raise NotImplementedError

    def _send(
        self,
        msg_type: str = "",
        data: Optional[dict] = None,
        media_path: Optional[str] = "",
        **kwargs,
    ):
        """
        :param msg_type:
        :param data:
        :param media_path:
        :param kwargs:
        :return:
        """

    def send_text(self, *args, **kwargs):
        """
        send text message
        :return:
        """
        raise NotImplementedError

    def send_post(self, *args, **kwargs):
        """发送富文本消息。"""
        raise NotImplementedError

    def send_markdown(self, *args, **kwargs):
        """
        send markdown message
        :return:
        """
        raise NotImplementedError

    def send_image(self, *args, **kwargs):
        """
        send image message
        :return:
        """
        raise NotImplementedError

    def send_voice(self, *args, **kwargs):
        """
        发送语音消息
        """
        raise NotImplementedError

    def send_video(self, *args, **kwargs):
        """
        发送视频消息
        """
        raise NotImplementedError

    def send_news(self, *args, **kwargs):
        """
        send news
        :return:
        """
        raise NotImplementedError

    def send_file(self, *args, **kwargs):
        """
        send file
        :return:
        """
        raise NotImplementedError

    def send_mpnews(self, *args, **kwargs):
        """
        发送mpnews图文消息
        :param args:
        :param kwargs:
        :return:
        """
        raise NotImplementedError

    def send_card(self, *args, **kwargs):
        """
        发送卡片消息
        """
        raise NotImplementedError

    def send_miniprogram_notice(self, *args, **kwargs):
        raise NotImplementedError

    def send_template_card(self, *args, **kwargs):
        """
        发送模板卡片消息
        """
        raise NotImplementedError

    def _post_paragraphs(self, content):
        """规范化正文，在上传本地图片前校验原生段落的结构和可序列化性。"""
        if isinstance(content, str):
            return [[{"tag": "text", "text": content}]] if content.strip() else []
        if not isinstance(content, list) or not content:
            self._validation_error("post_error")
        for row in content:
            if not isinstance(row, list) or not row:
                self._validation_error("post_error")
            for node in row:
                tag = node.get("tag") if isinstance(node, dict) else None
                if not isinstance(tag, str) or not tag.strip():
                    self._validation_error("post_error")
        try:
            json.dumps(content, allow_nan=False)
        except (TypeError, ValueError):
            self._validation_error("post_error")
        # 附加本地图片时不改变调用方的段落列表。
        return content.copy()

    def _build_post(
        self, title, content, image_path: str | PathLike[str] | bytes | None
    ):
        """构造机器人和应用共用的富文本消息体。"""
        # None 与缺省的 "" 语义一致：没有文字段落。
        title = "" if title is None else title
        content = "" if content is None else content
        if not isinstance(title, str):
            self._validation_error("post_error")
        paragraphs = self._post_paragraphs(content)
        if image_path is not None:
            if not _is_image(image_path):
                self._validation_error("image_error")
            image_key = self._get_media_id("image", image_path)
            paragraphs.append([{"tag": "img", "image_key": image_key}])
        if not paragraphs:
            self._validation_error("post_error")

        body = {"content": paragraphs}
        if title:
            body["title"] = title
        return {"zh_cn": body}

    @staticmethod
    def _build_simple_card(title, content, template="blue"):
        """构造一个带标题和正文的简单卡片，供各 sender 的 send_card 共用"""
        return {
            "header": {
                "template": template,
                "title": {"tag": "plain_text", "content": title},
            },
            "elements": [
                {"tag": "div", "text": {"tag": "lark_md", "content": content}}
            ],
        }

    @staticmethod
    def _upload_message_image(
        api: FsCorpApi, p_image: str | PathLike[str] | bytes
    ) -> str:
        """上传图片素材（image_type=message）返回 image_key，供各 sender 的 _get_media_id 共用"""
        if isinstance(p_image, bytes):
            name, content = image_bytes_filename(p_image), p_image
        else:
            path = Path(p_image)
            name, content = path.name, path.read_bytes()
        files = {
            "image_type": (None, "message"),
            "image": (name, content),
        }
        logger.info(f"上传飞书消息图片: {name} ({len(content)} 字节)")
        res = api.http_call(CORP_API_TYPE["IMAGE_UPLOAD"], {"files": files})
        return res["data"]["image_key"]


class FsBotMsgSender(FsMsgSender):
    """
    飞书机器人，支持文本、富文本、卡片和图片消息
    """

    def __init__(
        self, keys_filepath=None, webhook_key=None, keys: Keys = None, **kwargs
    ):
        super().__init__(keys_filepath, keys=keys, **kwargs)
        self.api = FsBotApi(keys_filepath, webhook_key=webhook_key, keys=self.keys)
        # 飞书自定义机器人频率限制：每分钟不超过 100 条且每秒不超过 5 条
        self.rate_limiter = self.keys.get_rate_limiter(
            "fs_bot:" + self.api.webhook_key, (100, 60), (5, 1)
        )

    def _send(
        self,
        msg_type: str = "",
        data: Optional[dict] = None,
        **kwargs,
    ):
        """
        :param msg_type:
        :param data:
        :return:
        """
        data = data or {}
        data["msg_type"] = msg_type

        # 限速等待：100 条/分钟且 5 条/秒的双窗口无余量时阻塞到有额度为止
        self.rate_limiter.wait()

        logger.info(f"发送飞书机器人消息: {brief_for_log(data)}")
        return self.api.http_call(BOT_API_TYPE["WEBHOOK_SEND"], data)

    def send_text(self, content):
        """
        发送文本消息，
        :param content: 文本内容，最长不能超过2048字节，utf-8编码
        :return: 消息发送结果
        """
        if not content:
            self._validation_error("text_error")
        data = {
            "content": {
                "text": content,
            }
        }
        return self._send(msg_type="text", data=data)

    def send_post(
        self,
        title="",
        content="",
        image_path: str | PathLike[str] | bytes | None = None,
    ):
        """通过 webhook 发送一条富文本消息（post）。

        :param title: 可选标题
        :param content: 纯文本或飞书原生二维段落列表，如 [[{"tag": "text", "text": "你好"}]]
        :param image_path: 可选图片路径或 JPEG/PNG 字节，上传后另起一段，需 [fs] app_id/app_secret
        :return: 消息发送结果
        参考 https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot
        """
        post = self._build_post(title, content, image_path)
        return self._send(msg_type="post", data={"content": {"post": post}})

    def send_card(self, title, content, template="blue"):
        """
        发送卡片消息(interactive)，构造一个带标题和正文的简单卡片
        :param title: 卡片标题
        :param content: 卡片正文，支持 lark_md 语法
        :param template: 卡片头部配色模板，默认 blue，可选 red/orange/yellow/green/indigo/grey 等
        :return: 消息发送结果
        卡片结构参考 https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/feishu-cards/card-json-structure/credat-card
        """
        if not (title and content):
            self._validation_error("card_error")
        card = self._build_simple_card(title, content, template)
        return self._send(msg_type="interactive", data={"card": card})

    def _get_corp_api(self) -> FsCorpApi:
        """按需构造应用身份的 FsCorpApi：图片上传接口须以 tenant_access_token 鉴权，
        webhook 凭证换不到 token；[fs] app_id/app_secret 未配置时抛 ValidationError，
        不影响纯 webhook 用法。"""
        try:
            return FsCorpApi(keys=self.keys)
        except (configparser.Error, FileNotFoundError):
            self._validation_error("app_credential_error")

    def _get_media_id(self, media_type: str, p_media: str | PathLike[str] | bytes):
        return self._upload_message_image(self._get_corp_api(), p_media)

    def send_image(self, image_path: str | PathLike[str] | bytes):
        """
        发送图片消息：先以应用身份上传图片获取 image_key，再经 webhook 发送
        :param image_path: 图片路径（JPEG/BMP/PNG/WEBP/GIF/HEIC）或 JPEG/PNG 字节，≤10MB
        :return: 消息发送结果
        图片上传接口参考 https://open.feishu.cn/document/server-docs/im-v1/image/create
        """
        if not _is_image(image_path):
            self._validation_error("image_error")
        image_key = self._get_media_id("image", image_path)
        return self._send(msg_type="image", data={"content": {"image_key": image_key}})


class FsAppMsgSender(FsMsgSender):
    """
    飞书自建应用消息推送器：把消息发给指定用户或群聊，
    鉴权由 FsCorpApi 的 tenant_access_token 完成
    """

    def __init__(self, keys_filepath=None, keys: Keys = None, **kwargs):
        super().__init__(keys_filepath, keys=keys, **kwargs)
        self.api = FsCorpApi(keys_filepath, keys=self.keys)
        # [fs] 可选配置默认接收者：未显式传 receive_id 的发送会发给它
        self.default_receive_id = self.keys.get_fs_receive_id()
        self.default_receive_id_type = self.keys.get_fs_receive_id_type()

    def _send(self, msg_type="", content=None, receive_id=None, receive_id_type=None):
        """
        统一内部发送接口，供不同消息推送方法调用
        :param msg_type: 消息类型，如 text / interactive
        :param content: 消息体对象，im 接口要求 content 为 JSON 字符串，发送前序列化
        :param receive_id: 消息接收者，缺省回退 [fs] 配置的默认接收者
        :param receive_id_type: 接收者 ID 类型：open_id / user_id / union_id / email / chat_id，
            使用默认接收者时回退 [fs] 配置的类型，否则 open_id
        :return: 消息发送结果
        """
        if not receive_id:
            receive_id = self.default_receive_id
            # 默认接收者配套的 ID 类型（未配置则回退 open_id）
            if not receive_id_type:
                receive_id_type = self.default_receive_id_type

        if not receive_id:
            self._validation_error("receive_id_error")

        if not receive_id_type:
            receive_id_type = "open_id"

        data = {
            "receive_id": receive_id,
            "msg_type": msg_type,
            "content": json.dumps(content, ensure_ascii=False),
        }
        # receive_id_type 是查询参数，发送前替换端点 URL 中的占位符
        shortUrl, method = CORP_API_TYPE["MESSAGE_SEND"]
        logger.info(f"发送飞书应用消息: {brief_for_log(data)}")
        return self.api.http_call(
            [shortUrl.replace("RECEIVE_ID_TYPE", receive_id_type), method], data
        )

    def send_text(self, content, receive_id=None, receive_id_type=None):
        """
        发送文本消息给用户或群聊
        :param content: 文本内容，最长不超过150个字符
        :param receive_id: 消息接收者，缺省用 [fs] 配置的默认接收者
        :param receive_id_type: 接收者 ID 类型，缺省 open_id（使用默认接收者时可用 [fs] 配置覆盖）
        :return: 消息发送结果
        """
        if not content:
            self._validation_error("text_error")
        return self._send(
            msg_type="text",
            content={"text": content},
            receive_id=receive_id,
            receive_id_type=receive_id_type,
        )

    def send_post(
        self,
        title="",
        content="",
        image_path: str | PathLike[str] | bytes | None = None,
        receive_id=None,
        receive_id_type=None,
    ):
        """向用户或群聊发送一条富文本消息（post）。

        :param title: 可选标题
        :param content: 纯文本或飞书原生二维段落列表，如 [[{"tag": "text", "text": "你好"}]]
        :param image_path: 可选图片路径或 JPEG/PNG 字节，上传后另起一段
        :param receive_id: 接收者 ID，缺省使用 [fs] 配置的默认接收者
        :param receive_id_type: 接收者 ID 类型，如 open_id、chat_id
        :return: 消息发送结果
        参考 https://open.feishu.cn/document/server-docs/im-v1/message-content-description/create_json
        """
        # 先检查接收者，避免无效发送也上传图片。
        if not (receive_id or self.default_receive_id):
            self._validation_error("receive_id_error")
        post = self._build_post(title, content, image_path)
        return self._send(
            msg_type="post",
            content=post,
            receive_id=receive_id,
            receive_id_type=receive_id_type,
        )

    def send_card(
        self,
        title,
        content,
        template="blue",
        receive_id=None,
        receive_id_type=None,
    ):
        """
        发送卡片消息(interactive)给用户或群聊，构造一个带标题和正文的简单卡片
        :param title: 卡片标题
        :param content: 卡片正文，支持 lark_md 语法
        :param template: 卡片头部配色模板，默认 blue，可选 red/orange/yellow/green/indigo/grey 等
        :param receive_id: 消息接收者，缺省用 [fs] 配置的默认接收者
        :param receive_id_type: 接收者 ID 类型，缺省 open_id（使用默认接收者时可用 [fs] 配置覆盖）
        :return: 消息发送结果
        卡片结构参考 https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/feishu-cards/card-json-structure/credat-card
        """
        if not (title and content):
            self._validation_error("card_error")
        card = self._build_simple_card(title, content, template)
        return self._send(
            msg_type="interactive",
            content=card,
            receive_id=receive_id,
            receive_id_type=receive_id_type,
        )

    def _get_media_id(self, media_type: str, p_media: str | PathLike[str] | bytes):
        return self._upload_message_image(self.api, p_media)

    def send_image(
        self,
        image_path: str | PathLike[str] | bytes,
        receive_id=None,
        receive_id_type=None,
    ):
        """
        发送图片消息给用户或群聊：先上传图片获取 image_key，再按 image 类型发送
        :param image_path: 图片路径（JPEG/BMP/PNG/WEBP/GIF/HEIC）或 JPEG/PNG 字节，≤10MB
        :param receive_id: 消息接收者，缺省用 [fs] 配置的默认接收者
        :param receive_id_type: 接收者 ID 类型，缺省 open_id（使用默认接收者时可用 [fs] 配置覆盖）
        :return: 消息发送结果
        图片上传接口参考 https://open.feishu.cn/document/server-docs/im-v1/image/create
        """
        if not _is_image(image_path):
            self._validation_error("image_error")
        if not (receive_id or self.default_receive_id):
            self._validation_error("receive_id_error")
        image_key = self._get_media_id("image", image_path)
        return self._send(
            msg_type="image",
            content={"image_key": image_key},
            receive_id=receive_id,
            receive_id_type=receive_id_type,
        )
