
# pten

**pten** is a Python library designed for convenient and quick use of the Feishu and WeChat Work APIs.

github: [https://github.com/bendell02/pten](https://github.com/bendell02/pten)  
gitee: [https://gitee.com/bendell02/pten](https://gitee.com/bendell02/pten)

## 1. Installation

```bash
pip install pten
```

Or install from source.

### GUI Console (optional)

Send bot messages without writing code: install the GUI console and click through it in your browser.

```bash
pip install 'pten[gui]'   # installs pten plus the nicegui dependency
pten-gui                  # start the console (equivalent: python -m pten.gui)
```

The browser opens `http://127.0.0.1:7836` automatically (an uncommon port to avoid conflicts with other local services; override it via the `PTEN_GUI_PORT` environment variable) with two pages:

- **WeChat Work bot**: fill in the webhook key and message content, then send a bot text message
- **Feishu bot**: same, sending a Feishu bot text message

The webhook key input is masked like a password and pre-filled with the bot key from `pten_keys.ini` (editable).

## 2. Basic Usage -- Example of Sending Messages via Bot

### 2.1 Configuring the Configuration File
The configuration file is resolved by priority: an explicit `keys_filepath` argument → the `PTEN_KEYS_FILE` environment variable → `pten_keys.ini` in the current directory → `~/.pten/pten_keys.ini` in the user home directory (a missing explicit path or env-var path is an error, with no fallback). The token cache (`pten_token.json`) is stored next to the resolved configuration file.
For the complete content of the configuration file, refer to [Configuration File](#configuration-file). Not all fields need to be set; configure them as needed.  
A WeChat Work bot only needs `webhook_key` under `[ww]`. A Feishu bot only needs `webhook_key` under `[fs]` for text. Uploading images to Feishu also requires `app_id` and `app_secret`.
```ini
[ww]
webhook_key=7ande764-52a4-43d7-a252-05e8abcdb863

[fs]
webhook_key=cb46342e-4ecb-436c-b91d-6abcabc8c033e
```

### 2.2 WeChat Work Bot

For both WeChat Work bots and apps, `send_image()` accepts a file path or encoded JPEG/PNG data (`bytes`) in `image_path`. The image size limit is 2 MB. For byte input, pten checks only the file signature and size. It does not verify that the image can be fully decoded.

```python
from pathlib import Path

from pten.wwmessager import BotMsgSender

bot = BotMsgSender() # Defaults to using the pten_keys.ini configuration file
# bot = BotMsgSender("another_pten_keys.ini") 

# Sending a text message
response = bot.send_text("hello world") 

# Sending a markdown message
markdown_content = '<font color="info">Hello world</font>'
response = bot.send_markdown(markdown_content)

# Choose either a path or encoded image bytes
image_path = Path("sample_image.png")
response = bot.send_image(image_path=image_path)
# response = bot.send_image(image_path=image_path.read_bytes())

# You can also send voice messages, news messages, file messages, etc.
```

### 2.3 Feishu Bot
```python
from pten.fs_messager import FsBotMsgSender

bot = FsBotMsgSender()  # Defaults to pten_keys.ini, reads the [fs] webhook_key
# bot = FsBotMsgSender("another_pten_keys.ini")

# Send a text message
response = bot.send_text("hello world")

# Send a card message (interactive); template is the header color theme, default blue, options: red/orange/yellow/green/indigo/grey
response = bot.send_card(title="Build Notice", content="**build #123** succeeded", template="green")
```

Feishu bots and apps support text, rich text, cards and images. See section 4.7 for details.

## 3. Configuration File

Not all fields need to be set; configure them as needed.

### 3.1 Complete Configuration File Example
```ini
[ww]
app_aes_key=9z1Cj9cSd7WtEV3hOWo5iMQlFkSP9Td1ejzsV9WhCmO
app_agentid=1000005
app_secret=jVJF_EBWCVA_KVi_89YnY1T1bPD8-0PdqQ2rXc_Pgmj5
app_token=zJdPmXg8E4J1mMdnzP8d
contact_sync_secret=G4PC19fIwfsykabdv_drNVlOIe_crBvay3sUX8DhGss
corpid=wwdb63ff5ae01cd4b4
webhook_key=7ande764-52a4-43d7-a252-05e8abcdb863

[fs]
webhook_key=cb46342e-4ecb-436c-b91d-6abcabc8c033e

[globals]
debug_mode=False
;log_path=pten.log  ; optional, log file path, default pten.log relative to CWD

[proxies]
http=http://xxx:xxx@xxx.xxx.xxx.xxx:8888
https=http://xxx:xxx@xxx.xxx.xxx.xxx:8888

[notice]
;ai - general LLM (OpenAI compatible), read by LLM when params not passed directly
;llm_base_url=https://api.deepseek.com
;llm_api_key=sk-xxxxxxxx
;llm_model=deepseek-v4-flash
;deepseek_api_key is for the Deepseek class only; prefer the LLM class
deepseek_api_key=sk-0a6e5b4e8b4c0e1a5b6b8e0e4d5aefb
;weather
seniverse_api_key=v5bFw3o1pSmbGvuEN

;named LLM providers (OpenAI compatible), one [llm:<name>] section per provider
;select with LLM(provider="<name>"); enumerate via Keys.list_llm_providers()
;[llm:deepseek]
;base_url=https://api.deepseek.com
;api_key=sk-xxxxxxxx
;model=deepseek-v4-flash
;
;[llm:openai]
;base_url=https://api.openai.com/v1
;api_key=sk-xxxxxxxx
;model=gpt-4o-mini
```
### 3.2 Configuration File Field Descriptions
| section  | Field Name  | Field Description |
| -------- | -------- | -------- |
| ww   | app_aes_key   | The AES key for the app. Used for encrypting and decrypting messages sent and received by the app.|
|      | app_agentid   | The agent ID of the app. Used when the app sends messages.   |
|      | app_secret    | The secret of the app. Required for the server API to obtain the access_token.   |
|      | app_token     | The token of the app. Used for encrypting and decrypting messages sent and received by the app.  |
|      | contact_sync_secret     | The secret for the contact list. Required for some APIs in the contact module. Passed via the `contact_sync_secret` parameter in the Contact class.  |
|      | corpid        | The corp ID. Required for the server API to obtain the access_token.  |
|      | webhook_key   | The webhook key for the WeChat Work bot. Required when sending messages via the bot.  |
| fs   | webhook_key   | The webhook key for the Feishu bot. Required when sending messages via the Feishu bot.  |
| globals | debug_mode   | Set to True to enable debug mode, which provides more debugging information.  |
|         | log_path     | Log file path, default pten.log (relative to CWD). Read from the config file used when a Keys instance is created; or configure explicitly via ``pten.setup_logging()``  |
| proxies | http   | Set the HTTP proxy. Configure when a proxy is needed.  |
|         | https   | Set the HTTPS proxy. Configure when a proxy is needed.  |
| notice  | llm_base_url | General LLM (OpenAI-compatible) service base URL. Read by the LLM class when base_url is not passed directly. |
|         | llm_api_key | General LLM (OpenAI-compatible) API key. Read by the LLM class when api_key is not passed directly. |
|         | llm_model | General LLM (OpenAI-compatible) model name. Read by the LLM class when model is not passed directly. |
|         | deepseek_api_key | Deepseek API key, used by the Deepseek class only. Prefer the LLM class with the llm_* fields. |
|         | seniverse_api_key | The API key for Seniverse Weather. Can be passed when using the Weather class to fetch weather information. |
| llm:<name> | base_url | The OpenAI-compatible service base URL for a named provider. Read from this section by `LLM(provider="<name>")`. |
|         | api_key | The API key for a named provider. Read from this section by `LLM(provider="<name>")`. |
|         | model | The model name for a named provider. Read from this section by `LLM(provider="<name>")`. |

• Why are proxies needed? When are they used?  
> Because the WeChat Work API requires configuring trusted IPs, and only trusted IPs can call the API. If the local network's IP changes frequently, you would need to reconfigure the trusted IP each time you call the API, which is cumbersome. By configuring a proxy, you can route the WeChat Work API calls through the proxy and configure the proxy's IP as a trusted IP, thus avoiding this issue.

## 4. Module Usage Instructions

### 4.1 wwmessage Module : Sending Bot and App Messages
#### 4.1.1 Sending Bot Messages
```python
from pten.wwmessager import BotMsgSender

bot = BotMsgSender() # Defaults to using the pten_keys.ini configuration file

# Sending a text message
response = bot.send_text("hello world") 

# You can also send markdown messages, image messages, voice messages, news messages, file messages, etc.
```

#### 4.1.2 Sending App Messages
```python
from pten.wwmessager import AppMsgSender

app = AppMsgSender()

# Sending a text message
response = app.send_text("hello world from app")

# You can also send markdown messages, image messages, voice messages, news messages, file messages, template card messages, etc.
```

### 4.2 notice Module : Notification Features

#### 4.2.1 Fetching Weather and Notifying

You can configure notifications to be sent via the bot or app, with the default being printed to the console.

```python
from pten.notice import Weather
from pten.wwmessager import BotMsgSender

weather = Weather()
bot = BotMsgSender()

# Configuring the bot to send notifications
weather.set_report_func(bot.send_text)

# Adding cities to fetch weather for, multiple cities can be added
weather.add_city("Shenzhen", "Shenzhen")

# Sending weather notifications, can be scheduled via apscheduler to notify every morning
weather.report_weather()
```

#### 4.2.2 Birthday Reminders

• Supports both lunar and solar birthdays  
• Can configure notifications to be sent via the bot or app, with the default being printed to the console
• After a reminder, the schedule for the next day is automatically added
• Lunar birthdays automatically handle leap months

```python
from pten.notice import Birthday
from pten.wwmessager import BotMsgSender

from apscheduler.schedulers.blocking import BlockingScheduler

scheduler = BlockingScheduler()
birthday = Birthday()

# Setting the scheduler
birthday.set_scheduler(scheduler)

# Configuring the bot to send notifications
bot = BotMsgSender()
birthday.set_report_func(bot.send_text)

# Adding a lunar birthday reminder
birthday.add_lunar_schedule(3, 15, who="Mary")
# Custom reminder content can be set via the greeting_words parameter
birthday.add_lunar_schedule(3, 15, who="Mary", greeting_words="Happy anniversary of Mary's arrival on Earth!")

# Adding a solar birthday reminder
birthday.add_solar_schedule(1, 12, who="Maria")

scheduler.start()
```

#### 4.2.3 Getting AI Responses

`LLM` is a general OpenAI-compatible chat client: pass `base_url`, `api_key`, and `model` to chat with any provider (DeepSeek, OpenAI, etc.):

```python
from pten.notice import LLM

# Pass params directly to chat with any OpenAI-compatible service
llm = LLM(base_url="https://api.deepseek.com", api_key="sk-xxx", model="deepseek-v4-flash")
content = llm.get_completion("Briefly introduce Newton")

# Switching models is just a parameter change
# gpt = LLM(base_url="https://api.openai.com/v1", api_key="sk-xxx", model="gpt-4o-mini")
```

You can also set `llm_base_url`, `llm_api_key`, and `llm_model` under `[notice]` and call `LLM()` with no arguments.

#### 4.2.4 Configuring Multiple LLM Providers

When you need to use several models at once (e.g. one each for DeepSeek, OpenAI, and a local model), configure a `[llm:<name>]` section per provider and switch by name with `LLM(provider="<name>")`, without hardcoding URLs and keys in code:

```ini
[llm:deepseek]
base_url=https://api.deepseek.com
api_key=sk-deepseek-xxxxxxxx
model=deepseek-v4-flash

[llm:openai]
base_url=https://api.openai.com/v1
api_key=sk-openai-xxxxxxxx
model=gpt-4o-mini
```

```python
from pten.notice import LLM

# Pick a provider by name; all params are read from its [llm:<name>] section
deepseek = LLM(provider="deepseek")
print(deepseek.get_completion("Introduce black holes in one sentence"))

openai = LLM(provider="openai")
print(openai.get_completion("Translate 'hello' to French"))

# Explicit params always take precedence over config, handy for overriding a single field
gpt4 = LLM(provider="openai", model="gpt-4o")
```

- Each `[llm:<name>]` section requires `base_url`, `api_key`, and `model`; missing any one raises `ValueError`. `system_prompt` is passed as a constructor argument, defaulting to `"You are a helpful assistant"` when not provided.
- If the `provider` name is unknown or a required key is missing, the error lists the available providers for easy debugging.
- Use `Keys.list_llm_providers()` to enumerate all `[llm:<name>]` sections in the config file.
- Without `provider`, the `[notice]` `llm_*` defaults are used, keeping backward compatibility.

```python
from pten.keys import Keys

keys = Keys()
print(keys.list_llm_providers())  # e.g. ['deepseek', 'openai']
```

> The `Deepseek` class has been superseded by the more general `LLM` class; prefer `LLM`. `Deepseek` is kept for backward compatibility.

### 4.3 wwcrypt Module : Encrypting and Decrypting Messages
Module for encrypting and decrypting messages sent and received by the app.
```python
from pten.keys import Keys
from pten.wwcrypt import WXBizMsgCrypt

keys = Keys()
CORP_ID = keys.get_key("ww", "corpid")
API_TOKEN = keys.get_key("ww", "app_token")
API_AES_KEY = keys.get_key("ww", "app_aes_key")
wxcpt = WXBizMsgCrypt(API_TOKEN, API_AES_KEY, CORP_ID)

# VerifyURL
# ...
ret, sEchoStr = wxcpt.VerifyURL(msg_signature, timestamp, nonce, echostr)

# DecryptMsg
# ...
body = await request.body()
ret, sMsg = wxcpt.DecryptMsg(body.decode("utf-8"), msg_signature, timestamp, nonce)

# EncryptMsg
# ...
ret, send_msg = wxcpt.EncryptMsg(sReplyMsg=sRespData, sNonce=nonce)

```

### 4.4 wwcontact Module : Contact List Related APIs
```python
from pten.wwcontact import Contact

contact = Contact("pten_keys.ini")

userid = "userid"
response = contact.get_user(userid)

department_id = "2"
response = contact.get_user_simple_list(department_id)

department_id = "2"
response = contact.get_user_list(department_id)

## More contact list APIs can be found in the source code 
```

### 4.5 wwdoc Module : WeChat Work Document Related APIs

```python
from pten.wwdoc import Doc

wwdoc = Doc("pten_keys.ini")

# Creating a document
doc_type = 10
doc_name = "test_smart_table2"
admin_users = ["user_a", "user_b"]
response = wwdoc.create_doc(doc_type, doc_name, admin_users=admin_users)

# Adding a view to a smart sheet
docid = "your_docid"
sheet_id = "your_sheetid"
view_title = "view_title"
view_type = "VIEW_TYPE_GRID"
response = wwdoc.smartsheet_add_view(docid, sheet_id, view_title, view_type)

# Adding fields to a smart sheet
fields = [{"field_title": "TITLE", "field_type": "FIELD_TYPE_TEXT"}]
response = wwdoc.smartsheet_add_fields(docid, sheet_id, fields)
assert_response(response)
fields = [
    {
        "field_title": "number",
        "field_type": "FIELD_TYPE_NUMBER",
        "property_number": {"decimal_places": 2, "use_separate": False},
    }
]
response = wwdoc.smartsheet_add_fields(docid, sheet_id, fields)

## More WeChat Work document APIs can be found in the source code 
```

### 4.6 wwapi Module : General APIs

If you can't find the API you want to call in other modules, you can use this module to call it.

#### 4.6.1 BotApi  BOT_API_TYPE
```python
from pten.wwapi import BotApi, BOT_API_TYPE

api = BotApi("pten_keys.ini")
response = api.http_call(
    BOT_API_TYPE["WEBHOOK_SEND"],
    {"msgtype": "text", "text": {"content": "hello from bot"}},
)
```


#### 4.6.2 CorpApi  CORP_API_TYPE
```python
from pten.wwapi import CorpApi, CORP_API_TYPE

api = CorpApi("pten_keys.ini")
response = api.http_call(CORP_API_TYPE["DEPARTMENT_LIST"])

corp_jsapi_ticket = api.get_corp_jsapi_ticket()
app_jsapi_ticket = api.get_app_jsapi_ticket()
```

### 4.7 fs_messager Module : Sending Feishu Messages

`FsBotMsgSender` posts to a group via webhook. `FsAppMsgSender` sends to a user or group as an app. Both support `send_post(title="", content="", image_path=None)`. The app also accepts `receive_id` and `receive_id_type`, which default to the recipient configured under `[fs]`.

Pass plain text or a list of Feishu paragraphs such as `[[{"tag": "text", "text": "Hello"}]]` as `content`. If you supply an image, `send_post()` appends it as the last paragraph and sends a single message.

For both Feishu bots and apps, `send_image()` and `send_post()` accept a file path or encoded JPEG/PNG data (`bytes`) in `image_path`. The image size limit is 10 MB. Both input types require `app_id` and `app_secret` under `[fs]` for the upload. For byte input, pten checks only the file signature and size. It does not verify that the image can be fully decoded.

```python
from pathlib import Path

from pten.fs_messager import FsAppMsgSender, FsBotMsgSender

bot = FsBotMsgSender()  # Defaults to pten_keys.ini, reads the webhook_key under [fs]

# Send a text message
response = bot.send_text("hello world")

# Send a card message (interactive). template is the header color theme, default blue; options include red/orange/yellow/green/indigo/grey
response = bot.send_card(title="Build Notice", content="**build #123** passed", template="green")

# Choose either the bot or the app
image_bytes = Path("snapshot.png").read_bytes()
response = bot.send_post(title="Snapshot", content="Camera 0", image_path=image_bytes)
# response = FsAppMsgSender().send_post(content="Camera 0", image_path="snapshot.png", receive_id="ou_xxx")
```

To call the low-level Feishu endpoints directly, use the `fs_api` module, the same way as `wwapi`:

```python
from pten.fs_api import FsBotApi, BOT_API_TYPE

api = FsBotApi("pten_keys.ini")
response = api.http_call(
    BOT_API_TYPE["WEBHOOK_SEND"],
    {"msg_type": "text", "content": {"text": "hello from feishu bot"}},
)
```