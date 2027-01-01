# CLAUDE.md

本文件为 Claude Code（claude.ai/code）在本仓库中处理代码时提供指引。

## 项目

`pten` 是一个调用飞书 API 和企业微信 API 的 Python 库（src-layout，`src/pten/`），覆盖机器人/应用消息、通讯录、文档、多维表格、回调加解密，外加「notice」提醒助手（生日、天气、LLM 对话）、「tools」工具子包（PyPI 下载量、jev、AI 凭证网关）和「gui」发送控制台。

## 常用命令

```bash
# 可编辑安装（拉取依赖：apscheduler、httpx2、lunardate、openai、pycryptodome、requests、typesafe-sdk；要求 Python >= 3.10，3.10 上 pip 自动解析 typesafe-sdk 0.7.5 / httpx2 <2.15）
pip install -e .
# 测试依赖
pip install "pytest>=3" "pytest-mock>=3"

# 从仓库根目录跑全部测试（conftest.py 会把 src/ 加入 sys.path，无需安装）
pytest

# 跑单个测试 / 文件 / 按关键字筛选
pytest tests/test_keys.py
pytest tests/test_wwmessager.py::test_app_msg_sender
pytest tests/test_wwapi.py -k jsapi

# 启动 GUI 控制台（需 pip install 'pten[gui]'，浏览器自动打开 127.0.0.1:7836，环境变量 PTEN_GUI_PORT 可覆盖端口）
pten-gui        # 等价：python -m pten.gui
```

测试默认从仓库根目录运行。`Keys` 按查找链解析配置文件（显式 `keys_filepath` → `PTEN_KEYS_FILE` 环境变量 → `./pten_keys.ini` → `~/.pten/pten_keys.ini`；前两级严格，后两级探测）；token 缓存（`pten_token.json`）落在解析出的配置文件同目录，日志文件（`pten.log`）相对 CWD 解析。

### 真实 API 测试

大多数测试通过 `pytest-mock` mock 掉 `requests.get`/`requests.post`，配置一律用假凭证 `pten_keys_example.ini`。少数打真实 API 的测试（`test_*_real_key`、生日调度器、`wwcrypt` 的 `VerifyURL`/`DecryptMsg`）由 `tests/conftest.py` 里的开关控制：

- `use_real_keys = True` —— 放开 `test_real_keys.py` 里的真实 API 测试（直接读真实 `pten_keys.ini`；mock 测试无论开关如何都始终用 example 文件）。
- `enable_long_time_tests = True` —— 放开长耗时的 `BlockingScheduler` 生日测试。

## 架构

本节的人类可读图文详版见 `docs/architecture.md`（目录结构、厂商差异对照表、一次 HTTP 调用的生命周期、token 缓存机制、新增端点分步示例）；架构有变化时两边需同步更新，这里只保留指令式摘要。

分层：**高层封装**（各 sender、`Contact`、`Doc`、`FsBitable`、`FsDoc`）组合**厂商适配层**（`wwapi.py`/`fs_api.py`：端点字典 + 配置子类），适配层继承**共享底座** `base_api.AbstractApi`，底座持有**配置与状态** `keys.Keys`。只允许上层依赖下层，同层模块互不依赖。

### 模块速查

- `keys.py` —— 其余模块唯一的配置依赖：查找链解析 + INI 按 mtime/size 指纹缓存复用 + token/ticket 双层缓存（内存 + `pten_token.json`，键为厂商前缀（`ww_`/`ww_suite_`/`ww_suite_corp_`/`ww_provider_`/`fs_`）+ sha1(凭证)，7200s 过期；文件写入锁内原子替换，损坏文件按空缓存自愈）+ 限速器注册表（`get_rate_limiter` 按键隔离，同一凭证的多实例共享滑动窗口配额）。缓存缺失/损坏/过期统一抛 `TokenError`，wwapi/fs_api 只捕获它触发刷新。公开类都接受可选 `keys: Keys` 注入，共享同一份缓存。
- `base_api.py` —— 共享 HTTP 底座：`http_call` 分发、URL 构造、token 替换、`_get_headers` 钩子、响应检查、过期重试；另有 `ApiException`（其子类 `ValidationError`：本地参数/内容校验失败，errCode 固定 -2，双重继承 `ValueError`，旧代码 `except ValueError` 仍兼容）与 `make_token_key`。错误码约定：负数为本地产生（-1 传输/未知、-2 校验），正数一律厂商原生码。
- `wwapi.py` / `fs_api.py` —— 端点字典（逻辑名 → `[shortUrl, method]`）+ 配置子类（WW：`BotApi`/`CorpApi`/`ServiceCorpApi`/`ServiceProviderApi`；飞书：`FsBotApi`/`FsCorpApi`）。服务商 token（suite/corp/provider）同样走 Keys 持久化缓存与 refresh_guard 并发守卫（锁嵌套方向恒为 corp→suite，不会死锁）。
- `wwmessager.py` / `fs_messager.py` —— 消息发送：webhook 机器人经 `utils.RateLimiter` 滑动窗口限速（企微 20 条/分钟，飞书 100 条/分钟且 5 条/秒；限速器按 webhook_key 挂在 `Keys` 上，同 key 多实例共享配额，放行时间戳记在请求实际发出时刻、超限睡眠不漂移窗口）+ 自建应用（WW `AppMsgSender` 按有无 `chatid` 路由；飞书 `FsAppMsgSender` 缺 `receive_id` 时回落 `[fs]` 配置的默认收件人，两者都缺不发请求、抛 `ValidationError`）。全包高层的本地校验失败统一抛 `ValidationError`。
- `wwcontact.py` / `wwdoc.py` —— 通讯录（用 `contact_sync_secret` 而非 `app_secret`）/ wedoc·smartsheet·form 端点。
- `fs_bitable.py` / `fs_doc.py` —— 飞书多维表格 / 文档（docx）高层封装，路径占位符按调用替换；本地校验（空文本、字段预检、块数上限等）抛 `ValidationError`。
- `wwcrypt.py` —— 回调加解密 `WXBizMsgCrypt`，vendored 自 weworkapi_python。
- `notice.py` —— 提醒助手：`Birthday`（农历+阳历，apscheduler 自动排下一年）/ `LLM`（OpenAI 兼容，配置读 `[llm:<name>]` 节或回落 `[notice] llm_*`，显式参数优先；取代 `Deepseek`）/ `Weather`（心知天气）。
- `utils.py` —— 包内公共工具（日志简述 `brief_for_log`/`brief_text`、敏感参数屏蔽 `mask_url`/`mask_args`、滑动窗口限速 `RateLimiter`、图片校验 `is_valid_image`/`image_bytes_filename`），区别于对外的 `tools/` 子包。
- `tools/` —— `PypiStats`（PyPI 下载量）、`Jev`（TypeSafe AI 结构化决策；配置：显式参数 > `[jev]` 段 > SDK 默认）、`ai_gateway/`（LLM 凭证网关：FastAPI server 只发证不代理流量，client 带缓存降级；`import pten.tools` 不触发 server）。
- `gui/` —— NiceGUI 发送控制台（企业微信 `/`、飞书 `/feishu` 两页）；只有 `app.py`/`__main__.py` import nicegui，`import pten` 不引入 GUI 依赖。

### 机制要点

- **占位符两类分工**：token 类（`ACCESS_TOKEN`/`WEBHOOK_KEY` 等）由底座 `_append_token` 自动替换；路径/参数类（`RECEIVE_ID_TYPE`、`APP_TOKEN`/`TABLE_ID`/`RECORD_ID`、`DOCUMENT_ID`/`BLOCK_ID` 等）由高层方法在 `http_call` 前替换。
- **`TOKEN_PLACEHOLDERS` 有序**：更长/更具体的必须排前（`SUITE_ACCESS_TOKEN` 在 `ACCESS_TOKEN` 之前），取第一个命中。
- **飞书 token 走请求头不走 URL**：`FsCorpApi._get_headers` 注入 `Authorization: Bearer`（token 端点自身跳过，避免递归），过期码靠重写 `_refresh_token` 刷新重试。
- **`http_call` 七种分发**：GET/DELETE 把参数经 requests `params=` 传递；POST/PUT/PATCH/DELETE_BODY 带 JSON 请求体（PATCH/DELETE_BODY 服务于飞书 docx 更新/删除块）；POST_FILE 走 multipart（文件对象统一读成 bytes，token 过期重试可安全重发）。带请求体端点自带的查询参数（`user_id_type` 等）由高层经 `_append_args` 拼进 URL。
- **所有请求带超时**：`REQUEST_TIMEOUT`（缺省 `(15, 90)`）与 POST_FILE 专用的 `FILE_TIMEOUT`（缺省 `(15, 360)`）都是 `AbstractApi` 类属性，子类或实例可覆写；新增 `_http_*` 方法时必须透传，requests 缺省 `timeout=None` 会无限等待。
- **`_prepare(url, args)` 统一请求前处理**：token 占位符替换 + DEBUG 模式的调试 URL 改写与日志，各 `_http_*` 共用；`_post_file` 的 `args` 里是文件对象，只走 `_append_token`。
- **响应与重试**：所有响应经 `_parse_response` 统一解析——JSON 优先解析并原样交给 `_check_response` 与过期重试（飞书业务错误随 HTTP 400/403 + 结构化体返回，不能只看状态码短路）；非 JSON 体、或 HTTP 非 2xx 且体不含 code/msg 形状时抛 `ApiException(-1)`（消息带屏蔽 URL 与响应体片段）；成功码非 `0` 抛 `ApiException`；token 过期码自动刷新并重试，最多 3 轮。
- **列表接口共享 `fs_api.fetch_all_pages` 自动翻页**（`fs_bitable` 的 list/search 与 `fs_doc` 的 list_blocks/list_folder_files），条目/下一页标记键名可配；默认 `fetch_all=True` 聚合返回，`False` 单页原样返回。

## 约定

- **新增 API 端点？** 往 `wwapi.py`（或 `fs_api.py`）相应的 `*_API_TYPE` 字典加一条，再在高层类（`Contact`、`Doc`、sender 等）上暴露一个薄方法：构建 `data` 字典并调 `self.api.http_call(...)`。保持邻方法的数据形状与文档链接注释风格；分步示例见 `docs/architecture.md` 第 7 节。
- **接口变更时同步示例：** `examples/` 每个文件只演示一个模块的最常用用法，改公开接口后更新对应示例；示例不以 `test_` 开头（pytest 不收集）。
- **测试中的响应断言：** 企业微信 → `assert_ww_response`（检查 `errcode==0`、`errmsg=="ok"`）；飞书 → `assert_fs_response`（检查 `code==0`、`msg=="success"`）。两者都在 `tests/conftest.py`。
- **日志：** `import pten` 即初始化全包共用的 `logger`（彩色控制台 + 30MB 滚动 `pten.log`）。包内代码用 `from . import logger`，不用 `print`。
- **真实密钥/缓存文件已 gitignore**：`pten_keys.ini`、`pten_token.json`、`ai_gateway_server.ini`、`ai_gateway_cache.json`。提交进库的假凭证 fixture 是 `pten_keys_example.ini`（mock 测试用）与 `ai_gateway_server_example.ini`。
