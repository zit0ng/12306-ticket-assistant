#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PyInstaller 打包入口。

- 不带参数启动图形界面；
- 带参数时按命令行模式运行（界面里的“测试查询 / 开始抢票”通过同一个 exe 启动后台任务）。
"""

import sys


def main() -> int:
    if len(sys.argv) > 1:
        # 后台任务由界面通过管道读取日志；打包后强制 UTF-8，避免 Windows 默认编码导致乱码
        for stream in (sys.stdout, sys.stderr):
            if stream is not None and hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass
        from grab_core import main as cli_main

        try:
            return int(cli_main())
        except KeyboardInterrupt:
            print("\n已中断。")
            return 130
        except SystemExit:
            raise
        except Exception as exc:
            print(f"运行异常：{type(exc).__name__}: {exc}", file=sys.stderr)
            return 1

    try:
        from ui_main import main as gui_main

        gui_main()
        return 0
    except Exception as exc:
        try:
            import traceback
            import tkinter.messagebox as messagebox

            messagebox.showerror(
                "12306 抢票助手",
                f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}",
            )
        except Exception:
            print(f"界面异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
