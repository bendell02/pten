"""gui 打包与轻量导入测试。"""

import sys


def test_gui_import_without_nicegui():
    """import pten.gui 不得加载 nicegui（SDK 用户无 GUI 依赖）。"""
    import pten.gui  # noqa: F401

    assert "nicegui" not in sys.modules


def test_setup_declares_gui_extra():
    """setup.py 声明 gui extra（nicegui）与 pten-gui 命令行入口。"""
    from pathlib import Path

    setup_text = Path("setup.py").read_text(encoding="utf-8")
    assert "nicegui" in setup_text
    assert "pten-gui" in setup_text
