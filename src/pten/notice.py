"""
pten.notice
~~~~~~~~~~~~

This module implements the notice functions.

"""

import configparser
import datetime
import json

import requests
from apscheduler.schedulers.blocking import BaseScheduler
from lunardate import LunarDate
from openai import OpenAI

from . import logger
from .keys import Keys
from .utils import brief_text


class Notice:
    def __init__(self):
        self.report_func = print
        self.scheduler: BaseScheduler = None

    def set_report_func(self, func):
        self.report_func = func

    def set_scheduler(self, scheduler: BaseScheduler):
        self.scheduler = scheduler

    def report_text(self, text):
        self.report_func(text)


class Birthday(Notice):
    def __init__(self):
        super().__init__()

    @staticmethod
    def get_date_str_from_lunar_date(
        lunar_year, lunar_month, lunar_day, hour=8, minute=3, is_leap_month=False
    ):
        lunar_date = LunarDate(lunar_year, lunar_month, lunar_day, is_leap_month)
        solar_date = lunar_date.toSolarDate()
        return f"{solar_date} {hour:02d}:{minute:02d}:00"

    @staticmethod
    def is_leap_month(lunar_year, lunar_month):
        return lunar_month == LunarDate.leapMonthForYear(lunar_year)

    @staticmethod
    def get_now_lunar_date():
        now_solar_date = datetime.datetime.now()
        year = now_solar_date.year
        month = now_solar_date.month
        day = now_solar_date.day
        now_lunar_date = LunarDate.fromSolarDate(year, month, day)
        return now_lunar_date

    @staticmethod
    def generate_birthday_greeting(who, greeting_words=None):
        msg = f"今天是{who}的生日，让我们来祝福{who}吧"
        if greeting_words:
            msg = f"今天是{who}的生日，{greeting_words}"

        return msg

    def _add_lunar_schedule(
        self, msg, lunar_year, lunar_month, lunar_day, hour, minute
    ):
        run_date = self.get_date_str_from_lunar_date(
            lunar_year, lunar_month, lunar_day, hour, minute, False
        )
        args = [msg, lunar_month, lunar_day, hour, minute]
        func = self.report_lunar_birthday
        self.scheduler.add_job(func, "date", run_date=run_date, args=args)

        # solve leap month
        if not self.is_leap_month(lunar_year, lunar_month):
            return
        run_date = self.get_date_str_from_lunar_date(
            lunar_year, lunar_month, lunar_day, hour, minute, True
        )
        self.scheduler.add_job(func, "date", run_date=run_date, args=args)

    def _add_solar_schedule(self, msg, year, month, day, hour, minute):
        solar_date = datetime.date(year, month, day)
        run_date = f"{solar_date} {hour:02d}:{minute:02d}:00"
        args = [msg, month, day, hour, minute]
        func = self.report_solar_birthday
        self.scheduler.add_job(func, "date", run_date=run_date, args=args)

    def report_lunar_birthday(self, msg, lunar_month, lunar_day, hour=8, minute=3):
        self.report_func(msg)

        if self.scheduler is None:
            return

        # add next year's schedule job
        now_lunar_date = self.get_now_lunar_date()
        self._add_lunar_schedule(
            msg, now_lunar_date.year + 1, lunar_month, lunar_day, hour, minute
        )

    def report_solar_birthday(self, msg, month, day, hour=8, minute=3):
        self.report_func(msg)

        if self.scheduler is None:
            return

        # add next year's schedule job
        today = datetime.date.today()
        next_year = today.year + 1
        self._add_solar_schedule(msg, next_year, month, day, hour, minute)

    def add_lunar_schedule(
        self,
        lunar_month,
        lunar_day,
        hour=8,
        minute=3,
        who="someone",
        greeting_words=None,
    ):
        if self.scheduler is None:
            logger.error("Scheduler is not set. Please set_scheduler() first.")
            return

        msg = self.generate_birthday_greeting(who, greeting_words)

        now_lunar_date = self.get_now_lunar_date()
        lunar_date = LunarDate(now_lunar_date.year, lunar_month, lunar_day)
        if lunar_date < LunarDate.today():
            lunar_date = LunarDate(now_lunar_date.year + 1, lunar_month, lunar_day)

        self._add_lunar_schedule(
            msg, lunar_date.year, lunar_month, lunar_day, hour, minute
        )

    def add_solar_schedule(
        self, month, day, hour=8, minute=3, who="someone", greeting_words=None
    ):
        if self.scheduler is None:
            logger.error("Scheduler is not set. Please set_scheduler() first.")
            return

        msg = self.generate_birthday_greeting(who, greeting_words)

        now = datetime.datetime.now()
        solar_date = datetime.date(now.year, month, day)
        if solar_date < now.date():
            solar_date = solar_date.replace(year=now.year + 1)

        self._add_solar_schedule(msg, solar_date.year, month, day, hour, minute)


class LLM(Notice):
    """通用大模型对话类，适配任意 OpenAI 兼容接口

    支持两种配置方式，直接传入的参数始终优先于配置：

    1. 默认（不传 ``provider``）：从 ``[notice]`` 段读
       ``llm_base_url`` / ``llm_api_key`` / ``llm_model``。
    2. 命名 provider（传 ``provider="openai"``）：从 ``[llm:openai]`` 段读
       ``base_url`` / ``api_key`` / ``model``。

    :param provider: 命名 provider 名称，对应 ``[llm:<provider>]`` 段；为空则走 ``[notice]`` 默认配置
    :param base_url: OpenAI 兼容的服务地址，如 https://api.deepseek.com
    :param api_key: 服务对应的 api key
    :param model: 模型名称，如 deepseek-v4-flash、gpt-4o-mini
    :param system_prompt: 系统提示词，默认 "You are a helpful assistant"
    :param keys_filepath: 当参数未直接传入时，从此文件读取配置，缺省路径解析见 :class:`pten.keys.Keys`
    """

    # LLM 默认系统提示词
    DEFAULT_SYSTEM_PROMPT = "You are a helpful assistant"

    def __init__(
        self,
        provider=None,
        base_url=None,
        api_key=None,
        model=None,
        system_prompt=DEFAULT_SYSTEM_PROMPT,
        keys_filepath=None,
    ):
        super().__init__()
        self.keys = Keys(keys_filepath)

        # 直接传入的参数优先，未传入则按 provider 来源回退到配置
        if provider:
            # 命名 provider：从 [llm:<provider>] 段读
            section = Keys.LLM_SECTION_PREFIX + provider
            self.base_url = base_url or self._get_key(section, "base_url")
            self.api_key = api_key or self._get_key(section, "api_key")
            self.model = model or self._get_key(section, "model")
        else:
            # 默认：从 [notice] 段读 llm_base_url / llm_api_key / llm_model
            self.base_url = base_url or self._get_key("notice", "llm_base_url")
            self.api_key = api_key or self._get_key("notice", "llm_api_key")
            self.model = model or self._get_key("notice", "llm_model")

        # system_prompt 仅来自参数（默认 DEFAULT_SYSTEM_PROMPT）
        self.system_prompt = system_prompt

        if not self.base_url or not self.api_key or not self.model:
            raise ValueError(self._missing_config_error(provider))

        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)

    def _missing_config_error(self, provider):
        """配置不全时的报错信息：命名 provider 区分名字写错与段内缺键，并列出可用 provider。"""
        # 配置文件缺失时补充提示，避免用户误以为只是 provider 名写错
        file_hint = ""
        if not self.keys.keys_filepath.is_file():
            file_hint = f"（注意：配置文件 {self.keys.keys_filepath} 不存在）"
        if not provider:
            return (
                "base_url、api_key、model 不能为空。"
                "默认方式请配置 [notice] 段（llm_base_url/llm_api_key/llm_model），"
                "或直接传入对应参数。" + file_hint
            )
        available = self.keys.list_llm_providers()
        section = Keys.LLM_SECTION_PREFIX + provider
        if provider not in available:
            info = f"未找到 provider '{provider}' 对应的 [{section}] 段，可用 provider: {available}；或直接传入 base_url/api_key/model。"
            return info + file_hint
        info = f"[{section}] 段配置不全（缺 base_url/api_key/model 之一）；可用 provider: {available}；或直接传入对应参数。"
        return info

    def _get_key(self, section, option):
        try:
            return self.keys.get_key(section, option)
        except (configparser.Error, FileNotFoundError):
            logger.warning(f"Can not find {option} in [{section}]")
            return None

    def get_completion(self, prompt):
        logger.info(f"LLM prompt: {brief_text(prompt)}")
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": prompt},
            ],
            stream=False,
        )

        return response.choices[0].message.content


class Deepseek(LLM):
    """DeepSeek 专用便捷类，等价于指向 DeepSeek 的 LLM

    已由更通用的 LLM 类替代，保留以兼容旧代码；建议直接使用 LLM。
    """

    def __init__(self, keys_filepath=None, **kwargs):
        sk_api_key = Keys(keys_filepath).get_key("notice", "deepseek_api_key")
        super().__init__(
            base_url="https://api.deepseek.com",
            api_key=sk_api_key,
            model="deepseek-v4-flash",
            keys_filepath=keys_filepath,
            **kwargs,
        )


class Weather(Notice):
    # (连接超时, 读取超时) 秒，天气接口无响应时会把 APScheduler 的 job 线程挂死
    REQUEST_TIMEOUT = (15, 90)

    def __init__(self, keys_filepath=None, **kwargs):
        super().__init__()
        self.keys = Keys(keys_filepath)
        self.api_key = self.keys.get_key("notice", "seniverse_api_key")
        self.cities = {}

    def add_city(self, city_name, city_code):
        self.cities[city_name] = city_code

    def get_weather(self, city_code):
        url = f"https://api.seniverse.com/v3/weather/now.json?key={self.api_key}&location={city_code}&language=zh-Hans&unit=c"

        proxies = self.keys.get_proxies()
        response = requests.get(url, timeout=self.REQUEST_TIMEOUT, proxies=proxies)
        weather_json = json.loads(response.text)
        weather = weather_json["results"][0]["now"]

        return weather

    def get_city_weather(self, city_name, city_code):
        weather = self.get_weather(city_code)

        weather_text = weather.get("text")
        weather_temperature = weather.get("temperature")

        weather_str = f"{city_name}: {weather_text},\t 温度: {weather_temperature}度"

        return weather_str

    def report_weather(self):
        if not self.cities:
            logger.warning("No city added. Please add_city() first.")
            return
        weather_str = "今日天气："
        for city_name, city_code in self.cities.items():
            weather_str += "\n" + self.get_city_weather(city_name, city_code)

        self.report_func(weather_str)
