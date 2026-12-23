"""
pten.keys
~~~~~~~~~~~~

This module implements the keys class for getting keys from local file.

"""

import configparser
import json
import os
import tempfile
import threading
from configparser import ConfigParser
from datetime import datetime
from pathlib import Path
from stat import S_ISREG

from . import DEFAULT_LOG_PATH, logger, setup_logging
from .utils import RateLimiter


class TokenError(Exception):
    """token / ticket 缓存缺失、条目损坏或已过期时抛出的统一异常。

    get_access_token / get_*_jsapi_ticket 只抛这一种异常；getter 内部捕获它
    触发 refresh 回调（提供时），未提供 refresh 时直接抛给调用方。其余异常
    是真 bug、照常上抛。
    """


# token 缓存文件读写的进程内锁：多线程且多个 Keys 实例可能指向同一文件，故放模块级。
# 跨进程写靠 _atomic_write_json 原子替换兜底，最坏互相覆盖条目、多刷新一次。
_TOKEN_FILE_LOCK = threading.RLock()

CORP_TICKET_SUFFIX = "_corp_jsapi_ticket"
APP_TICKET_SUFFIX = "_app_jsapi_ticket"


def _read_token_dict(file_path: Path) -> dict:
    """把 token 缓存文件整体读成 dict。

    文件不存在静默返回空；不可读、非 UTF-8、JSON 损坏或顶层非对象时告警
    并按空处理，下一次写入整体重建（自愈）。
    """
    try:
        text = file_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError as e:
        msg = f"Token cache file {file_path} not valid UTF-8 ({e!s}), treating as empty cache"
        logger.warning(msg)
        return {}
    except OSError as e:
        msg = (
            f"Token cache file {file_path} unreadable ({e!s}), treating as empty cache"
        )
        logger.warning(msg)
        return {}
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError as e:
        msg = f"Token cache file {file_path} corrupted ({e!s}), treating as empty cache"
        logger.warning(msg)
        return {}
    if not isinstance(data, dict):
        msg = f"Token cache file {file_path} top-level is not a JSON object ({type(data).__name__}), treating as empty cache"
        logger.warning(msg)
        return {}
    return data


def _atomic_write_json(file_path: Path, data: dict) -> None:
    """原子写 JSON：先写同目录临时文件，再 os.replace 整体替换。

    写入失败时清理临时文件，目标文件保持原样。
    :raises OSError: 目录不可写、目标被占用等，由调用方降级为告警
    """
    fd, tmp_name = tempfile.mkstemp(
        dir=file_path.parent, prefix=file_path.name + ".", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, file_path)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


class Keys:
    """Keys class for getting keys from local file

    :param keys_filepath: keys 文件路径，缺省 None 时按以下顺序查找：

        1. 显式传入的路径（文件缺失时直接报错，不回退）
        2. 环境变量 ``PTEN_KEYS_FILE``（文件缺失时直接报错，不回退）
        3. 当前目录 ``./pten_keys.ini``
        4. 用户主目录 ``~/.pten/pten_keys.ini``

    token 缓存文件（pten_token.json）与最终解析出的 keys 文件同目录，
    避免全局配置（如 ~/.pten）时 token 散落在各个运行目录。
    """

    # 命名 LLM provider 段前缀，如 [llm:openai]
    LLM_SECTION_PREFIX = "llm:"

    # keys 文件的缺省文件名与查找链使用的环境变量名
    DEFAULT_KEYS_FILENAME = "pten_keys.ini"
    KEYS_FILE_ENV_VAR = "PTEN_KEYS_FILE"

    def __init__(self, keys_filepath=None, *args, **kwargs):
        self.key_cfg = ConfigParser()
        # key_cfg 当前内容对应的文件 (st_mtime_ns, st_size) 指纹；None 表示尚未加载
        self._cfg_stamp = None
        # 保护「查指纹 →（按需）重读 → 取值」的原子性
        self._cfg_lock = threading.RLock()
        self.keys_filepath = Keys._resolve_keys_filepath(keys_filepath)
        self.TOKEN_PATH = self.keys_filepath.parent / "pten_token.json"
        # section -> webhook_key：按段隔离，ww/fs 共享同一 Keys 实例时互不串扰
        self.bot_weebhook_keys = {}
        # token_key -> {"access_token", "expire_time"}
        self.access_tokens = {}
        # token_key -> {"ticket", "expire_time"}：按凭证隔离，
        # 多套凭证的 CorpApi 共享同一 Keys 实例时互不串扰
        self.corp_jsapi_tickets = {}
        self.app_jsapi_tickets = {}
        # 缓存键 -> 刷新锁（见 refresh_guard）
        self._refresh_locks = {}
        self._refresh_locks_guard = threading.Lock()
        # 限速键 -> RateLimiter（见 get_rate_limiter）
        self._rate_limiters = {}
        self._rate_limiters_guard = threading.Lock()

        # 按 [globals] log_path / debug_mode 配置日志文件路径与级别
        setup_logging(log_path=self.get_log_path(), debug=self.get_debug_mode())

        logger.info(f"keys_filepath : {self.keys_filepath}")

        if not self.keys_filepath.is_file():
            logger.warning(f"Can not find file {self.keys_filepath}")

    @classmethod
    def _resolve_keys_filepath(cls, keys_filepath):
        """按优先级解析 keys 文件路径，返回实际使用的 Path。

        优先级从高到低：
        1. 显式传入的 keys_filepath（严格：文件缺失时直接报错，不回退）
        2. 环境变量 ``PTEN_KEYS_FILE``（严格：文件缺失时直接报错，不回退）
        3. 当前目录 ``./pten_keys.ini``（探测：不存在则继续找）
        4. 用户主目录 ``~/.pten/pten_keys.ini``（探测）

        后两级均未命中时回落到 ``./pten_keys.ini``，保持旧行为
        （初始化仅告警，取 key 时才抛 FileNotFoundError）。

        显式路径与环境变量里的 ``~`` 会展开为用户主目录。
        """
        if keys_filepath is not None:
            return Path(keys_filepath).expanduser()

        env_value = os.environ.get(cls.KEYS_FILE_ENV_VAR)
        if env_value:
            return Path(env_value).expanduser()

        candidates = [Path(cls.DEFAULT_KEYS_FILENAME)]
        try:
            candidates.append(Path.home() / ".pten" / cls.DEFAULT_KEYS_FILENAME)
        except RuntimeError:
            pass

        for candidate in candidates:
            if candidate.is_file():
                return candidate

        msg = "Can not find keys file, tried: " + ", ".join(str(c) for c in candidates)
        logger.warning(msg)
        return candidates[0]

    def _read_keys_file(self, cfg: ConfigParser, path):
        """读取 ini 文件：优先按 UTF-8 解析，失败时回退系统本地编码。

        utf-8-sig 既剥 BOM又兼容无 BOM 的普通 UTF-8。
        """
        try:
            cfg.read(path, encoding="utf-8-sig")
        except UnicodeDecodeError:
            # 兼容以本地编码（如 GBK）写就的历史配置文件
            cfg.clear()
            cfg.read(path)

    def _get_cfg(self):
        """返回解析好的 ConfigParser：首次访问或文件 (mtime, size) 指纹变化时才重读。

        size 一并纳入指纹，覆盖同一 mtime 刻度内的改写。
        :raises FileNotFoundError: keys 文件不存在
        """
        with self._cfg_lock:
            try:
                st = self.keys_filepath.stat()
            except OSError as e:
                msg = f"Can not find file {self.keys_filepath} ({e!s})"
                raise FileNotFoundError(msg) from None
            if not S_ISREG(st.st_mode):
                # 目录等特殊路径：stat 成功但 cfg.read 会静默跳过，明确按「文件不存在」报错
                msg = f"Keys path {self.keys_filepath} is not a regular file"
                raise FileNotFoundError(msg)
            stamp = (st.st_mtime_ns, st.st_size)
            if self._cfg_stamp != stamp:
                self.key_cfg.clear()
                self._read_keys_file(self.key_cfg, self.keys_filepath)
                self._cfg_stamp = stamp
            return self.key_cfg

    def _get_local_keys(self, section: str, options=None):
        """Get keys from local file
        :param section: Section name of the keys
        :param options: The keys you want to get
        :return: list of the keys
        """
        options = options or []
        with self._cfg_lock:
            cfg = self._get_cfg()
            try:
                return [cfg.get(section, option) for option in options]
            except (configparser.NoSectionError, configparser.NoOptionError):
                raise configparser.Error("KeyConfigError")

    def get_key(self, section: str, option: str):
        """Get keys from local file
        :param section: Section name of the keys
        :param option: The key you want to get
        :return: key value
        """
        return self._get_local_keys(section, [option])[0]

    def get_keys(self, section: str, options=None):
        """Get keys from local file
        :param section: Section name of the keys
        :param options: The keys you want to get
        :return: dict of the keys
        """
        options = options or []
        res = {}
        for k, v in zip(options, self._get_local_keys(section, options)):
            res.update({k: v})
        return res

    def get_debug_mode(self):
        debug_mode_str = "false"
        try:
            debug_mode_str = self.get_key("globals", "debug_mode")
        except (configparser.Error, FileNotFoundError):
            debug_mode_str = "false"

        debug_mode = debug_mode_str.lower() in ("true", "yes", "on", "1")
        return debug_mode

    def get_log_path(self):
        try:
            return self.get_key("globals", "log_path")
        except (configparser.Error, FileNotFoundError):
            return DEFAULT_LOG_PATH

    def list_llm_providers(self):
        """返回配置文件中所有 [llm:<name>] 命名段的 name 列表（按文件中出现顺序）。"""
        try:
            with self._cfg_lock:
                sections = self._get_cfg().sections()
        except FileNotFoundError:
            return []
        return [
            s[len(Keys.LLM_SECTION_PREFIX) :]
            for s in sections
            if s.startswith(Keys.LLM_SECTION_PREFIX)
        ]

    def get_proxies(self):
        proxies = None
        try:
            proxies = self.get_keys(section="proxies", options=["http", "https"])
        except (configparser.Error, FileNotFoundError):
            pass

        return proxies

    def get_bot_weebhook_key(self, section="ww"):
        """读指定段的机器人 webhook_key；内存缓存按 section 隔离。

        单槽缓存会忽略 section：同一 Keys 注入给企业微信与飞书两个机器人时，
        后初始化者会拿到前一家的 key，发送必失败且报错方向误导。
        """
        if section not in self.bot_weebhook_keys:
            key = self._get_local_keys(section=section, options=["webhook_key"])[0]
            self.bot_weebhook_keys[section] = key

        return self.bot_weebhook_keys[section]

    def get_app_agentid(self):
        return self._get_local_keys(section="ww", options=["app_agentid"])[0]

    def get_contact_sync_secret(self):
        try:
            s = self.get_key("ww", "contact_sync_secret")
        except (configparser.Error, FileNotFoundError):
            logger.warning("Can not find contact_sync_secret in keys ini file")
            s = None
        return s

    def get_fs_receive_id(self):
        """读 [fs] receive_id：飞书应用消息的默认接收者，未配置返回 None"""
        try:
            return self.get_key("fs", "receive_id")
        except (configparser.Error, FileNotFoundError):
            return None

    def get_fs_receive_id_type(self):
        """读 [fs] receive_id_type：默认接收者的 ID 类型，未配置返回 None"""
        try:
            return self.get_key("fs", "receive_id_type")
        except (configparser.Error, FileNotFoundError):
            return None

    @staticmethod
    def load_from_file(file_path: Path, key):
        """从缓存文件读取 key 对应的条目。

        :raises FileNotFoundError: 缓存文件不存在
        :raises KeyError: 文件中无该键；文件损坏按空缓存处理，同样抛 KeyError
        """
        with _TOKEN_FILE_LOCK:
            if not file_path.is_file():
                raise FileNotFoundError(f"Can not find file {file_path}.")
            token_dict = _read_token_dict(file_path)
        if key not in token_dict:
            raise KeyError(f"Can not find token of {key}.")

        return token_dict[key]

    @staticmethod
    def save_to_file(file_path: Path, key, info):
        """把 key 对应的条目合并写入缓存文件（锁内读改写 + 原子替换）。

        旧文件损坏按空缓存重建；写入失败仅告警不抛（内存缓存已生效）。
        """
        with _TOKEN_FILE_LOCK:
            token_dict = _read_token_dict(file_path)
            token_dict.update({key: info})
            try:
                _atomic_write_json(file_path, token_dict)
            except OSError as e:
                msg = f"Can not save token cache to {file_path}: {e}"
                logger.warning(msg)

    def refresh_guard(self, cache_key: str) -> threading.Lock:
        """返回 cache_key 对应的刷新锁（同键同锁），cache_key 与缓存条目键一致。

        三个缓存 getter 用它把「读缓存 → 未命中则刷新」包成临界区：过期瞬间
        并发线程串行，只有第一个真正刷新，其余拿到锁后命中新缓存。ticket 的
        锁键带后缀、与 token 锁隔离——ticket 刷新经 http_call 嵌套获取 token
        锁，Lock 不可重入，共用一把会死锁。

        锁按 Keys 实例隔离：多个 Keys 实例指向同一 pten_token.json 时互不互斥
        （最坏多刷一次），跨实例去重靠调用方注入共享的 Keys。
        """
        with self._refresh_locks_guard:
            return self._refresh_locks.setdefault(cache_key, threading.Lock())

    def get_rate_limiter(self, limiter_key: str, *windows) -> RateLimiter:
        """返回 limiter_key 对应的限速器（同键同实例），供按凭证共享限速配额。

        服务端频控按凭证（如机器人 webhook_key）计数而非按客户端实例：限速器
        挂在 Keys 上按键隔离，注入同一 Keys 的多个 sender 对同一凭证自然共享
        滑动窗口；各自建 Keys 时互不互斥（与 refresh_guard 同一约定，跨实例
        共享靠调用方注入同一 Keys）。窗口参数仅首次创建时生效，后续同键调用
        直接返回已有实例；传入窗口与既有不一致时记 warning，不静默吞掉漂移。

        :param limiter_key: 限速键，建议含厂商前缀与凭证，如 ``"ww_bot:" + webhook_key``
        :param windows: 一个或多个 (max_calls, window_seconds) 约束，见
            :class:`utils.RateLimiter`
        """
        with self._rate_limiters_guard:
            limiter = self._rate_limiters.get(limiter_key)
            if limiter is None:
                limiter = RateLimiter(*windows)
                self._rate_limiters[limiter_key] = limiter
            elif windows and limiter.windows != tuple(windows):
                msg = f"限速键 {limiter_key} 已有窗口 {limiter.windows}，本次传入 {tuple(windows)} 被忽略"
                logger.warning(msg)
            return limiter

    def get_access_token(self, token_key, refresh=None):
        """读取 access token：内存缓存 → 磁盘缓存；未命中时在守卫锁内调 refresh
        （无参回调，通常为 API 子类的 refresh_access_token），并发击穿只刷一次。

        锁与复查不能挪进 refresh_*：base_api 按服务端过期码重试时直接调
        refresh_*，那时本地缓存「未过期但已被服务端判废」，复查会返回脏 token、
        废掉过期重试；refresh_* 须保持无条件刷新。
        :param refresh: 无参回调，通常为 API 子类的 refresh_access_token；回调
            须在刷新成功后回写缓存（调 save_access_token），否则锁上的等待线程
            命不中新缓存，会逐个重复刷新
        :raises TokenError: 缓存缺失、损坏或已过期，且未提供 refresh
        """
        with self.refresh_guard(token_key):
            try:
                now = datetime.now().timestamp()
                token_info = self.access_tokens.get(token_key)
                if token_info and token_info.get("expire_time", float("-inf")) > now:
                    return token_info["access_token"]

                access_token, expire_time = self._load_cached_entry(
                    token_key, "access_token", "access token"
                )
                # expire_time 存归一化后的 float：文件值可能是数字字符串，原样存入会让内存比较抛 TypeError
                self.access_tokens[token_key] = {
                    "access_token": access_token,
                    "expire_time": expire_time,
                }
                return access_token
            except TokenError as e:
                if refresh is None:
                    raise
                msg = f"{e!s} refreshing access token..."
                logger.warning(msg)
                return refresh()

    def save_access_token(self, token_key, access_token, expire=7200):
        """持久化 access token；expire 为有效期秒数，缺省 7200（2 小时）。

        飞书等厂商在 token 响应里返回实际有效期（``expire`` 字段），调用方可
        透传该值，避免平台调整有效期时客户端误判。
        """
        token_info = {
            "access_token": access_token,
            "expire_time": datetime.now().timestamp() + expire,
        }
        self.access_tokens[token_key] = token_info
        Keys.save_to_file(self.TOKEN_PATH, token_key, token_info)

    def _load_cached_entry(self, cache_key, value_field, label):
        """从缓存文件读取条目并校验；缺失/损坏/不可读/过期统一抛 TokenError。

        :param value_field: 条目内值的字段名（如 access_token / corp_jsapi_ticket）
        :param label: 条目类型名，用于异常与日志文案（access token / ticket）
        :return: (条目值, float 化的 expire_time)
        """
        try:
            info = Keys.load_from_file(self.TOKEN_PATH, cache_key)
            value = info[value_field]
            expire_time = float(info.get("expire_time", float("-inf")))
        except (OSError, KeyError, TypeError, ValueError) as e:
            msg = f"No usable {label} cache for {cache_key}: {e!s}"
            raise TokenError(msg) from e

        if expire_time < datetime.now().timestamp():
            msg = f"{label.capitalize()} of {cache_key} is expired"
            logger.warning(msg)
            raise TokenError(msg)
        return value, expire_time

    def get_corp_jsapi_ticket(self, token_key, refresh=None):
        """读取 corp jsapi ticket：内存缓存（按 token_key 隔离）→ 磁盘缓存；
        refresh 机制同 get_access_token，锁键带 CORP_TICKET_SUFFIX 与 token 锁隔离。

        :param refresh: 无参回调，通常为 CorpApi.refresh_corp_jsapi_ticket；回调
            须在刷新成功后回写缓存（调 save_corp_jsapi_ticket），否则锁上的等待
            线程命不中新缓存，会逐个重复刷新
        :raises TokenError: 缓存缺失、损坏或已过期，且未提供 refresh
        """
        with self.refresh_guard(token_key + CORP_TICKET_SUFFIX):
            try:
                now = datetime.now().timestamp()
                info = self.corp_jsapi_tickets.get(token_key)
                if info and info.get("expire_time", float("-inf")) > now:
                    return info["ticket"]

                ticket_key = token_key + CORP_TICKET_SUFFIX
                ticket, expire_time = self._load_cached_entry(
                    ticket_key, "corp_jsapi_ticket", "ticket"
                )
                self.corp_jsapi_tickets[token_key] = {
                    "ticket": ticket,
                    "expire_time": expire_time,
                }
                return ticket
            except TokenError as e:
                if refresh is None:
                    raise
                msg = f"{e!s} refreshing corp jsapi ticket..."
                logger.warning(msg)
                return refresh()

    def save_corp_jsapi_ticket(self, token_key, corp_jsapi_ticket):
        ticket_key = token_key + CORP_TICKET_SUFFIX
        expire_time = datetime.now().timestamp() + 7200
        self.corp_jsapi_tickets[token_key] = {
            "ticket": corp_jsapi_ticket,
            "expire_time": expire_time,
        }
        ticket_info = {
            "corp_jsapi_ticket": corp_jsapi_ticket,
            "expire_time": expire_time,
        }
        Keys.save_to_file(self.TOKEN_PATH, ticket_key, ticket_info)

    def get_app_jsapi_ticket(self, token_key, refresh=None):
        """读取 app jsapi ticket：内存缓存（按 token_key 隔离）→ 磁盘缓存；
        同 corp ticket，锁键带 APP_TICKET_SUFFIX。

        :param refresh: 无参回调，通常为 CorpApi.refresh_app_jsapi_ticket；回调
            须在刷新成功后回写缓存（调 save_app_jsapi_ticket），否则锁上的等待
            线程命不中新缓存，会逐个重复刷新
        :raises TokenError: 缓存缺失、损坏或已过期，且未提供 refresh
        """
        with self.refresh_guard(token_key + APP_TICKET_SUFFIX):
            try:
                now = datetime.now().timestamp()
                info = self.app_jsapi_tickets.get(token_key)
                if info and info.get("expire_time", float("-inf")) > now:
                    return info["ticket"]

                ticket_key = token_key + APP_TICKET_SUFFIX
                ticket, expire_time = self._load_cached_entry(
                    ticket_key, "app_jsapi_ticket", "ticket"
                )
                self.app_jsapi_tickets[token_key] = {
                    "ticket": ticket,
                    "expire_time": expire_time,
                }
                return ticket
            except TokenError as e:
                if refresh is None:
                    raise
                msg = f"{e!s} refreshing app jsapi ticket..."
                logger.warning(msg)
                return refresh()

    def save_app_jsapi_ticket(self, token_key, app_jsapi_ticket):
        ticket_key = token_key + APP_TICKET_SUFFIX
        expire_time = datetime.now().timestamp() + 7200
        self.app_jsapi_tickets[token_key] = {
            "ticket": app_jsapi_ticket,
            "expire_time": expire_time,
        }
        ticket_info = {
            "app_jsapi_ticket": app_jsapi_ticket,
            "expire_time": expire_time,
        }
        Keys.save_to_file(self.TOKEN_PATH, ticket_key, ticket_info)
