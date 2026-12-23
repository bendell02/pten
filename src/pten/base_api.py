"""
pten.base_api
~~~~~~~~~~~~

企业微信（wwapi）与飞书（fs_api）API 层共用的 HTTP 调用基础设施。

各厂商模块继承 :class:`AbstractApi`，并通过若干类属性提供配置：基础 URL、
响应字段名、支持的 token 占位符集合、表示“token 已过期”的 errcode 集合、
以及请求超时。

请求头（如飞书的 Authorization: Bearer）由 :meth:`AbstractApi._get_headers`
钩子按厂商注入。
端点定义（``*_API_TYPE`` 字典）与高层子类（``BotApi`` / ``CorpApi`` 等）仍保留在各厂商模块中。
"""

import hashlib
import json
from urllib.parse import urlencode

import requests
from requests.utils import guess_filename

from . import logger
from .keys import Keys
from .utils import brief_text, mask_args, mask_url


class ApiException(Exception):
    """厂商返回非成功码时抛出；str() 为「errcode <码>: <消息>」，通用 except 落日志时不再是空串。"""

    def __init__(self, errCode, errMsg):
        super().__init__(f"errcode {errCode}: {errMsg}")
        self.errCode = errCode
        self.errMsg = errMsg


# 本地错误码约定：负数为本地产生（-1 传输/未知、-2 参数校验），正数为厂商原生码
LOCAL_VALIDATION_ERROR = -2


class ValidationError(ApiException, ValueError):
    """本地参数/内容校验失败时抛出（不发 HTTP 请求），errCode 固定 -2。

    双重继承：``except ApiException`` 与 ``except ValueError`` 都能捕获。
    """

    def __init__(self, errMsg):
        super().__init__(LOCAL_VALIDATION_ERROR, errMsg)


def make_token_key(prefix: str, *credentials: str) -> str:
    """构造 token 缓存键：``prefix + sha1(凭证依次拼接)``。

    供 wwapi / fs_api 的 API 子类生成 pten_token.json 中的键：
    ww_ / fs_ 前缀区分厂商，sha1 让键稳定且不把明文凭证写进缓存文件。
    """
    return prefix + hashlib.sha1("".join(credentials).encode("utf-8")).hexdigest()


class AbstractApi:
    """所有厂商 API 客户端的基类。

    子类通过类属性配置行为，并按需重写钩子方法（如 :meth:`get_access_token`、:meth:`_get_headers`）。
    端点定义存放在各子类模块的 ``*_API_TYPE`` 字典中，逻辑名 -> ``[shortUrl, method]``。
    URL 中携带占位符（``ACCESS_TOKEN``、``WEBHOOK_KEY`` 等），:meth:`_append_token`
    会在调用对应 getter 时惰性替换。遇到表示 token 过期的 errcode 时，调用对应的 ``refresh_*`` 方法并最多重试 3 次。
    """

    BASE_URL = ""  # 基础 URL，如 "https://qyapi.weixin.qq.com"
    RESPONSE_CODE_FIELD = "errcode"
    RESPONSE_MSG_FIELD = "errmsg"
    # 有序：较长/更具体的占位符必须排在它所包含的子串之前
    # （如 SUITE_ACCESS_TOKEN 必须在 ACCESS_TOKEN 之前）。取第一个匹配项。
    TOKEN_PLACEHOLDERS = ()  # (占位符, getter 方法名) 组成的元组
    TOKEN_EXPIRED_CODES = ()  # 表示“token 过期，需刷新后重试”的 errcode 集合
    # (连接超时, 读取超时)，单位秒。requests 缺省 timeout=None 表示无限等待，
    # 网络黑洞（防火墙静默丢包、VPN/代理切换）时会把调用线程永久挂死：
    # APScheduler 的 job 线程被吃光后定时提醒静默停摆，BotMsgSender 的有界
    # 限速队列卡住后排空不动。子类或实例可覆写。
    REQUEST_TIMEOUT = (15, 90)
    # POST_FILE 上传素材（图片/语音/视频/文件）体积可达数十 MB，读超时单独放宽
    FILE_TIMEOUT = (15, 360)

    def __init__(self, keys_filepath=None, keys: Keys = None):
        self.keys = keys if keys else Keys(keys_filepath)
        self.DEBUG_MODE = self.keys.get_debug_mode()
        self.proxies = self.keys.get_proxies()

    # -- token 钩子：需要的子类自行重写 --
    def get_access_token(self):
        raise NotImplementedError

    def refresh_access_token(self):
        raise NotImplementedError

    def get_suite_access_token(self):
        raise NotImplementedError

    def refresh_suite_access_token(self):
        raise NotImplementedError

    def get_provider_access_token(self):
        raise NotImplementedError

    def refresh_provider_access_token(self):
        raise NotImplementedError

    def get_bot_webhook_key(self):
        raise NotImplementedError

    # -- 核心分发 --
    def http_call(self, urlType, args=None):
        shortUrl = urlType[0]
        method = urlType[1]
        response = {}
        for _ in range(3):
            if "POST" == method:
                url = self._make_url(shortUrl)
                response = self._http_post(url, args)
            elif "GET" == method:
                url = self._make_url(shortUrl)
                response = self._http_get(url, args)
            elif "POST_FILE" == method:
                url = self._make_url(shortUrl)
                response = self._post_file(url, args)
            elif "DELETE" == method:
                url = self._make_url(shortUrl)
                response = self._http_delete(url, args)
            elif "PUT" == method:
                url = self._make_url(shortUrl)
                response = self._http_put(url, args)
            elif "DELETE_BODY" == method:
                # 带请求体的 DELETE（如飞书 docx 删除块）：args 作 JSON 体，无查询参数
                url = self._make_url(shortUrl)
                response = self._http_delete_body(url, args)
            elif "PATCH" == method:
                # PATCH 像 PUT 一样带 JSON 请求体（如飞书 docx 更新块）
                url = self._make_url(shortUrl)
                response = self._http_patch(url, args)
            else:
                raise ApiException(-1, "unknown method type")

            # 检查 token 是否过期
            if self._token_expired(response.get(self.RESPONSE_CODE_FIELD)):
                self._refresh_token(shortUrl)
                continue
            else:
                break

        return self._check_response(response)

    # -- URL 构造 --
    @staticmethod
    def _append_args(url, args):
        """把查询参数百分号编码后拼进 URL。

        仅供「args 作 JSON 请求体、查询参数须另行拼 URL」的高层端点使用
        （fs_bitable / fs_doc）；GET / DELETE 的查询参数走 requests ``params=``。
        """
        if not args:
            return url

        sep = "&" if "?" in url else "?"
        return url + sep + urlencode(args)

    @classmethod
    def _make_url(cls, shortUrl):
        if shortUrl[0] == "/":
            return cls.BASE_URL + shortUrl
        else:
            return cls.BASE_URL + "/" + shortUrl

    def _append_token(self, url):
        for placeholder, getter_name in self.TOKEN_PLACEHOLDERS:
            if placeholder in url:
                return url.replace(placeholder, getattr(self, getter_name)())
        return url

    # -- HTTP 方法 --
    def _get_headers(self, url):
        """厂商特定的请求头钩子，默认无额外请求头。

        企业微信把 token 拼在 URL 里；飞书等厂商的鉴权信息放在请求头
        （如 ``Authorization: Bearer <token>``），由子类按需重写本方法注入。
        :param url: token 替换后的完整请求 URL，便于按端点决定是否携带鉴权头
        """
        return {}

    def _debug_url(self, url):
        """厂商特定的调试查询参数钩子。默认不做任何处理。"""
        return url

    def _prepare(self, url, args=None):
        """发请求前的 URL 准备：token 占位符替换 + DEBUG 模式下的调试改写与日志。

        各 ``_http_*`` 方法共用，避免同一段前置逻辑复制多份。
        调试日志记替换前的模板 URL 与屏蔽后的请求体，真实凭证不落日志
        （见 :func:`utils.mask_url` / :func:`utils.mask_args`）。
        :param url: 含占位符的完整 URL
        :param args: JSON 请求体或 GET/DELETE 查询参数，DEBUG 日志按查询串展示；
                     省略或为空时仅记录 URL 本身
        :return: 实际用于请求的 URL
        """
        realUrl = self._append_token(url)

        if self.DEBUG_MODE is True:
            realUrl = self._debug_url(realUrl)
            logUrl = mask_url(url)
            if not args:
                logger.debug(logUrl)
            else:
                # 模板可能自带 ?access_token=...，分隔符按现状选择
                sep = "&" if "?" in logUrl else "?"
                logger.debug(f"{logUrl}{sep}{urlencode(mask_args(args))}")

        return realUrl

    def _http_post(self, url, args):
        realUrl = self._prepare(url, args)

        return self._parse_response(
            requests.post(
                realUrl,
                data=json.dumps(args, ensure_ascii=False).encode("utf-8"),
                headers=self._get_headers(realUrl),
                proxies=self.proxies,
                timeout=self.REQUEST_TIMEOUT,
            )
        )

    def _http_get(self, url, args=None):
        realUrl = self._prepare(url, args)

        return self._parse_response(
            requests.get(
                realUrl,
                # params= 由 requests 编码，并与模板已有的 ?access_token=... 合并
                params=args,
                headers=self._get_headers(realUrl),
                proxies=self.proxies,
                timeout=self.REQUEST_TIMEOUT,
            )
        )

    def _http_delete(self, url, args=None):
        realUrl = self._prepare(url, args)

        return self._parse_response(
            requests.delete(
                realUrl,
                params=args,
                headers=self._get_headers(realUrl),
                proxies=self.proxies,
                timeout=self.REQUEST_TIMEOUT,
            )
        )

    def _http_request_body(self, sender, url, args):
        """PUT / PATCH / DELETE_BODY 共用：args JSON 编码为请求体随请求发送。"""
        realUrl = self._prepare(url, args)

        return self._parse_response(
            sender(
                realUrl,
                data=json.dumps(args, ensure_ascii=False).encode("utf-8"),
                headers=self._get_headers(realUrl),
                proxies=self.proxies,
                timeout=self.REQUEST_TIMEOUT,
            )
        )

    def _http_put(self, url, args):
        return self._http_request_body(requests.put, url, args)

    def _http_delete_body(self, url, args):
        # 带请求体的 DELETE（如飞书 docx 删除块）：args 作 JSON 体，无查询参数
        return self._http_request_body(requests.delete, url, args)

    def _http_patch(self, url, args):
        # PATCH 像 PUT 一样带 JSON 请求体（如飞书 docx 更新块）
        return self._http_request_body(requests.patch, url, args)

    @staticmethod
    def _normalize_files(files):
        """把 files 中的文件对象读成 bytes（读后关闭句柄），返回可安全重发的副本。

        bytes / str 原样保留；元组/列表结构保持，其中的文件对象同样读取；
        裸文件对象用 requests 的 guess_filename 补文件名，multipart 各字段与不归一化时一致。
        """

        def read_and_close(payload):
            if not hasattr(payload, "read"):
                return payload
            try:
                return payload.read()
            finally:
                payload.close()

        normalized = {}
        for key, value in files.items():
            if isinstance(value, (tuple, list)):
                normalized[key] = (value[0], read_and_close(value[1]), *value[2:])
            elif hasattr(value, "read"):
                normalized[key] = (guess_filename(value) or key, read_and_close(value))
            else:
                normalized[key] = value
        return normalized

    def _post_file(self, url, args):
        realUrl = self._append_token(url)

        type = args.get("type", None)
        files = args.get("files", None)
        if files is None:
            raise ApiException(-1, "file is None")

        # 文件对象读成 bytes 并写回 args：过期重试第二轮可原样重发
        # （文件对象首轮后已在 EOF），顺带关闭调用方句柄
        files = self._normalize_files(files)
        args["files"] = files

        headers = self._get_headers(realUrl)
        # multipart 的 Content-Type（含 boundary）由 requests 自动生成，不能手动指定
        headers.pop("Content-Type", None)

        return self._parse_response(
            requests.post(
                realUrl,
                # 企微媒体上传的 type 走查询串；飞书素材上传无 type，
                # 表单字段（parent_type 等）混排在 files 里
                params={"type": type} if type is not None else None,
                files=files,
                proxies=self.proxies,
                headers=headers,
                timeout=self.FILE_TIMEOUT,
            )
        )

    # -- 响应处理 --
    def _parse_response(self, resp):
        """统一响应出口：响应体非 JSON、或 HTTP 非 2xx 且体不含错误码字段时抛 ApiException(-1)。

        飞书业务错误（含 token 过期 99991661/99991663、频控 99991400）随
        HTTP 400/403 + 结构化错误体返回，不能只看 HTTP 状态就短路：先解析
        JSON 原样交给 _check_response 与过期重试逻辑。仅当响应体非 JSON
        （网关错误页，裸 .json() 只抛无上下文的 JSONDecodeError），或 HTTP
        非 2xx 且体不是 code/msg 形状时回落 -1（消息含屏蔽后的 URL、状态码
        与响应体前 200 字符）；-1 沿用「本地/传输层错误」约定。状态检查用
        resp.ok 而非 raise_for_status()，避免混入 HTTPError 异常类型。
        """
        try:
            parsed = resp.json()
        except ValueError as e:
            # json 与 requests 两套 JSONDecodeError 都继承 ValueError
            msg = f"响应非 JSON（HTTP {resp.status_code}, from {mask_url(resp.url)}）: {e}, 响应体前200字符: {brief_text(resp.text, 200)}"
            raise ApiException(-1, msg)
        if not resp.ok and (
            not isinstance(parsed, dict) or self.RESPONSE_CODE_FIELD not in parsed
        ):
            msg = f"HTTP {resp.status_code} from {mask_url(resp.url)}, 响应体前200字符: {brief_text(resp.text, 200)}"
            raise ApiException(-1, msg)
        return parsed

    def _check_response(self, response):
        errCode = response.get(self.RESPONSE_CODE_FIELD)
        errMsg = response.get(self.RESPONSE_MSG_FIELD)

        if errCode == 0:
            return response
        else:
            raise ApiException(errCode, errMsg)

    def _token_expired(self, errCode):
        return errCode in self.TOKEN_EXPIRED_CODES

    def _refresh_token(self, url):
        for placeholder, getter_name in self.TOKEN_PLACEHOLDERS:
            refresh_name = getter_name.replace("get_", "refresh_")
            if placeholder in url and hasattr(self, refresh_name):
                getattr(self, refresh_name)()
                return
