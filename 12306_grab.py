#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""命令行入口（兼容原有文件名）；核心实现位于 grab_core.py。"""

import sys

from grab_core import main

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。")
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"运行异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
