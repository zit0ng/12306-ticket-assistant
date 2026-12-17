# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件 Windows 可执行程序（内置 Python 与 Playwright 驱动）。

用法：
    python -m PyInstaller --noconfirm --clean 12306.spec

- 默认 BUILD_ADMIN=1：生成要求管理员权限的 exe（启动时弹出 UAC 确认）。
- 可用环境变量 BUILD_NAME 修改输出文件名；BUILD_ADMIN=0 可生成不需要管理员权限的测试版。
- 浏览器使用目标电脑自带的 Chrome / Edge；无需在目标电脑安装 Python 或 Playwright。
"""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

BUILD_ADMIN = os.environ.get("BUILD_ADMIN", "1") != "0"
BUILD_NAME = os.environ.get("BUILD_NAME", "12306TicketAssistant")

playwright_datas, playwright_binaries, playwright_hiddenimports = collect_all("playwright")

datas = list(playwright_datas) + [("config.example.json", ".")]
station_cache = Path("cache/station_name.js")
cache = Path("cache")
if station_cache.exists():
    # 有本地缓存就一起打包，首次打开不用再下载车站列表；没有也能正常运行（首次启动会自动下载）
    datas.append((str(cache), "cache"))

a = Analysis(
    ["app_entry.py"],
    pathex=[],
    binaries=list(playwright_binaries),
    datas=datas,
    hiddenimports=list(playwright_hiddenimports) + ["ui_main", "grab_core"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=BUILD_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    hide_console="hide-early",
    uac_admin=BUILD_ADMIN,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
