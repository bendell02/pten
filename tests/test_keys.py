import json
import logging
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import pten
from pten.keys import Keys, TokenError


def test_key_path_not_exist():
    keys = Keys("not_exist.ini")
    with pytest.raises(FileNotFoundError):
        keys.get_bot_weebhook_key()


def _write_keys_ini(path, corpid="x"):
    """写一个最小 keys 文件，corpid 作为标记以区分文件来源"""
    path.write_text(f"[ww]\ncorpid={corpid}\n", encoding="utf-8")


def _patch_home(monkeypatch, home):
    """把 Path.home() 指到给定目录；Windows 上 USERPROFILE/HOME 都要设"""
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))


def _setup_lookup_dirs(tmp_path, monkeypatch, cwd_keys=True, home_keys=True):
    """搭好查找链测试目录：cwd 与 ~/.pten（按需放 pten_keys.ini），返回 home 目录"""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    if cwd_keys:
        _write_keys_ini(cwd / "pten_keys.ini", corpid="cwd")
    home = tmp_path / "home"
    home.mkdir()
    if home_keys:
        (home / ".pten").mkdir()
        _write_keys_ini(home / ".pten" / "pten_keys.ini", corpid="home")
    _patch_home(monkeypatch, home)
    monkeypatch.delenv("PTEN_KEYS_FILE", raising=False)
    return home


def test_keys_filepath_explicit_beats_env(tmp_path, monkeypatch):
    # 显式传入的路径优先级最高，即使环境变量也指向有效文件
    explicit = tmp_path / "explicit.ini"
    _write_keys_ini(explicit, corpid="explicit")
    env_file = tmp_path / "env_keys.ini"
    _write_keys_ini(env_file, corpid="env")
    monkeypatch.setenv("PTEN_KEYS_FILE", str(env_file))

    keys = Keys(str(explicit))
    assert keys.get_key("ww", "corpid") == "explicit"


def test_keys_filepath_explicit_missing_no_fallback(tmp_path, monkeypatch):
    # 显式传入但文件不存在：不回退到环境变量，取 key 时报 FileNotFoundError
    env_file = tmp_path / "env_keys.ini"
    _write_keys_ini(env_file, corpid="env")
    monkeypatch.setenv("PTEN_KEYS_FILE", str(env_file))

    keys = Keys("not_exist.ini")
    assert keys.keys_filepath == Path("not_exist.ini")
    with pytest.raises(FileNotFoundError):
        keys.get_key("ww", "corpid")


def test_keys_filepath_env_var_beats_cwd_and_home(tmp_path, monkeypatch):
    # 环境变量 PTEN_KEYS_FILE 优先于当前目录与 ~/.pten 的探测结果
    _setup_lookup_dirs(tmp_path, monkeypatch)
    env_file = tmp_path / "env_keys.ini"
    _write_keys_ini(env_file, corpid="env")
    monkeypatch.setenv("PTEN_KEYS_FILE", str(env_file))

    keys = Keys()
    assert keys.get_key("ww", "corpid") == "env"


def test_keys_filepath_env_var_missing_no_fallback(tmp_path, monkeypatch):
    # 环境变量指向的文件不存在：严格报错，不回退探测
    monkeypatch.chdir(tmp_path)
    missing = tmp_path / "nope.ini"
    monkeypatch.setenv("PTEN_KEYS_FILE", str(missing))

    keys = Keys()
    assert keys.keys_filepath == missing
    with pytest.raises(FileNotFoundError):
        keys.get_key("ww", "corpid")


def test_keys_filepath_env_var_empty_treated_as_unset(tmp_path, monkeypatch):
    # PTEN_KEYS_FILE 为空串时视为未设置，继续探测当前目录
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    _write_keys_ini(cwd / "pten_keys.ini", corpid="cwd")
    monkeypatch.setenv("PTEN_KEYS_FILE", "")

    keys = Keys()
    assert keys.get_key("ww", "corpid") == "cwd"


def test_keys_filepath_tilde_expanded(tmp_path, monkeypatch):
    # 显式路径与环境变量里的 ~ 展开为用户主目录
    home = tmp_path / "home"
    (home / ".pten").mkdir(parents=True)
    _write_keys_ini(home / ".pten" / "pten_keys.ini", corpid="home")
    _patch_home(monkeypatch, home)

    monkeypatch.setenv("PTEN_KEYS_FILE", "~/.pten/pten_keys.ini")
    keys = Keys()
    assert keys.get_key("ww", "corpid") == "home"

    keys = Keys("~/.pten/pten_keys.ini")
    assert keys.get_key("ww", "corpid") == "home"


def test_keys_filepath_cwd_beats_home(tmp_path, monkeypatch):
    # 当前目录的 pten_keys.ini 优先于 ~/.pten/pten_keys.ini
    _setup_lookup_dirs(tmp_path, monkeypatch)

    keys = Keys()
    assert keys.get_key("ww", "corpid") == "cwd"


def test_keys_filepath_home_fallback(tmp_path, monkeypatch):
    # 当前目录没有时回退到 ~/.pten/pten_keys.ini
    home = _setup_lookup_dirs(tmp_path, monkeypatch, cwd_keys=False)

    keys = Keys()
    assert keys.get_key("ww", "corpid") == "home"
    # token 缓存文件与 keys 文件同目录
    assert keys.TOKEN_PATH == home / ".pten" / "pten_token.json"


def test_keys_filepath_home_unavailable_falls_back_to_cwd(tmp_path, monkeypatch):
    # 无主目录（如容器以无 passwd 条目的 UID 运行）时 Path.home() 抛 RuntimeError，
    # 不应击穿当前目录回退——cwd 有 keys 文件时应正常命中
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    _write_keys_ini(cwd / "pten_keys.ini", corpid="cwd")
    monkeypatch.delenv("PTEN_KEYS_FILE", raising=False)

    def _no_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", _no_home)

    keys = Keys()
    assert keys.get_key("ww", "corpid") == "cwd"


def test_keys_filepath_all_missing(tmp_path, monkeypatch):
    # 四个来源都没有时回落到 ./pten_keys.ini（旧行为），取 key 时报 FileNotFoundError
    _setup_lookup_dirs(tmp_path, monkeypatch, cwd_keys=False, home_keys=False)

    keys = Keys()
    assert keys.keys_filepath == Path("pten_keys.ini")
    assert keys.TOKEN_PATH == Path("pten_token.json")
    with pytest.raises(FileNotFoundError):
        keys.get_key("ww", "corpid")


def test_token_path_follows_keys_file_dir(tmp_path):
    # token 缓存文件跟随 keys 文件所在目录，实际写入也落在该目录
    ini = tmp_path / "sub" / "keys.ini"
    ini.parent.mkdir()
    _write_keys_ini(ini, corpid="x")
    keys = Keys(str(ini))
    assert keys.TOKEN_PATH == tmp_path / "sub" / "pten_token.json"

    keys.save_access_token("ww_x", "token")
    assert (tmp_path / "sub" / "pten_token.json").is_file()


def test_save_token_cache_write_failure_not_fatal(tmp_path):
    # token 缓存写入失败（如 keys 文件所在目录只读）时仅告警不抛异常，内存缓存不受影响
    ini = tmp_path / "keys.ini"
    _write_keys_ini(ini)
    keys = Keys(str(ini))
    keys.TOKEN_PATH = tmp_path  # 目录不可作为文件写入，模拟只读目录

    keys.save_access_token("ww_x", "token")
    assert keys.access_tokens["ww_x"]["access_token"] == "token"


@pytest.mark.parametrize(
    "section,option,expected",
    [
        ("ww", "app_aes_key", "9z1Cj9cSd7WtEV3hOWo5iMQlFkSP9Td1ejzsV9WhCmO"),
        ("ww", "app_agentid", "1000005"),
        ("ww", "app_secret", "jVJF_EBWCVA_KVi_89YnY1T1bPD8-0PdqQ2rXc_Pgmj5"),
        ("ww", "app_token", "zJdPmXg8E4J1mMdnzP8d"),
        ("ww", "contact_sync_secret", "G4PC19fIwfsykabdv_drNVlOIe_crBvay3sUX8DhGss"),
        ("ww", "corpid", "wwdb63ff5ae01cd4b4"),
        ("ww", "webhook_key", "7ande764-52a4-43d7-a252-05e8abcdb863"),
        ("fs", "receive_id", "ou_84a7b7e2d5219af3c6b0e4d8a2f1c5d6"),
        ("notice", "deepseek_api_key", "sk-0a6e5b4e8b4c0e1a5b6b8e0e4d5aefb"),
        ("notice", "seniverse_api_key", "v5bFw3o1pSmbGvuEN"),
    ],
)
def test_get_key(key_filepath_example, section, option, expected):
    keys = Keys(key_filepath_example)
    assert keys.get_key(section, option) == expected


@pytest.mark.parametrize(
    "section,options,expected",
    [
        (
            "proxies",
            ["http", "https"],
            {
                "http": "http://xxx:xxx@xxx.xxx.xxx.xxx:8888",
                "https": "http://xxx:xxx@xxx.xxx.xxx.xxx:8888",
            },
        )
    ],
)
def test_get_keys(key_filepath_example, section, options, expected):
    keys = Keys(key_filepath_example)
    assert keys.get_keys(section, options) == expected


def test_get_debug_mode(key_filepath_example):
    keys = Keys(key_filepath_example)
    assert keys.get_debug_mode() is False

    keys_no_debug_mode = Keys("pten_keys_example_min.ini")
    assert keys_no_debug_mode.get_debug_mode() is False


def test_debug_mode_sets_logger_level(tmp_path):
    # debug_mode=true 时构造 Keys 应放开 DEBUG 级别，false 恢复 INFO
    ini_debug = tmp_path / "keys_debug.ini"
    ini_debug.write_text("[globals]\ndebug_mode=True\n", encoding="utf-8")
    ini_no_debug = tmp_path / "keys_no_debug.ini"
    ini_no_debug.write_text("[globals]\ndebug_mode=False\n", encoding="utf-8")
    try:
        Keys(str(ini_debug))
        assert pten.logger.level == logging.DEBUG
        Keys(str(ini_no_debug))
        assert pten.logger.level == logging.INFO
    finally:
        pten.logger.setLevel(logging.INFO)


def test_proxies(key_filepath_example):
    keys = Keys(key_filepath_example)
    proxies_expected = {
        "http": "http://xxx:xxx@xxx.xxx.xxx.xxx:8888",
        "https": "http://xxx:xxx@xxx.xxx.xxx.xxx:8888",
    }
    assert keys.get_proxies() == proxies_expected

    keys_no_proxies = Keys("pten_keys_example_min.ini")
    assert keys_no_proxies.get_proxies() is None


def test_bot_weebhook_key(key_filepath_example):
    keys = Keys(key_filepath_example)
    assert keys.get_bot_weebhook_key() == "7ande764-52a4-43d7-a252-05e8abcdb863"


def test_bot_weebhook_key_isolated_by_section(key_filepath_example):
    """同一 Keys 共享给 ww/fs 两个机器人时，各回各段的 key，缓存互不串扰。"""
    ww_key = "7ande764-52a4-43d7-a252-05e8abcdb863"
    fs_key = "cb46342e-4ecb-436c-b91d-6abcabc8c033e"

    keys = Keys(key_filepath_example)
    assert keys.get_bot_weebhook_key("ww") == ww_key
    assert keys.get_bot_weebhook_key("fs") == fs_key

    # 读取顺序无关：先 fs 后 ww（缺省段）同样各回各的
    keys_reversed = Keys(key_filepath_example)
    assert keys_reversed.get_bot_weebhook_key("fs") == fs_key
    assert keys_reversed.get_bot_weebhook_key() == ww_key


def test_bot_api_ww_fs_share_one_keys(key_filepath_example):
    """复现原始症状：ww/fs 两个 BotApi 共享同一 Keys，各取各段 webhook_key。"""
    from pten.fs_api import FsBotApi
    from pten.wwapi import BotApi

    keys = Keys(key_filepath_example)
    ww_bot = BotApi(keys=keys)
    fs_bot = FsBotApi(keys=keys)
    assert ww_bot.webhook_key == "7ande764-52a4-43d7-a252-05e8abcdb863"
    assert fs_bot.webhook_key == "cb46342e-4ecb-436c-b91d-6abcabc8c033e"


def test_get_log_path_default(key_filepath_example):
    # pten_keys_example.ini 中 log_path 被注释掉，回退默认值
    keys = Keys(key_filepath_example)
    assert keys.get_log_path() == pten.DEFAULT_LOG_PATH


def test_get_log_path_configured(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ini = tmp_path / "keys_with_log_path.ini"
    ini.write_text("[globals]\ndebug_mode=False\nlog_path=my.log\n", encoding="utf-8")
    keys = Keys(str(ini))
    # 配置值应被原样读出
    assert keys.get_log_path() == "my.log"
    # 构造 Keys 时应顺带把日志 handler 切到该路径
    expected = os.path.normpath(os.path.join(str(tmp_path), "my.log"))
    assert os.path.normpath(pten._current_log_path) == expected


def test_access_token_cache_per_key(key_filepath_example, tmp_path):
    keys = Keys(key_filepath_example)
    # token 缓存文件重定向到临时目录
    keys.TOKEN_PATH = tmp_path / "pten_token.json"

    keys.save_access_token("ww_xxx", "ww-token")
    keys.save_access_token("fs_yyy", "fs-token")

    # 多个 token_key（企业微信 ww_* / 飞书 fs_*）在同一实例上互不串扰
    assert keys.get_access_token("ww_xxx") == "ww-token"
    assert keys.get_access_token("fs_yyy") == "fs-token"


def test_optional_config_missing(tmp_path):
    # 可选配置（contact_sync_secret / fs 默认接收者）未写入时返回 None 而不是
    # 抛异常——contact_sync_secret 曾因捕获了错误的异常类型导致兜底从未生效
    ini = tmp_path / "keys_min.ini"
    ini.write_text("[ww]\ncorpid=x\n[fs]\napp_id=cli_x\n", encoding="utf-8")
    keys = Keys(str(ini))
    assert keys.get_contact_sync_secret() is None
    assert keys.get_fs_receive_id() is None
    assert keys.get_fs_receive_id_type() is None


def test_keys_file_utf8_comment(tmp_path):
    # UTF-8 保存的中文注释应能正常读取（本地编码非 UTF-8 时曾触发解码错误）
    ini = tmp_path / "keys_utf8.ini"
    ini.write_text("[fs]\n;中文注释\nreceive_id=ou_x\n", encoding="utf-8")
    keys = Keys(str(ini))
    assert keys.get_key("fs", "receive_id") == "ou_x"


def test_keys_file_utf8_bom(tmp_path):
    # Windows 记事本保存的 UTF-8 with BOM 同样应能正常读取
    # （用 utf-8 读会抛 MissingSectionHeaderError，不被 UnicodeDecodeError 回退捕获）
    ini = tmp_path / "keys_bom.ini"
    ini.write_text("[fs]\n;中文注释\nreceive_id=ou_x\n", encoding="utf-8-sig")
    keys = Keys(str(ini))
    assert keys.get_key("fs", "receive_id") == "ou_x"


def test_list_llm_providers(tmp_path):
    ini = tmp_path / "keys.ini"
    ini.write_text(
        "[notice]\nseniverse_api_key=k\n"
        "[llm:openai]\nbase_url=x\napi_key=y\nmodel=z\n"
        "[llm:qwen]\nbase_url=x\napi_key=y\nmodel=z\n",
        encoding="utf-8",
    )
    keys = Keys(str(ini))
    # 按文件中出现顺序返回所有 [llm:<name>] 段的 name
    assert keys.list_llm_providers() == ["openai", "qwen"]


# ---- INI 解析缓存：按文件指纹复用，不再每次 get_key 全量重读 ----


def _make_keys(tmp_path):
    """最小 keys 环境：INI 落在 tmp_path，token 缓存文件也重定向到 tmp_path"""
    ini = tmp_path / "keys.ini"
    _write_keys_ini(ini)
    keys = Keys(str(ini))
    keys.TOKEN_PATH = tmp_path / "pten_token.json"
    return keys


def test_ini_parsed_once_until_file_changes(tmp_path, monkeypatch):
    # 指纹不变时多次取 key 零磁盘读；文件内容 + 指纹变化后自动重读
    ini = tmp_path / "keys.ini"
    _write_keys_ini(ini, corpid="old")
    keys = Keys(str(ini))

    read_paths = []
    original_read = Keys._read_keys_file

    def counting_read(self, cfg, path):
        read_paths.append(path)
        return original_read(self, cfg, path)

    monkeypatch.setattr(Keys, "_read_keys_file", counting_read)

    assert keys.get_key("ww", "corpid") == "old"
    assert keys.get_keys("ww", ["corpid"]) == {"corpid": "old"}
    # 构造时已加载过且文件未变：全部命中内存解析结果，不再读盘
    assert read_paths == []

    # 改写内容并显式推进 mtime（规避文件系统 mtime 粒度问题）→ 下次取 key 读到新值
    _write_keys_ini(ini, corpid="new")
    future = time.time() + 5
    os.utime(ini, (future, future))
    assert keys.get_key("ww", "corpid") == "new"
    assert len(read_paths) == 1


def test_get_key_missing_file_still_raises(tmp_path):
    # 缓存化不改变「文件不存在」的报错行为
    keys = Keys(str(tmp_path / "nope.ini"))
    with pytest.raises(FileNotFoundError):
        keys.get_key("ww", "corpid")


def test_get_key_directory_path_raises_file_not_found(tmp_path):
    # 目录当 keys 文件传入：stat 成功但非常规文件，仍报 FileNotFoundError（而非 KeyConfigError）
    keys = Keys(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        keys.get_key("ww", "corpid")


# ---- token / ticket：类型化异常 TokenError ----


def test_get_access_token_raises_token_error(tmp_path):
    keys = _make_keys(tmp_path)

    # 缓存文件不存在 → TokenError（调用方据此触发刷新）
    with pytest.raises(TokenError):
        keys.get_access_token("ww_x")

    # 条目已过期 → TokenError
    Keys.save_to_file(keys.TOKEN_PATH, "ww_x", {"access_token": "t", "expire_time": 1})
    with pytest.raises(TokenError):
        keys.get_access_token("ww_x")

    # 条目结构损坏（缺 access_token 字段）→ TokenError，且不污染内存缓存
    Keys.save_to_file(keys.TOKEN_PATH, "ww_y", {"expire_time": time.time() + 100})
    with pytest.raises(TokenError):
        keys.get_access_token("ww_y")
    assert "ww_y" not in keys.access_tokens


def test_token_file_oserror_becomes_token_error(tmp_path, monkeypatch):
    # PermissionError 等环境异常（如杀软短暂独占缓存文件）也归一为 TokenError → 调用方可走刷新
    keys = _make_keys(tmp_path)

    def denied(*args, **kwargs):
        raise PermissionError("locked by another process")

    monkeypatch.setattr(Keys, "load_from_file", staticmethod(denied))
    with pytest.raises(TokenError):
        keys.get_access_token("ww_x")


def test_jsapi_ticket_raises_token_error_and_roundtrips(tmp_path):
    keys = _make_keys(tmp_path)

    with pytest.raises(TokenError):
        keys.get_corp_jsapi_ticket("ww_x")
    with pytest.raises(TokenError):
        keys.get_app_jsapi_ticket("ww_x")

    keys.save_corp_jsapi_ticket("ww_x", "corp-ticket")
    keys.save_app_jsapi_ticket("ww_x", "app-ticket")
    assert keys.get_corp_jsapi_ticket("ww_x") == "corp-ticket"
    assert keys.get_app_jsapi_ticket("ww_x") == "app-ticket"

    # 内存缓存过期、磁盘条目也过期 → TokenError
    keys.corp_jsapi_tickets["ww_x"]["expire_time"] = 1
    Keys.save_to_file(
        keys.TOKEN_PATH,
        "ww_x_corp_jsapi_ticket",
        {"corp_jsapi_ticket": "t", "expire_time": 1},
    )
    with pytest.raises(TokenError):
        keys.get_corp_jsapi_ticket("ww_x")


def test_jsapi_ticket_isolated_by_token_key(tmp_path):
    """同一 Keys 被两套凭证共享时，corp/app ticket 各按 token_key 隔离。"""
    keys = _make_keys(tmp_path)

    keys.save_corp_jsapi_ticket("ww_a", "corp-a")
    keys.save_corp_jsapi_ticket("ww_b", "corp-b")
    keys.save_app_jsapi_ticket("ww_a", "app-a")
    keys.save_app_jsapi_ticket("ww_b", "app-b")
    assert keys.get_corp_jsapi_ticket("ww_a") == "corp-a"
    assert keys.get_corp_jsapi_ticket("ww_b") == "corp-b"
    assert keys.get_app_jsapi_ticket("ww_a") == "app-a"
    assert keys.get_app_jsapi_ticket("ww_b") == "app-b"

    # ww_a 的内存与磁盘条目都过期 → ww_a 抛 TokenError，ww_b 的命中不受影响
    keys.corp_jsapi_tickets["ww_a"]["expire_time"] = 1
    Keys.save_to_file(
        keys.TOKEN_PATH,
        "ww_a_corp_jsapi_ticket",
        {"corp_jsapi_ticket": "corp-a", "expire_time": 1},
    )
    with pytest.raises(TokenError):
        keys.get_corp_jsapi_ticket("ww_a")
    assert keys.get_corp_jsapi_ticket("ww_b") == "corp-b"


# ---- token 缓存文件：损坏自愈 + 原子写 + 并发安全 ----


def test_corrupted_token_cache_self_heals(tmp_path):
    keys = _make_keys(tmp_path)
    keys.TOKEN_PATH.write_text("{corrupted!!", encoding="utf-8")

    # 读取路径：损坏文件视为无可用缓存 → TokenError，调用方可走刷新
    with pytest.raises(TokenError):
        keys.get_access_token("ww_x")
    # load_from_file 对损坏文件按空 dict 处理 → KeyError（不再是 JSONDecodeError）
    with pytest.raises(KeyError):
        Keys.load_from_file(keys.TOKEN_PATH, "ww_x")

    # 写入路径：合并损坏文件不再抛异常，直接重建为合法 JSON
    keys.save_access_token("ww_x", "fresh-token")
    data = json.loads(keys.TOKEN_PATH.read_text(encoding="utf-8"))
    assert data["ww_x"]["access_token"] == "fresh-token"
    assert keys.get_access_token("ww_x") == "fresh-token"


def test_non_utf8_token_cache_self_heals(tmp_path):
    keys = _make_keys(tmp_path)
    keys.TOKEN_PATH.write_bytes(b'{"ww_x": {"access_token": "\xff\xfe\x9c garbage')

    # 写入路径：UnicodeDecodeError 不是 OSError，此前会击穿 save_to_file；现按空缓存重建
    keys.save_access_token("ww_y", "fresh-token")
    data = json.loads(keys.TOKEN_PATH.read_text(encoding="utf-8"))
    assert data["ww_y"]["access_token"] == "fresh-token"

    # 读取路径同样按空缓存处理 → TokenError（不再是 UnicodeDecodeError）
    with pytest.raises(TokenError):
        keys.get_access_token("ww_x")


def test_string_expire_time_entry_does_not_crash(tmp_path):
    # 手工编辑/损坏条目：expire_time 为数字字符串。第一次 get 正常；
    # 第二次命中内存缓存时比较不应再抛 TypeError（str > float）
    keys = _make_keys(tmp_path)
    entry = {"access_token": "t", "expire_time": str(time.time() + 3600)}
    keys.TOKEN_PATH.write_text(json.dumps({"ww_x": entry}), encoding="utf-8")

    assert keys.get_access_token("ww_x") == "t"
    assert keys.get_access_token("ww_x") == "t"
    # 内存缓存中的 expire_time 已归一化为 float
    assert isinstance(keys.access_tokens["ww_x"]["expire_time"], float)


def test_save_token_atomic_write_no_tmp_leftover(tmp_path):
    keys = _make_keys(tmp_path)
    for i in range(5):
        keys.save_access_token(f"ww_{i}", f"t{i}")

    # 原子替换不残留临时文件，内容为含全部键的合法 JSON
    leftovers = [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []
    data = json.loads(keys.TOKEN_PATH.read_text(encoding="utf-8"))
    assert len(data) == 5


def test_concurrent_save_token_cache_keeps_all_entries(tmp_path):
    # 并发读改写（模拟主线程与 APScheduler job 线程同时刷 token）：
    # 文件始终是合法 JSON，且所有条目都在（锁内读改写不丢更新）
    keys = _make_keys(tmp_path)
    threads_n, saves_n = 4, 25

    def worker(i):
        for j in range(saves_n):
            Keys.save_to_file(keys.TOKEN_PATH, f"k_{i}_{j}", {"v": j})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    data = json.loads(keys.TOKEN_PATH.read_text(encoding="utf-8"))
    assert len(data) == threads_n * saves_n


# ---- token 刷新：并发击穿保护（refresh_guard 双重检查锁定）----


def _make_example_keys(tmp_path):
    """example 假凭证的 Keys，token 缓存文件重定向到 tmp_path，避免污染仓库根目录"""
    keys = Keys("pten_keys_example.ini")
    keys.TOKEN_PATH = tmp_path / "pten_token.json"
    return keys


def test_refresh_guard_isolated_by_cache_key(tmp_path):
    keys = _make_keys(tmp_path)

    # 同键同锁，不同键不同锁
    assert keys.refresh_guard("ww_x") is keys.refresh_guard("ww_x")
    assert keys.refresh_guard("ww_x") is not keys.refresh_guard(
        "ww_x_corp_jsapi_ticket"
    )


def test_get_access_token_with_refresh_callback(tmp_path):
    # Keys 级「取或刷新」：未命中时在守卫锁内调 refresh 并返回其结果；命中则不调
    keys = _make_keys(tmp_path)
    calls = []

    def refresh():
        calls.append(1)
        keys.save_access_token("ww_x", "fresh-token")
        return "fresh-token"

    assert keys.get_access_token("ww_x", refresh=refresh) == "fresh-token"
    assert len(calls) == 1

    # 缓存命中 → 不触发刷新
    assert keys.get_access_token("ww_x", refresh=refresh) == "fresh-token"
    assert len(calls) == 1

    # 不传 refresh 时保持纯读取行为：未命中仍抛 TokenError
    with pytest.raises(TokenError):
        keys.get_access_token("ww_y")


def test_concurrent_access_token_refresh_only_once(tmp_path, mocker):
    # 并发击穿：线程在守卫锁上串行，只有第一个真正刷新，其余命中新缓存
    from pten.wwapi import CorpApi

    keys = _make_example_keys(tmp_path)
    api = CorpApi(keys=keys)

    threads_n = 8
    barrier = threading.Barrier(threads_n)
    refresh_calls = []
    calls_lock = threading.Lock()

    def slow_refresh():
        with calls_lock:
            refresh_calls.append(1)
        time.sleep(0.05)  # 模拟网络往返，让其余线程都堆在过期缓存上
        keys.save_access_token(api._token_key, "fresh-token")
        return "fresh-token"

    mocker.patch.object(api, "refresh_access_token", side_effect=slow_refresh)

    results = []
    results_lock = threading.Lock()

    def worker():
        barrier.wait()
        token = api.get_access_token()
        with results_lock:
            results.append(token)

    threads = [threading.Thread(target=worker) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert not any(t.is_alive() for t in threads)
    assert len(refresh_calls) == 1
    assert results == ["fresh-token"] * threads_n


def test_ticket_refresh_nests_token_guard_no_deadlock(tmp_path, mocker):
    # ticket 与 token 同时过期：ticket 刷新链路嵌套获取 token 锁，
    # 锁按键隔离 → 不死锁（共用同一把不可重入的 Lock 则本用例会挂死）
    from pten.wwapi import CorpApi

    keys = _make_example_keys(tmp_path)
    api = CorpApi(keys=keys)

    def fake_get(url, *args, **kwargs):
        if "gettoken" in url:
            body = {"errcode": 0, "errmsg": "ok", "access_token": "fake-token"}
        else:
            body = {"errcode": 0, "errmsg": "ok", "ticket": "fake-ticket"}
        return MagicMock(json=lambda: body)

    mock_get = mocker.patch("requests.get", side_effect=fake_get)

    result = {}

    def run():
        result["ticket"] = api.get_corp_jsapi_ticket()

    t = threading.Thread(target=run)
    t.start()
    t.join(timeout=10)

    assert not t.is_alive(), "get_corp_jsapi_ticket 10s 未返回（嵌套刷新死锁？）"
    assert result["ticket"] == "fake-ticket"
    # token 与 ticket 各真实请求一次
    assert mock_get.call_count == 2


def test_get_rate_limiter_shared_by_key(tmp_path):
    # 同键同限速器实例、不同键互不影响：sender 注入同一 Keys 时按凭证共享限速配额
    keys = _make_example_keys(tmp_path)
    limiter_a = keys.get_rate_limiter("ww_bot:k1", (20, 60))
    limiter_b = keys.get_rate_limiter("ww_bot:k1", (20, 60))
    limiter_c = keys.get_rate_limiter("ww_bot:k2", (20, 60))
    assert limiter_a is limiter_b
    assert limiter_a is not limiter_c
    assert limiter_a.windows == ((20, 60),)


def test_get_rate_limiter_windows_mismatch_warns(tmp_path, caplog):
    # 同键传入不同窗口：沿用既有实例并告警，不静默吞掉配置漂移
    keys = _make_example_keys(tmp_path)
    limiter = keys.get_rate_limiter("ww_bot:k1", (20, 60))
    again = keys.get_rate_limiter("ww_bot:k1", (30, 60))
    assert again is limiter
    assert again.windows == ((20, 60),)
    assert "ww_bot:k1" in caplog.text
    assert "被忽略" in caplog.text
