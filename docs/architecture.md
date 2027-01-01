# pten 代码架构

本文面向想读懂 pten 源码、或准备给它贡献代码的开发者，回答三个问题：**代码放在哪**（目录结构）、**怎么分层**（架构设计）、**一次调用怎么走完**（HTTP 生命周期）。各功能的用法教程见 docs/，可直接运行的最小示例见 `examples/`，本文只讲代码本身。

## 1. 总览

pten 是一个调用飞书开放平台、企业微信 API 的 Python 库（src-layout，`src/pten/`）。核心设计一句话：**两个厂商的 API 客户端共享同一个 HTTP 底座（`base_api`），厂商差异全部收敛为「配置子类」**——接入一个新厂商，只需要继承共享底座、设置几个类属性（基础 URL、响应字段名、token 占位符、过期错误码）并维护一张端点字典，不用碰任何 HTTP 逻辑。

三条设计原则贯穿整个代码库：

- **配置只有一份**：所有模块的配置读取都经过 `keys.py` 的 `Keys`，配置文件按「显式路径 → 环境变量 → 当前目录 → 用户主目录」查找链解析（详见 [docs 06](06_pten配置文件查找顺序：环境变量、当前目录、用户主目录.md)）
- **厂商差异收敛为配置**：HTTP 拼装、token 替换、响应检查、过期重试写在底座一处；厂商子类只声明「我不一样在哪」
- **高层封装很薄**：一个端点 = 端点字典里一行 + 高层类里一个薄方法，没有藏起来的逻辑

## 2. 目录结构

```
pten/
├── src/pten/              # 包源码（src-layout）
│   ├── __init__.py        # import 即初始化 logger（彩色控制台 + 滚动文件）
│   ├── keys.py            # 配置与状态：配置文件解析 + token/ticket 缓存
│   ├── base_api.py        # 共享 HTTP 底座
│   ├── wwapi.py           # 企业微信适配层（端点字典 + 4 个子类）
│   ├── fs_api.py          # 飞书适配层（端点字典 + 2 个子类）
│   ├── wwmessager.py      # 企业微信消息发送
│   ├── fs_messager.py     # 飞书消息发送
│   ├── wwcontact.py       # 企业微信通讯录
│   ├── wwdoc.py           # 企业微信智能文档 / 表格 / 收集表
│   ├── fs_bitable.py      # 飞书多维表格
│   ├── fs_doc.py          # 飞书文档（docx）
│   ├── notice.py          # 提醒助手（生日 / 天气 / LLM）
│   ├── tools/             # 工具子包
│   │   ├── __init__.py    # re-export 各工具类
│   │   ├── pypi_stats.py  # PyPI 包下载量查询（pypistats.org）
│   │   ├── jev.py         # TypeSafe AI jev 模型调用（System One API）
│   │   └── ai_gateway/    # LLM 凭证网关（server + client）
│   │       ├── __init__.py    # 导出客户端类（不 import server）
│   │       ├── protocol.py    # 信封解析 + 密钥屏蔽（叶模块）
│   │       ├── issuer.py      # 服务端发证纯逻辑 + 配置加载
│   │       ├── server.py      # FastAPI HTTP 层（create_app 工厂）
│   │       └── client.py      # AIGatewayClient + AIGatewayLLM
│   ├── gui/               # NiceGUI 机器人消息发送控制台（pip install pten[gui]）
│   │   ├── __init__.py    # 仅 docstring：import pten.gui 不加载 nicegui
│   │   ├── app.py         # 两页装配（企业微信 / 飞书机器人发送），import nicegui
│   │   └── __main__.py    # python -m pten.gui 入口
│   ├── utils.py           # 公共工具函数（brief_for_log、RateLimiter、is_valid_image 等，供包内各模块共享）
│   └── wwcrypt.py         # 回调消息加解密（vendored）
├── tests/                 # pytest 测试（conftest.py 会把 src/ 加入 sys.path）
├── docs/                  # 教程与架构文档
├── examples/              # 最小可运行示例（ww / fs / notice / tools 分组，真实调用 API）
├── pten_keys_example.ini  # 假凭证配置示例（提交进库，mock 测试用）
├── pten_keys.ini          # 本地真实配置（gitignore）
├── pten_token.json        # token 缓存（运行时生成，gitignore；跟随配置文件目录）
├── pten.log               # 日志（运行时生成，gitignore；相对 CWD）
└── setup.py / README.md / README.en.md / ReleaseNote.md / CLAUDE.md
```

## 3. 分层架构

```
高层封装层    用户直接使用的类，组合下层的 API 客户端
  · wwmessager.py   MsgSender / BotMsgSender / AppMsgSender
  · fs_messager.py  FsMsgSender / FsBotMsgSender / FsAppMsgSender
  · wwcontact.py    Contact
  · wwdoc.py        Doc
  · fs_bitable.py   FsBitable / FsFieldType
  · fs_doc.py       FsDoc
        │  组合：高层持有一个厂商 API 客户端实例
        ▼
厂商适配层    只提供「配置」：继承共享底座，设类属性 + 维护端点字典
  · wwapi.py   BotApi / CorpApi / ServiceCorpApi / ServiceProviderApi
  · fs_api.py  FsBotApi / FsCorpApi
        │  继承：厂商子类 extends base_api.AbstractApi
        ▼
共享底座    base_api.AbstractApi
  http_call 分发 / URL 构造 / token 替换 / 响应检查 / 过期重试
        │  组合：底座持有一个 Keys 实例
        ▼
配置与状态    keys.Keys
  配置文件查找链 + token/ticket 双层缓存 + 限速器注册表（按凭证共享）

独立模块（不在分层栈上，仅依赖 keys 或无依赖）
  · utils.py      brief_for_log / RateLimiter / is_valid_image 等公共工具（供高层 sender 与 keys 共享，不依赖 keys/base_api）
  · notice.py     Notice / Birthday / LLM / Deepseek / Weather
  · tools/        PypiStats（PyPI 下载量查询）、Jev（TypeSafe AI jev 模型）等工具
  · tools/ai_gateway/  LLM 凭证网关（复用 wwcrypt 信封；详见 §4）
  · wwcrypt.py    WXBizMsgCrypt（回调加解密，vendored 自 weworkapi_python）
  · __init__.py   logger 初始化（import pten 即触发）
```

依赖规则：**只允许上层依赖下层，同层模块互不依赖**（`wwmessager` 与 `fs_messager` 之间没有 import）。这条规则保证了「加一个新厂商」不会碰到任何旧厂商的代码。

## 4. 各层详解

### 4.1 配置与状态层 — `keys.py`

`Keys` 是所有其他模块唯一的配置依赖，负责四件事：

- **定位并读取配置文件**：查找链（显式路径 → `PTEN_KEYS_FILE` → `./pten_keys.ini` → `~/.pten/pten_keys.ini`，前两级严格、后两级探测）由 `_resolve_keys_filepath` 实现；文件按 UTF-8 读，失败回落本机编码以兼容老的 GBK 文件。节（section）包括 `ww` / `fs` / `globals` / `proxies` / `notice` / `jev`，以及任意多个 `[llm:<name>]` provider 节（`list_llm_providers` 枚举）。解析结果按文件 `(st_mtime_ns, st_size)` 指纹缓存复用（`_get_cfg`）：指纹未变时取 key 零磁盘 I/O，变了自动重读——「改了 keys 文件何时生效」有统一答案
- **提供类型化读取**：`get_key` / `get_keys` / `get_debug_mode` / `get_log_path` / `get_proxies` / `get_bot_weebhook_key` / `get_contact_sync_secret` / `get_fs_receive_id*` 等
- **持有 token/ticket 缓存**（详见第 6 节）：内存字典 + `pten_token.json` 持久化，两者都跟随最终解析出的配置文件所在目录
- **持有限速器注册表**：`get_rate_limiter(limiter_key, *windows)` 按键返回共享的 `utils.RateLimiter`（同键同实例，窗口参数仅首次创建时生效）。机器人 sender 以 `"ww_bot:" / "fs_bot:" + webhook_key` 为键取用——服务端频控按凭证计数而非按客户端实例，注入同一 `Keys` 的多个 sender 对同一 webhook 自然共享滑动窗口

所有公开类都接受 `keys_filepath=None`（触发查找链）和一个可选的 `keys: Keys`——注入同一个 `Keys` 实例即可让企业微信和飞书模块**共享一份 token 缓存**（限速器注册表同理）。

### 4.2 共享底座 — `base_api.py`

`AbstractApi` 是企业微信、飞书两条线共用的 HTTP 管道，一个方法串起所有请求：`http_call(urlType, args)`。它负责：

- **分发**：按端点的 method 字段路由到 `POST` / `GET` / `POST_FILE` / `DELETE` / `PUT` / `DELETE_BODY` / `PATCH` 七种执行路径——GET 和 DELETE 把 `args` 经 requests 的 `params=` 作为查询参数传递（自动百分号编码），POST、PUT、PATCH 和 DELETE_BODY 把 `args` 作为 JSON 请求体（PATCH 用于飞书 docx「更新块」，DELETE_BODY 用于飞书 docx「删除块」这类带请求体的 DELETE），POST_FILE 走 multipart 上传（`_post_file` 会摘掉 `Content-Type`，让 requests 自动生成 boundary；查询串的 type 参数可选——企业微信媒体上传传 type，飞书素材上传走纯表单、字段混排在 `files` 里；文件对象由 `_normalize_files` 统一读成 bytes 并关闭句柄，token 过期重试可安全重发）。带请求体的端点若自带查询参数（fs_bitable / fs_doc 的 `user_id_type`、搜索翻页的 `page_token` 等），由高层经 `_append_args`（urlencode）拼进 URL
- **URL 构造**：`_make_url` = `BASE_URL` + shortUrl
- **token 惰性替换**：`_append_token` 按 `TOKEN_PLACEHOLDERS` 声明的顺序找第一个命中的占位符，调对应 getter 替换进 URL
- **请求前准备**：`_prepare(url, args)` 把 token 替换与 DEBUG 模式的调试 URL 改写/日志收在一处，供 `_http_post` / `_http_get` / `_http_delete` / `_http_request_body` 共用（`_post_file` 的 `args` 里装的是文件对象，只走 `_append_token`，因此 DEBUG 模式下也不会被 `_debug_url` 追加 debug 参数）；调试日志的参数部分经 `mask_args` + `urlencode` 输出，与 requests 实际发出的一致
- **厂商请求头钩子**：`_get_headers(url)` 默认返回空 dict，由厂商子类按需重写（飞书在这里注入 `Authorization: Bearer`）
- **超时**：每个请求都带 `timeout`——普通请求取 `REQUEST_TIMEOUT`（缺省 `(15, 90)`，即连接 15s / 读取 90s），`POST_FILE` 上传素材取放宽的 `FILE_TIMEOUT`（缺省 `(15, 360)`）。两者都是类属性，子类或实例可覆写。requests 缺省 `timeout=None` 表示无限等待，网络黑洞（防火墙静默丢包、VPN/代理切换）时会把调用线程永久挂死：APScheduler 的 job 线程被逐个吃光后，定时提醒会静默停摆且进程不退出
- **响应解析与检查**：`_parse_response` 是所有 `_http_*` 的统一出口——JSON 优先解析、原样放行给后续检查（飞书业务错误含 token 过期 99991661/99991663 随 HTTP 400/403 + 结构化错误体返回，不能只看 HTTP 状态短路）；响应体非 JSON、或 HTTP 非 2xx 且体不是 code/msg 形状时抛 `ApiException(-1)`，消息带屏蔽后的 URL、状态码与响应体片段；解析成功后 `_check_response` 读 `RESPONSE_CODE_FIELD` / `RESPONSE_MSG_FIELD`，非 0 抛 `ApiException(errCode, errMsg)`
- **过期重试**：响应码落在 `TOKEN_EXPIRED_CODES` 里时，`_refresh_token` 调对应的 `refresh_*` 后重试，整个调用最多 3 轮

模块级还有三个公共件：`ApiException`（远端业务 / 传输层错误）、其子类 `ValidationError`（本地参数/内容校验失败，errCode 固定 -2；**双重继承 `ValueError`**，旧代码 `except ValueError` 依然捕获，高层封装的本地校验自 v0.5.0 起统一抛它、不再返回错误 dict）和 `make_token_key(prefix, *credentials)`（token 缓存键，见第 6 节）。错误码约定：**负数为本地产生**（-1 传输/未知、-2 参数校验），**正数一律厂商原生码**。

### 4.3 厂商适配层 — `wwapi.py` / `fs_api.py`

两个模块结构对称：一个配置基类（继承 `base_api.AbstractApi`）+ 若干端点字典 + 若干具体子类。端点字典把逻辑名映射为 `[shortUrl, method]`，URL 里带占位符（`ACCESS_TOKEN`、`WEBHOOK_KEY`、`APP_TOKEN`……），由底座或调用方替换。

两家厂商的配置差异一览：

| 类属性 / 钩子 | 企业微信 `wwapi` | 飞书 `fs_api` |
|---|---|---|
| `BASE_URL` | `https://qyapi.weixin.qq.com` | `https://open.feishu.cn/open-apis` |
| `RESPONSE_CODE_FIELD` / `MSG_FIELD` | `errcode` / `errmsg` | `code` / `msg` |
| token 携带方式 | URL 占位符（`ACCESS_TOKEN` 等） | 请求头 `Authorization: Bearer`（`FsCorpApi._get_headers`） |
| `TOKEN_PLACEHOLDERS` | `SUITE_ACCESS_TOKEN`、`PROVIDER_ACCESS_TOKEN`、`ACCESS_TOKEN`、`WEBHOOK_KEY` | webhook 基类仅 `WEBHOOK_KEY`；`FsCorpApi` 为空 |
| `TOKEN_EXPIRED_CODES` | 40014, 42001, 42007, 42009 | `FsCorpApi`：99991661, 99991663；webhook 基类为空 |
| `_get_headers` | 默认空 | JSON `Content-Type`（`FsCorpApi` 再加 Bearer） |
| `_debug_url` | 追加 `debug=1`（`?`/`&` 分隔符自适应） | 默认无 |

三个值得注意的细节：

- **占位符顺序有意义**：`TOKEN_PLACEHOLDERS` 是有序元组，更长的占位符必须排在它包含的子串之前（`SUITE_ACCESS_TOKEN` 在 `ACCESS_TOKEN` 之前），`_append_token` / `_refresh_token` 取第一个命中项
- **飞书 token 不走 URL 占位符**：`FsCorpApi` 从 `auth/v3/tenant_access_token/internal` 取 token 后经请求头携带，因此它重写 `_get_headers`（对 token 端点本身跳过鉴权头，避免递归）、并重写 `_refresh_token` 为「直接刷新」（底座按 URL 占位符定位刷新方法的方式对它不适用）
- **端点字典按凭据分档**：`wwapi` 有四张字典对应四种凭据（webhook key / access_token / suite token / provider token），子类各自挑用；服务商子类（`ServiceCorpApi` / `ServiceProviderApi`）的 suite / corp / provider token 与自建应用一样走 Keys 双层缓存与 refresh_guard 并发守卫（键前缀 `ww_suite_` / `ww_suite_corp_` / `ww_provider_`，见第 6 节；corp token 刷新链路嵌套获取 suite token，锁方向恒为 corp→suite、不会死锁）

### 4.4 高层封装层

用户直接打交道的一层，每个类组合一个厂商 API 客户端，方法大多是「构建 `data` 字典 → `self.api.http_call(...)`」：

| 模块 | 类 | 职责要点 |
|---|---|---|
| `fs_messager.py` | `FsMsgSender` / `FsBotMsgSender` / `FsAppMsgSender` | webhook 文本/富文本/卡片/图片（滑动窗口限速每分钟 100 条且每秒 5 条——飞书官方配额，限速器按 webhook_key 挂在 `Keys` 上共享；机器人发图片须先以应用身份经 `im/v1/images` 上传取 image_key，需 `[fs]` app_id/app_secret，未配置抛 `ValidationError`）；自建应用支持文本/富文本/卡片/图片，按 `receive_id` + `receive_id_type`（open_id/user_id/union_id/email/chat_id）发 `im/v1/messages`，`content` 按 im API 序列化为 JSON；省略 `receive_id` 时回退 `[fs]` 配置的默认收件人；本地校验失败抛 `ValidationError`（不发请求，不再返回 `{"code": -1}` dict） |
| `fs_bitable.py` | `FsBitable` / `FsFieldType` | 多维表格应用/数据表/记录的增删改查、列出字段（`list_fields`）、按条件查询记录（`search_records`，`filter`/`sort` 等走请求体、`user_id_type` 与分页参数走 URL）；`list_tables` / `list_fields` / `search_records` 三个列表接口共享 `fs_api.fetch_all_pages` 翻页聚合（与 `fs_doc.list_blocks` 共用；默认 `fetch_all=True` 聚合并返回响应 dict——data.items 为全量、缺省 `page_size` 取端点上限，`fetch_all=False` 单页返回原始响应）；`FsFieldType` 是字段类型枚举（`IntEnum`，与裸数字等价）；路径占位符由 `sub_url` 替换；`validate_record_fields` 拉取（聚合版 `list_fields`）字段清单后本地预检未知字段、只读/系统字段及标量字段取值形状（数字/日期/复选框，日期须传毫秒时间戳而非字符串） |
| `fs_doc.py` | `FsDoc` | 飞书文档（docx）：创建/获取文档、纯文本内容（`get_raw_content`，段落以 `\n` 分隔）、全部块（`list_blocks`，共享 `fs_api.fetch_all_pages` 聚合，根 page 块的 children 即顶层块顺序）；`append_text` 把一段纯文本作为一个文本块插到文档顶层末尾（多行 `\n` 为软换行）；`append_markdown` 走 convert 全局端点转块 + 「创建嵌套块」对根块两步插入（剥离 Table 块只读字段 merge_info、超 1000 块按顶层子树分批——单棵子树自身超限、如超大表格时抛 `ValidationError`；图片块插入后自动回填素材——下载/读取 → drive `upload_all` 上传 → PATCH `replace_image`，单张失败仅告警），`append_markdown_from_file` 读文件后走同一流程；`delete_last_blocks(count=1)` 删除末尾 count 个顶层块（任意类型、连带子树，按 children 区间 `[len-count, len)` 左闭右开一次删除，走 `DELETE_BODY` 分发，不足 count 时全删），无顶层块时不发请求返回 None；`list_folder_files(folder_token=None)` 获取云空间文件夹的文件清单（仅当前层级、不递归；条目在 `data.files`、下一页标记 `next_page_token`，故 `fetch_all_pages` 的条目/标记键名可配；缺省 folder_token 为根目录，服务端不支持分页 → 不拼分页参数一次返回全部；`order_by`/`direction`/`user_id_type` 走查询串，`page_size` 上限 200）；`transfer_owner(token, member_id, …)` 转移云文档所有者（调用身份须为该云文档的所有者；`member_type` 缺省 openid，`doc_type` 缺省 docx、可覆盖 sheet/bitable/folder 等与 token 匹配的类型，`type` 与可选 `remove_old_owner`/`stay_put`/`old_owner_perm` 走查询串）。文档根块的 block_id 即 document_id，路径占位符 `DOCUMENT_ID`/`BLOCK_ID` 由 `sub_url` 替换 |
| `wwmessager.py` | `MsgSender` / `BotMsgSender` / `AppMsgSender` | 机器人 webhook 发送（滑动窗口限速每分钟 20 条，限速器按 webhook_key 挂在 `Keys` 上共享，放行时间戳记在请求实际发出时刻）；应用消息按有无 `chatid` 走 `appchat/send`（群）或 `message/send`（`touser`/`toparty`/`totag` 缺省 `@all`）；媒体上传经 `_get_media_id`；本地校验失败抛 `ValidationError`（不再返回自造 `errcode 404` dict） |
| `wwcontact.py` | `Contact` | 通讯录（用户/部门/标签），用 `[ww] contact_sync_secret` 而非 `app_secret` 建 `CorpApi` |
| `wwdoc.py` | `Doc` | 智能文档 / 表格 / 收集表端点 |

两类占位符的分工在这里体现得最清楚（以飞书为例）：**token 类**（`WEBHOOK_KEY`，以及 WW 的 `ACCESS_TOKEN` 等）由底座自动替换；**路径/参数类**（`MESSAGE_SEND` 的 `RECEIVE_ID_TYPE` 由 `_send` 替换、多维表格的 `APP_TOKEN`/`TABLE_ID`/`RECORD_ID` 与文档的 `DOCUMENT_ID`/`BLOCK_ID` 由 `sub_url` 替换）由高层调用方在 `http_call` 之前替换成实参。

### 4.5 独立模块

- `notice.py` —— 不碰厂商 API 的提醒助手：`Notice`（基类，`report_func` 缺省 `print`，把通知抽象成「条件满足则上报」）；`Birthday`（`lunardate` 农历 + 阳历生日，`apscheduler` 调度、跨年自动排下一轮、处理闰月）；`LLM`（OpenAI 兼容 chat 客户端，`[llm:<name>]` 节或 `[notice] llm_*` 取配置，显式参数最高）；`Deepseek`（DeepSeek 预设，已被 `LLM` 取代）；`Weather`（心知天气 API）
- `tools/` —— 工具子包，三个独立的工具：
  - `PypiStats` 查询 PyPI 包下载量（周 / 月 / 近 180 天，数据来自 pypistats.org，`__init__.py` re-export，`from pten.tools import PypiStats`）
  - `Jev` 调用 TypeSafe AI 的 jev 模型（System One API）：state + Choice/Score/Noul/Box 结构化问题 → 类型化答案（`from pten.tools.jev import Jev, Choice, Score, Noul, Box, Image`）。Box 用于在图片中框出目标（配合 `Image` 图片资源），答案是一个框住目标的矩形加置信度；这类图片请求 API 默认关闭，`ask` 检测到 Box 或图片时自动带 `TypeSafe-Danger-Zone-Images` 请求头放行。配置解析顺序：显式参数 > `[jev]` 段 > SDK 默认值（base_url/model 缺省走 `https://api.typesafe.ai` / `jev-latest`，api_key 另支持 `TYPESAFE_API_KEY` 环境变量）；代理解析顺序：显式参数 > `[jev] proxy` > 全局 `[proxies]` 段（优先 https 键，缺则 http 键），解析出代理时经 `httpx2.Client(proxy=...)` 注入给 SDK 的 `http_client`，未配置则不干预 SDK 默认客户端。
  - `ai_gateway/` 子包是轻量级 LLM 凭证网关，解决 agent 应用的 API key 分发与 model_name 过期问题——网关集中持有 LLM 凭证，agent 启动时现取 `api_key/url/model/expire_at` 后直连 LLM provider，网关只发证不代理流量，无需分布式 / 负载均衡。传输复用 `wwcrypt.WXBizMsgCrypt` 的 SHA1 签名 + AES-CBC 加解密：请求与响应都是 `EncryptMsg` 产出的整段 XML 信封（`Encrypt/MsgSignature/TimeStamp/Nonce`）作为 POST body 自包含传输，收方 `parse_envelope` 取四字段喂给 `DecryptMsg`。全网关共享一套 `token/aes_key/receive_id`（`receive_id` 作共享密钥完整性校验），per-agent 身份 = 加密体内的 `client_id`；`timestamp` 参与签名（篡改即破签名），但服务端不校验时间窗，避免两端系统时钟不一致导致无法取凭证。模块分工：`protocol.py`（信封解析 + `mask_api_key`，纯 stdlib 叶模块）；`issuer.py`（`CredentialIssuer.issue` 解密→查表→加密 + `load_config` 从 `ai_gateway_server.ini` 读 `[gateway]` 共享密钥与 `[client:<name>]` 凭证表，不 import fastapi）；`server.py`（FastAPI `create_app` 工厂，单端点 `POST /credentials`，`GatewayError(code,msg,status)` 映射 4xx/5xx，请求时按 ini mtime 懒重载（改 ini 即时生效、重载失败保留旧配置），依赖经 `pip install pten[ai_gateway]` 的 fastapi/uvicorn extras）；`client.py`（`AIGatewayClient` 取三元组，内存+磁盘缓存——键 `gw_<sha1(client_id)>` 写入 keys 文件同目录的 `ai_gateway_cache.json`，网关不可达降级到未过期缓存、4xx 不降级；`AIGatewayLLM` 是 OpenAI 兼容一行调用的薄便捷层，构造时自动取凭证建 `openai.OpenAI`）。`import pten.tools` 只加载客户端，不触发 server/fastapi。
- `wwcrypt.py` —— 回调消息加解密 `WXBizMsgCrypt`（`VerifyURL` / `DecryptMsg` / `EncryptMsg`），vendored 自 [weworkapi_python](https://github.com/sbzhu/weworkapi_python)，几乎零内部依赖
- `__init__.py` —— 包入口：`import pten` 即触发 `setup_logging()`，初始化全包共用的 `logger`（详见第 8 节）

## 5. 一次 HTTP 调用的生命周期

以 `FsAppMsgSender().send_text("hello")`（飞书自建应用发文本）为例：

```
send_text("hello")
  ├─ 构造 content = {"text": "hello"}
  └─ _send(msg_type:"text", content, receive_id, receive_id_type)
       ├─ content 按 im API 序列化为 JSON 字符串
       ├─ 替换参数占位符：MESSAGE_SEND 的 RECEIVE_ID_TYPE → 实际类型（open_id/chat_id…）
       │    （路径/参数类占位符由高层 sender 在进 http_call 前替换好）
       └─ http_call(["im/v1/messages?receive_id_type=open_id", "POST"], data)
            # CORP_API_TYPE["MESSAGE_SEND"]

            ─── 1–7 构成一次尝试，整体包在最多 3 轮的重试循环里 ───
            1. 分发：POST → _http_post（GET/DELETE 把参数经 requests params= 传递；
               POST_FILE 走 multipart；DELETE_BODY 带 JSON 请求体）
            2. _make_url：BASE_URL + shortUrl
            3. _prepare → _append_token：按 TOKEN_PLACEHOLDERS 找命中占位符，调 getter 替换进 URL
                 · 飞书 TOKEN_PLACEHOLDERS 为空 → 本步 no-op
                 · （企业微信在此步把 ACCESS_TOKEN 换进 URL）
            4. _get_headers：飞书注入 Authorization: Bearer <tenant_access_token>
                 · get_access_token() → Keys 缓存命中直接用；miss 则 refresh 发真请求换取
                 · （企业微信 token 已在 URL，本步返回空 dict）
            5. DEBUG_MODE：_prepare 内 logger.debug 打印替换前的模板 URL 与屏蔽后的请求体
               （token/secret/webhook key 呈 <masked>；实际请求 URL 才走 _debug_url 加 debug=1）
            6. requests.post(...)（proxies 支持 [proxies] 配置；timeout 取 REQUEST_TIMEOUT，
               POST_FILE 上传素材取放宽的 FILE_TIMEOUT）
               响应经 _parse_response 统一解析：JSON 优先解析、原样放行给 7.（飞书错误常随
               HTTP 400 + 结构化体），非 JSON 体或非 2xx 且体不含 code/msg 抛 ApiException(-1)
            7. 过期？code ∈ TOKEN_EXPIRED_CODES(99991661/99991663) → _refresh_token 后回到 1.
                 · 飞书重写 _refresh_token 为直接 refresh_access_token
                   （URL 里没有 token 占位符，底座按占位符定位的方式不适用）
            ─── 循环结束 ───
            8. _check_response：code == 0 → 返回整个响应 dict；否则抛 ApiException
```

图中 `·` 行是飞书相对底座通用做法的差异点。把飞书换成企业微信时：3. 把 `ACCESS_TOKEN` 替换进 URL、4. 返回空 dict、7. 走底座未重写的 `_refresh_token`（按占位符定位 `refresh_*`）；高层 sender 也不用预先替换 `RECEIVE_ID_TYPE` 这类占位符。两条路径共用 1./2./5./6./8. 全部底座步骤。

## 6. token 缓存机制

token（以及 jsapi ticket）的存取只发生在 `Keys` 里，API 子类通过 getter/refresh 三段式配合：

- **键**：`make_token_key(prefix, *credentials)` = 前缀 + `sha1(凭证依次拼接)`，前缀区分凭证类型：`ww_`（自建应用）、`ww_suite_` / `ww_suite_corp_`（第三方服务商 suite / corp token）、`ww_provider_`（服务商自身）、`fs_`（飞书）。企业微信凭证是 `corpid + corpsecret`，飞书是 `app_id + app_secret`——键稳定，且明文凭证不会出现在缓存文件里（服务商的 suite_ticket 由企微定期推送更新，不参与键，避免每次推送作废缓存）
- **双层缓存**：内存字典（同一个 `Keys` 实例生命周期内）+ `pten_token.json`（跨进程持久化）。两份都落在最终解析出的配置文件同目录，`~/.pten/pten_keys.ini` 的全局配置不会把 token 散落到各个运行目录
- **过期**：7200 秒（飞书用 token 响应里的 `expire` 字段，缺省同为 7200）；内存与文件缓存带时间戳，`get_access_token` 先验过期再返回
- **三段式**：`get_*`（查缓存）→ miss 时 `refresh_*`（真发请求）→ `Keys.save_*`（写回双层缓存）。底座的过期重试调的就是 `refresh_*`
- **类型化异常**：`get_access_token` / `get_*_jsapi_ticket` 在缓存缺失、条目损坏或过期时统一抛 `TokenError`（`keys.py` 定义）；wwapi / fs_api 的 `get_*` 只 `except TokenError` 触发 `refresh_*`，其余异常是真 bug、照常上抛，不被「该刷新了」吞掉
- **并发安全与自愈**：缓存文件读写在模块级锁（`_TOKEN_FILE_LOCK`）内进行，写入走「同目录临时文件 + `os.replace` 原子替换」（`_atomic_write_json`）——线程（主线程与 APScheduler job 线程）与进程（GUI 与脚本共享 `~/.pten`）并发时读不到半截文件；文件损坏或顶层非 JSON 对象时按空缓存处理（`_read_token_dict`），下一次写入整体重建，无需人工删文件
- jsapi ticket（`get_corp_jsapi_ticket` / `get_app_jsapi_ticket`）走同一套机制，仅在 WW `CorpApi` 上有

## 7. 如何新增一个 API 端点

以「飞书多维表格查询单条记录」为例，三步：

**第一步**：往 `fs_api.py` 的 `CORP_API_TYPE` 加一行（GET 端点，路径参数用占位符占位）：

```python
"BITABLE_RECORD_GET": [
    "bitable/v1/apps/APP_TOKEN/tables/TABLE_ID/records/RECORD_ID",
    "GET",
],
```

**第二步**：在 `fs_bitable.py` 加一个薄方法，替换路径占位符后走 `http_call`：

```python
def get_record(self, app_token, table_id, record_id, **kwargs):
    url = sub_url(
        CORP_API_TYPE["BITABLE_RECORD_GET"][0],
        APP_TOKEN=app_token, TABLE_ID=table_id, RECORD_ID=record_id,
    )
    return self.api.http_call([url, "GET"], kwargs)
```

**第三步**：加测试。mock `requests.get`，响应断言用 `assert_fs_response`（见第 8 节）。

企业微信侧完全同理，只是字典换成 `wwapi` 的四张之一、占位符换成 `ACCESS_TOKEN`（token 替换是自动的，薄方法里不用管）。新方法的注释风格请对齐邻方法：`:param` / `:return` 各一行，末尾附官方文档链接。

## 8. 测试与日志

### 测试

`tests/` 与源码模块一一对应，`conftest.py` 把 `src/` 加进 `sys.path`（不用装包就能跑），从仓库根目录 `pytest` 即可。两类测试：

- **mock 测试**（绝大多数）：`pytest-mock` 的 `mocker` 拦截 `requests.get` / `requests.post`，配置一律用 `pten_keys_example.ini` 的假凭证。响应断言有现成 helper——企业微信用 `assert_ww_response`（`errcode==0` 且 `errmsg=="ok"`），飞书用 `assert_fs_response`（`code==0` 且 `msg=="success"`）
- **真实 API 测试**：由 `tests/conftest.py` 里的两个开关控制，默认关闭——`use_real_keys` 打开 `test_real_keys.py` 的真实配置测试；`enable_long_time_tests` 打开生日调度器长跑测试（`BlockingScheduler`）

### 日志

`import pten` 即触发 `__init__.py` 的 `setup_logging()`：彩色控制台 handler + 30MB 滚动文件 handler（`pten.log`，相对 CWD，`delay=True` 到首次写入才建文件）。包内代码统一 `from . import logger` 后使用，不用 `print`。日志路径可通过 `setup_logging(log_path)` 更改，初始化失败时回退默认路径，保证 import 永不失败。

## 9. 与 CLAUDE.md 的关系

`CLAUDE.md` 的架构一节是本文的指令式摘要，供 Claude Code 使用；架构有变化时两边需要同步更新。
