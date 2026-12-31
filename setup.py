# -*- coding: utf-8 -*-

from codecs import open
from setuptools import setup, find_packages

requires = [
    "apscheduler",
    "httpx2",
    "lunardate",
    "openai",
    "pycryptodome",
    "requests",
    # jev 的 Box 问题类型 / Image 图片资源自 typesafe-sdk 0.7.5 起提供
    "typesafe-sdk>=0.7.5",
]
test_requirements = [
    "pytest>=3",
    "pytest-mock>=3",
    "httpx",
]

with open("README.md", "r", "utf-8") as f:
    readme = f.read()

setup(
    name="pten",
    version="0.5.3",
    description="A tool to use WeWork(企业微信) and feishu(飞书) API quickly and easily",
    long_description=readme,
    long_description_content_type="text/markdown",
    author="PENGyong",
    author_email="1203029076@qq.com",
    url="https://github.com/bendell02/pten",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    # 3.10 上 pip 按依赖的 requires-python 自动解析到 typesafe-sdk 0.7.5 / httpx2 2.14.x，3.11+ 取最新，接口一致
    python_requires=">=3.10",
    install_requires=requires,
    extras_require={
        # ai_gateway 服务端依赖；客户端只需 requests + wwcrypt（已在 install_requires）
        "ai_gateway": ["fastapi", "uvicorn"],
        # GUI 控制台依赖；SDK 本体不依赖 nicegui（import pten.gui 不触发其加载）
        "gui": ["nicegui>=2.3"],
    },
    entry_points={
        "console_scripts": [
            "pten-gui = pten.gui.__main__:main",
        ],
    },
    tests_require=test_requirements,
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    keywords="feishu wework qywx wechat weixin robot app",
)
