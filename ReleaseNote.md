# Release Notes
本文件记录 pten 各版本的变更情况。


## v0.5.4 - 20270101
1. feat: 发送图片支持直接使用内存图片数据

## v0.5.3 - 20261231
1. feat: 飞书增加富文本消息接口send_post()

## v0.5.2 - 20261230
1. fix: Python 最低版本回调至 3.10，3.10 上 pip 自动解析 typesafe-sdk 0.7.5 / httpx2 2.14.x（接口与新版一致）；3.11+ 取最新

## v0.5.1 - 20261225
1. feat: FsAppMsgSender和FsBotMsgSender实现send_image接口

## v0.5.0 - 20261224
1. fix: 统一 sender API 的错误语义。本地校验失败统一抛 `ValidationError`

## v0.4.30 - 20261223
1. fix: 给 token 刷新添加并发保护
2. fix(base_api): 修复http_call的错误编码和空文件隐患
3. fix: 增加机器人消息限速器，按实例隔离，使用各自的阈值

## v0.4.29 - 20261219
1. fix(keys): 修复单槽串扰的问题

## v0.4.28 - 20261218
1. feat(key): 按指纹(mtime,size)复用缓存，并对写文件添加并发安全机制

## v0.4.27 - 20261217
1. feat: 日志对密钥等敏感信息进行打码屏蔽

## v0.4.26 - 20261216
1. fix(base_api): ApiException 补全 str() 消息，通用捕获落日志不再是空串
2. feat(base_api): http访问设置超时参数
3. refactor: 简化打印语句

## v0.4.25 - 20261213
1. ci(github): 增加 GitHub Actions 自动化测试（Python 3.11~3.14 矩阵，失败时企业微信通知）
2. ci(gitee): 提炼run_tests.sh脚本，并增加错误通知
3. 注意：Python 最低版本由 3.10 提升至 3.11（typesafe-sdk>=0.7.5 要求）

## v0.4.24 - 20261211
1. feat(tools): jev 适配 Box 问题类型

## v0.4.23 - 20261109
1. feat(gui): 增加 NiceGUI 机器人消息发送控制台（`pip install pten[gui]`，`pten-gui` 启动）

## v0.4.22 - 20261020
1. feat(fs_doc): 增加转移云文档所有者的 transfer_owner 方法

## v0.4.21 - 20261019
1. feat(fs_doc): 增加获取文件夹中的文件清单功能

## v0.4.20 - 20261017
1. feat(fs_doc): 飞书文档(docx)封装——创建/获取文档、追加文本与markdown到末尾、获取纯文本与块列表、删除末尾块
2. feat(fs_doc): append_markdown_from_file 从 markdown 文件读取并追加到文档末尾
3. fix(fs_doc): markdown 中的图片自动上传并回填到图片块（此前插入的是空占位块；单张失败仅告警不中断）
4. feat(base_api): HTTP分发新增DELETE_BODY与PATCH（带JSON请求体的DELETE / 更新块）

## v0.4.19 - 20261012
1. feat(ai_gateway): agent的url、key和model_name的分发网关

## v0.4.18 - 20261010
1. feat(tools): 添加jev模型的工具适配
2. 注意：因新增依赖 typesafe-sdk，Python 最低版本由 3.8 提升至 3.10

## v0.4.17 - 20261006
1. refactor(fs_bitable): 分页聚合下沉为内部实现，统一和简化对外接口

## v0.4.16 - 20261005
1. feat(fs_bitable): 增加查询记录的 search_records 方法

## v0.4.15 - 20261003
1. feat: BotMsgSender和FsBotMsgSender支持直接传入webhook_key来使用

## v0.4.14 - 20261003
1. feat: 增加pten统计包下载量并写飞书多维表格的例子
2. feat: 在日志中记录发送消息的情况

## v0.4.13 - 20260914
1. feat: 飞书多维表格添加获取数据表字段和校验输入记录的接口
2. feat(fs_bitable): 增加值类型的校验
3. feat(tools): 增加pypi_stats统计包下载量的工具

## v0.4.12 - 20260913
1. feat: 增加examples目录，给出使用示例
2. docs: 添加 architecture.md 文档

## v0.4.11 - 20260909
1. feat: 配置文件缺省时按照环境变量、当前目录、用户主目录顺序查找

## v0.4.10 - 20260907
1. feat: 增加FsFieldType枚举以支持多维表格字段类型
2. docs: 新增docs教程文档

## v0.4.9 - 20260907
1. feat: 增加飞书多维表格的增删改查操作

## v0.4.8 - 20260906
1. refactor: 飞书的模块添加Fs前缀，避免与ww的重名

## v0.4.7 - 20260905
1. feat: 支持飞书应用以tenant身份发消息

## v0.4.6 - 20260813
1. feat: 一个配置文件里支持多套LLM provider

## 0.4.5 - 2026-08-11
- feat: Deepseek基于LLM类改写
- fix: 解决设置日志路径时的空pten.log问题

## 0.4.4 - 2026-08-02
- feat: `notice` 新增通用大模型对话类 `LLM`，传入 `base_url`/`api_key`/`model` 即可适配任意 OpenAI 兼容服务；`[notice]` 新增 `llm_base_url`/`llm_api_key`/`llm_model` 配置。建议以 `LLM` 替代 `Deepseek`。
- docs: README 与 CLAUDE.md 增加 `LLM` 类说明，标注 `Deepseek` 为已替代。

## 0.4.3 - 2026-07-27
- feat: README增加飞书机器人的样例

## 0.4.2 - 2026-07-27
- feat: 增加能设置日志路径的功能
- refactor: 重构fs_api.py和wwapi.py的重复代码

## 0.4.1 - 2026-07-12
- 修改包的description

## 0.4.0 - 2026-07-12
- 飞书(Feishu)自定义机器人支持：新增 `fs_api`、`fs_messager` 模块，结构与 `wwapi`/`wwmessager` 平行，目前支持通过 webhook 发送文本消息(`send_text`)和卡片消息(`send_card`)。
- 配置文件新增 `[fs]` section，用于配置飞书机器人 `webhook_key`。

## 0.3.0 - 2025-03-13
- 完善 README 内容。

## 0.2.0 - 2025-03-13
- 调整配置文件字段的 section 和名称。

## 0.1.0 - 2025-03-12
- pten 初始版本，封装企业微信(WeChat Work) API，包含以下模块：
  - `keys`：配置文件读取与 access_token/jsapi_ticket 缓存。
  - `wwapi`：通用 API 封装（`BotApi`/`CorpApi`/`ServiceCorpApi`/`ServiceProviderApi`）。
  - `wwmessager`：机器人和应用消息发送（文本、markdown、图片、语音、图文、文件、卡片等）。
  - `wwcontact`：通讯录相关 API。
  - `wwdoc`：企业微信文档/智能表格/表单相关 API。
  - `wwcrypt`：应用收发消息加解密。
  - `notice`：通知功能（天气、生日提醒、DeepSeek）。
- 添加 MIT License。
