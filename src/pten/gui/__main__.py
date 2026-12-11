"""``python -m pten.gui`` 入口：启动 pten 控制台。

nicegui 缺失时给出可读提示并退出（SDK 用户未安装 ``pten[gui]`` extra）。
"""

from .. import logger


def main():
    try:
        from pten.gui.app import run_app
    except ImportError as exc:
        msg = f"缺少 GUI 依赖（{exc}），请先: pip install 'pten[gui]'"
        logger.error(msg)
        raise SystemExit(1) from None
    run_app()


if __name__ == "__main__":
    main()
