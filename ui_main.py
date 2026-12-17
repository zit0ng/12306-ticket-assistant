#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""12306 抢票助手 - Tkinter 图形界面。

用法：
    python 12306_ui.py
或双击 12306_ui.bat

界面负责编辑 config.json、启动/停止 12306_grab.py（子进程）、实时显示日志。
"""

from __future__ import annotations

import calendar
import copy
import json
import os
import queue
import re
import subprocess
import sys
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

if getattr(sys, "frozen", False):
    # 打包后的 exe：配置、登录态、缓存保存在 exe 旁边；内置资源在临时解包目录
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR

CONFIG_PATH = APP_DIR / "config.json"
EXAMPLE_PATH = RESOURCE_DIR / "config.example.json"
BUNDLED_STATION_PATH = RESOURCE_DIR / "cache" / "station_name.js"
SCRIPT_PATH = APP_DIR / "12306_grab.py"
TMP_TEST_CONFIG = APP_DIR / "config._ui_once.json"
STATION_JS_URL = "https://kyfw.12306.cn/otn/resources/js/framework/station_name.js"
POPULAR_CITIES = [
    "北京", "上海", "广州", "深圳", "成都", "杭州", "南京", "武汉",
    "西安", "重庆", "天津", "苏州", "厦门", "郑州", "长沙", "沈阳",
]
POPULAR_STATIONS = [
    "北京南", "北京西", "上海虹桥", "上海", "广州南", "深圳北", "成都东", "杭州东",
    "南京南", "武汉", "西安北", "重庆北", "天津", "苏州", "厦门北", "郑州东",
    "长沙南", "沈阳北",
]
SEAT_TYPES = [
    "商务座", "特等座", "优选一等座", "一等座", "二等座",
    "高级软卧", "软卧", "一等卧", "动卧", "硬卧", "二等卧",
    "软座", "硬座", "无座", "其他",
]
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "TkDefaultFont"


def split_list(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,，;；\s]+", text or "") if part.strip()]


class GrabApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.proc = None
        self.msg_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._tmp_test: Path | None = None
        self._stop_requested = False
        self._base_cfg: dict = {}
        self._awaiting_pay = False
        self._popup = None
        self._popup_owner = None
        self._popup_list = None
        self._popup_search = None
        self._station_names: list[str] = []
        self._station_set: set[str] = set()
        self._station_pinyin: dict[str, str] = {}
        self._station_initials: dict[str, str] = {}
        self._city_names: list[str] = []
        self._city_set: set[str] = set()
        self._city_station_map: dict[str, list[str]] = {}

        self._load_station_data()
        self._setup_style()
        self._build_ui()
        self._load_config()
        self._append_log("就绪：左侧修改配置后点“开始抢票”；“测试查询”只查票，不登录、不下单。")
        self.root.bind("<Button-1>", self._on_root_click, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(120, self._poll_queue)
        self._center_window()

    # ------------------------------------------------------------------ 样式与布局

    def _setup_style(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.style = style
        self.BG = "#EEF2F8"
        self.CARD = "#FFFFFF"
        self.TEXT = "#1F2937"
        self.MUTED = "#6B7280"
        self.ACCENT = "#2563EB"
        self.root.configure(bg=self.BG)
        style.configure(".", background=self.BG, foreground=self.TEXT, font=(FONT, 10))
        style.configure("TFrame", background=self.BG)
        style.configure("Card.TFrame", background=self.CARD)
        style.configure(
            "Card.TLabelframe",
            background=self.CARD,
            bordercolor="#DCE5F2",
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "Card.TLabelframe.Label",
            background=self.CARD,
            foreground=self.ACCENT,
            font=(FONT, 10, "bold"),
        )
        style.configure("Card.TLabel", background=self.CARD, foreground=self.TEXT)
        style.configure("Hint.TLabel", background=self.CARD, foreground=self.MUTED, font=(FONT, 9))
        style.configure("Title.TLabel", background=self.BG, foreground="#0F172A", font=(FONT, 18, "bold"))
        style.configure("Sub.TLabel", background=self.BG, foreground=self.MUTED, font=(FONT, 9))
        style.configure("Status.TLabel", background=self.BG, foreground=self.MUTED, font=(FONT, 9))
        style.configure("TCheckbutton", background=self.CARD, foreground=self.TEXT)
        style.map("TCheckbutton", background=[("active", self.CARD)])
        style.configure("TEntry", fieldbackground=self.CARD, padding=5)
        style.configure("TCombobox", padding=4)
        style.configure("TButton", padding=(12, 7))
        style.configure(
            "Accent.TButton",
            background=self.ACCENT,
            foreground="#FFFFFF",
            borderwidth=0,
            padding=(18, 8),
            font=(FONT, 10, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#1D4ED8"), ("disabled", "#A5B4FC")],
            foreground=[("disabled", "#FFFFFF")],
        )
        style.configure(
            "Danger.TButton",
            background="#DC2626",
            foreground="#FFFFFF",
            borderwidth=0,
            padding=(18, 8),
            font=(FONT, 10, "bold"),
        )
        style.map(
            "Danger.TButton",
            background=[("active", "#B91C1C"), ("disabled", "#FCA5A5")],
            foreground=[("disabled", "#FFFFFF")],
        )

    def _card(self, title: str) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(self.inner, text=title, style="Card.TLabelframe", padding=(14, 8))
        frame.pack(fill="x", pady=(0, 12))
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(3, weight=1)
        return frame

    def _label_widget(self, parent, text: str, tip: str | None = None):
        if not tip:
            return ttk.Label(parent, text=text, style="Card.TLabel")
        holder = ttk.Frame(parent, style="Card.TFrame")
        ttk.Label(holder, text=text, style="Card.TLabel").pack(side="left")
        self._make_help_icon(holder, tip).pack(side="left", padx=(4, 0))
        return holder

    def _put(self, frame, row: int, col: int, text: str, widget, tip: str | None = None) -> None:
        self._label_widget(frame, text, tip).grid(
            row=row, column=col, sticky="w", padx=(0, 6), pady=5
        )
        widget.grid(row=row, column=col + 1, sticky="ew", padx=(0, 16), pady=5)

    def _put_wide(self, frame, row: int, text: str, widget, tip: str | None = None) -> None:
        self._label_widget(frame, text, tip).grid(
            row=row, column=0, sticky="w", padx=(0, 6), pady=5
        )
        widget.grid(row=row, column=1, columnspan=3, sticky="ew", padx=(0, 2), pady=5)

    @staticmethod
    def _hint(frame, row: int, text: str) -> None:
        ttk.Label(
            frame, text=text, style="Hint.TLabel", wraplength=620, justify="left"
        ).grid(row=row, column=0, columnspan=4, sticky="w", pady=(2, 2))

    def _build_ui(self) -> None:
        self.root.title("12306 抢票助手")
        self.root.geometry("1240x820")
        self.root.minsize(960, 640)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # 顶栏
        header = ttk.Frame(self.root)
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 2))
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="12306 抢票助手", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            header, text="查票 · 登录 · 下单 · 支付页停留", style="Sub.TLabel"
        ).grid(row=0, column=1, sticky="w", padx=(12, 0), pady=(8, 0))
        ttk.Label(header, text=f"配置文件：{CONFIG_PATH.name}", style="Sub.TLabel").grid(
            row=0, column=2, sticky="e", pady=(8, 0)
        )

        body = ttk.Frame(self.root)
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(8, 0))
        body.columnconfigure(0, weight=3, minsize=560)
        body.columnconfigure(1, weight=2, minsize=340)
        body.rowconfigure(0, weight=1)

        # 左侧滚动设置区
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(left, bg=self.BG, highlightthickness=0, bd=0, width=1, height=1)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.inner = ttk.Frame(self.canvas)
        self.inner.columnconfigure(0, weight=1)
        self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win_id, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # 行程
        card = self._card("行程")
        self.v_date = tk.StringVar()
        self.v_from = tk.StringVar()
        self.v_to = tk.StringVar()
        self.v_dep = tk.StringVar()
        self.v_arr = tk.StringVar()
        date_wrap, self.e_date = self._picker(
            card, self.v_date, lambda anchor: self._open_date_popup(anchor), width=18
        )
        self._put(card, 0, 0, "乘车日期", date_wrap)
        from_wrap, self.e_from = self._picker(
            card, self.v_from,
            lambda anchor: self._open_station_popup(anchor, self.v_from, multi=False, city_only=True),
            width=16,
        )
        self._put(
            card, 0, 2, "出发城市", from_wrap,
            tip="出发城市：只选择城市；12306 查询会按同城展开（如 北京 会包含北京南、北京西等）。"
                "想只接受某个/某些具体站，用“出发站筛选”。",
        )
        to_wrap, self.e_to = self._picker(
            card, self.v_to,
            lambda anchor: self._open_station_popup(anchor, self.v_to, multi=False, city_only=True),
            width=18,
        )
        self._put(
            card, 1, 0, "到达城市", to_wrap,
            tip="到达城市：只选择城市；12306 查询会按同城展开（如 上海 会包含上海虹桥、上海等）。"
                "想只接受某个/某些具体到达站，用“到达站筛选”。",
        )
        dep_wrap, self.e_dep = self._picker(
            card, self.v_dep,
            lambda anchor: self._open_station_popup(
                anchor, self.v_dep, multi=True, city_name=self.v_from.get()
            ),
            width=16,
        )
        self._put(
            card, 1, 2, "出发站筛选", dep_wrap,
            tip="出发站筛选（可选）：从所选出发城市的车站里，只接受列表中的实际上车站，可多选；"
                "留空表示该城市所有车站都接受。例如出发城市选 北京，这里选 北京南、北京西，就只接受这两站。",
        )
        arr_wrap, self.e_arr = self._picker(
            card, self.v_arr,
            lambda anchor: self._open_station_popup(
                anchor, self.v_arr, multi=True, city_name=self.v_to.get()
            ),
            width=18,
        )
        self._put(
            card, 2, 0, "到达站筛选", arr_wrap,
            tip="到达站筛选（可选）：从所选到达城市的车站里，只接受列表中的实际到达站，可多选；"
                "留空表示该城市所有到达站都接受。",
        )
        self._hint(
            card, 3,
            "日期点击选择；出发/到达城市只选城市，筛选只选具体车站。点击后在弹出框里输入中文或拼音，"
            "按吻合度显示前 12 个选项；筛选项可多选，留空不限。",
        )

        # 车次与席别
        card = self._card("车次与席别")
        self.v_trains = tk.StringVar()
        self.v_prefix = tk.StringVar()
        self.v_seats = tk.StringVar()

        self.e_trains = ttk.Entry(card, textvariable=self.v_trains)
        self._put_wide(
            card, 0, "车次（按顺序优先）", self.e_trains,
            tip="车次：只抢这些具体车次，多个用逗号分隔，按填写顺序优先（排在前面的有票先买）。"
                "填写后“车次前缀”会被忽略。例如：G1 或 G3。",
        )
        self.e_prefix = ttk.Entry(card, textvariable=self.v_prefix, width=18)
        self._put(
            card, 1, 0, "车次前缀", self.e_prefix,
            tip="车次前缀：按开头字符筛选，如 G、D、K，任何以该前缀开头的车次都行。"
                "仅在“车次”留空时生效。",
        )
        seat_wrap, self.e_seats = self._picker(
            card, self.v_seats, lambda anchor: self._open_seat_popup(anchor), width=16
        )
        self._put(card, 1, 2, "席别优先级", seat_wrap)
        self._hint(card, 2, "车次留空时按前缀匹配。席别点击“席别优先级”字段点选，点选顺序即优先级；再点一次取消。")

        # 乘车人与票种
        card = self._card("乘车人与票种")
        self.v_passengers = tk.StringVar()
        self.v_ticket = tk.StringVar()
        self.v_student = tk.StringVar()
        self.v_disabled = tk.StringVar()
        self._put(card, 0, 0, "乘车人", ttk.Entry(card, textvariable=self.v_passengers, width=18))
        self._put(
            card, 0, 2, "票种",
            ttk.Combobox(card, textvariable=self.v_ticket, state="readonly", width=14,
                         values=["成人票", "学生票", "儿童票", "残军票"]),
        )
        self._put(
            card, 1, 0, "学生优惠提示",
            ttk.Combobox(card, textvariable=self.v_student, state="readonly", width=18, values=["是", "否"]),
        )
        self._put(
            card, 1, 2, "残疾人座位提示",
            ttk.Combobox(card, textvariable=self.v_disabled, state="readonly", width=14, values=["是", "否"]),
        )
        self._hint(card, 2, "遇到“是否使用学生优惠”时自动选择的答案；以及“是否分配残疾人座位”时自动选择的答案。")

        # 开抢与频率
        card = self._card("开抢与频率")
        self.v_start = tk.StringVar()
        self.v_duration = tk.StringVar()
        self.v_interval = tk.StringVar()
        self.v_jitter = tk.StringVar()
        self.v_login_timeout = tk.StringVar()
        self.v_order_timeout = tk.StringVar()
        self._put_wide(
            card, 0, "开抢时间", ttk.Entry(card, textvariable=self.v_start),
            tip="开始查票的时间，格式 YYYY-MM-DD HH:MM:SS（一般填车站起售时间）。留空则立即开始。"
                "脚本按 12306 服务器时间校准，开抢前 10 分钟会预检登录。",
        )
        self._put(
            card, 1, 0, "持续分钟", ttk.Entry(card, textvariable=self.v_duration, width=18),
            tip="开始后持续查票多少分钟；到时间仍未买到就停止。建议 5～15 分钟，避免长时间挂机。",
        )
        self._put(
            card, 1, 2, "查询间隔（秒）", ttk.Entry(card, textvariable=self.v_interval, width=16),
            tip="每次查询之间的基础间隔秒数，默认约 1.5 秒。间隔越小越容易触发风控或验证码。",
        )
        self._put(
            card, 2, 0, "随机抖动（秒）", ttk.Entry(card, textvariable=self.v_jitter, width=18),
            tip="在基础间隔上随机上下浮动的秒数，默认 ±0.5 秒；让查询节奏不那么机械。",
        )
        self._put(
            card, 2, 2, "登录等待（秒）", ttk.Entry(card, textvariable=self.v_login_timeout, width=16),
            tip="需要扫码登录时，等待你完成扫码的最长秒数；超过时间会退出。",
        )
        self._put(
            card, 3, 0, "下单等待（秒）", ttk.Entry(card, textvariable=self.v_order_timeout, width=18),
            tip="提交订单后等待下单结果的最长秒数；遇到滑块验证时，也会在这段时间内等待手动完成。",
        )
        self._hint(card, 4, "开抢时间格式 YYYY-MM-DD HH:MM:SS，留空立即开始；脚本按 12306 服务器时间校准，开抢前 10 分钟会预检登录。")

        # 高级
        card = self._card("高级")
        self.v_browser = tk.StringVar()
        self.v_profile = tk.StringVar()
        self.v_dry = tk.BooleanVar()
        self.v_manual = tk.BooleanVar()
        self.v_headless = tk.BooleanVar()
        self._put(
            card, 0, 0, "浏览器内核",
            ttk.Combobox(card, textvariable=self.v_browser, state="readonly", width=18,
                         values=["auto", "chrome", "msedge", "chromium"]),
        )
        self._put(card, 0, 2, "登录态目录", ttk.Entry(card, textvariable=self.v_profile, width=16))
        ttk.Checkbutton(card, text="仅查询不下单（dry_run）", variable=self.v_dry, style="TCheckbutton").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=5
        )
        ttk.Checkbutton(card, text="手动确认订单（只进入确认页）", variable=self.v_manual, style="TCheckbutton").grid(
            row=1, column=2, columnspan=2, sticky="w", pady=5
        )
        ttk.Checkbutton(card, text="无头模式（正式抢票别用）", variable=self.v_headless, style="TCheckbutton").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=5
        )
        self._hint(card, 3, "登录态保存在该目录（相对本目录）；浏览器 auto 会优先使用本机 Chrome。")

        # 右侧日志
        logf = ttk.LabelFrame(body, text="运行日志", style="Card.TLabelframe", padding=(8, 8))
        logf.grid(row=0, column=1, sticky="nsew")
        logf.rowconfigure(0, weight=1)
        logf.columnconfigure(0, weight=1)
        self.log = tk.Text(
            logf, bg="#0B1220", fg="#D7E3F4", insertbackground="#FFFFFF",
            relief="flat", wrap="word", state="disabled", font=(FONT, 9), padx=10, pady=8,
            width=1, height=1,
        )
        log_scroll = ttk.Scrollbar(logf, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=log_scroll.set)
        self.log.grid(row=0, column=0, sticky="nsew")
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log.tag_configure("ok", foreground="#4ADE80")
        self.log.tag_configure("warn", foreground="#FBBF24")
        self.log.tag_configure("err", foreground="#F87171")

        # 底部操作栏
        bar = ttk.Frame(self.root)
        bar.grid(row=2, column=0, sticky="ew", padx=18, pady=12)
        self.status_var = tk.StringVar(value="状态：空闲")
        ttk.Label(bar, textvariable=self.status_var, style="Status.TLabel").pack(side="left")
        self.btn_start = ttk.Button(bar, text="开始抢票", style="Accent.TButton", command=self.start_clicked)
        self.btn_start.pack(side="right")
        self.btn_stop = ttk.Button(
            bar, text="停止", style="Danger.TButton", command=self.stop_clicked, state="disabled"
        )
        self.btn_stop.pack(side="right", padx=(8, 0))
        self.btn_test = ttk.Button(bar, text="测试查询", command=self.test_clicked)
        self.btn_test.pack(side="right", padx=(8, 0))
        self.btn_save = ttk.Button(bar, text="保存配置", command=self.save_clicked)
        self.btn_save.pack(side="right", padx=(8, 0))

    def _on_mousewheel(self, event) -> None:
        if self._popup is not None:
            self._close_popup()
        try:
            x, y = event.x_root, event.y_root
            x0, y0 = self.canvas.winfo_rootx(), self.canvas.winfo_rooty()
            if x0 <= x <= x0 + self.canvas.winfo_width() and y0 <= y <= y0 + self.canvas.winfo_height():
                self.canvas.yview_scroll(int(-event.delta / 120), "units")
        except Exception:
            pass

    def _center_window(self) -> None:
        try:
            self.root.update_idletasks()
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            w = min(1240, max(960, sw - 100))
            h = min(820, max(640, sh - 140))
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 3)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    # ------------------------------------------------------------------ 站点与日期选择

    def _load_station_data(self) -> None:
        path = APP_DIR / "cache" / "station_name.js"
        raw = None
        for candidate in (path, BUNDLED_STATION_PATH):
            if candidate.exists():
                try:
                    raw = candidate.read_bytes()
                    break
                except Exception:
                    raw = None
        if raw is None:
            try:
                req = urllib.request.Request(
                    STATION_JS_URL,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"},
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw = resp.read()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            except Exception:
                raw = None
        names: set[str] = set()
        cities: set[str] = set()
        city_members: dict[str, list[str]] = {}
        if raw:
            text = None
            for enc in ("utf-8", "gb18030"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if text is None:
                text = raw.decode("utf-8", errors="replace")
            for part in text.split("@")[1:]:
                fields = part.split("|")
                if len(fields) >= 5:
                    name = fields[1].strip()
                    if name:
                        names.add(name)
                        if fields[3].strip():
                            self._station_pinyin[name] = fields[3].strip().lower()
                        if fields[4].strip():
                            self._station_initials[name] = fields[4].strip().lower()
                    if len(fields) >= 8:
                        city = fields[7].strip()
                        if city:
                            cities.add(city)
                            if name:
                                members = city_members.setdefault(city, [])
                                if name not in members:
                                    members.append(name)
        if not names:
            names.update(POPULAR_STATIONS)
            names.update(POPULAR_CITIES)
        if not cities:
            cities.update(POPULAR_CITIES)
        for city in cities:
            city_members.setdefault(city, [])
        self._city_names = sorted(cities)
        self._city_set = cities
        self._city_station_map = {c: sorted(v) for c, v in city_members.items()}
        self._station_names = sorted(names)
        self._station_set = names

    @staticmethod
    def _normalize_station_query(query: str) -> str:
        q = (query or "").strip().lower().replace(" ", "")
        if len(q) > 1 and q.endswith("站"):
            q = q[:-1]
        return q

    def _station_score(self, name: str, query: str) -> int:
        n = name.lower()
        score = 0
        if n == query:
            score = 10000
        elif n.startswith(query):
            score = 6000 - (len(n) - len(query)) * 8
        elif query in n:
            score = 4500 - n.index(query) * 40 - (len(n) - len(query)) * 8
        else:
            pos = -1
            first = -1
            gaps = 0
            ok = True
            for ch in query:
                idx = n.find(ch, pos + 1)
                if idx < 0:
                    ok = False
                    break
                if first < 0:
                    first = idx
                if pos >= 0:
                    gaps += idx - pos - 1
                pos = idx
            if ok:
                score = 3200 - first * 20 - gaps * 12 - (len(n) - len(query)) * 6
            else:
                common = sum(1 for ch in set(query) if ch in n)
                ratio = common / max(1, len(set(query)))
                # 只保留字重合度较高的结果，避免弱匹配混进前 12 条
                if common and ratio >= 0.75:
                    score = int(1500 * ratio) - (len(n) - len(query)) * 4
        if query.isascii():
            full = self._station_pinyin.get(name, "")
            short = self._station_initials.get(name, "")
            if full:
                if full == query:
                    score = max(score, 9000)
                elif full.startswith(query):
                    score = max(score, 5200 - (len(full) - len(query)) * 6)
                elif query in full:
                    score = max(score, 3000 - full.index(query) * 20)
            if short:
                if short == query:
                    score = max(score, 8000)
                elif short.startswith(query):
                    score = max(score, 4200 - (len(short) - len(query)) * 6)
        if score > 0 and (name in POPULAR_CITIES or name in POPULAR_STATIONS):
            score += 10
        return score

    def _station_matches(self, query: str, selected: list[str], limit: int = 12,
                         pool: list[str] | None = None,
                         popular: list[str] | None = None) -> list[str]:
        q = self._normalize_station_query(query)
        pool = pool if pool is not None else self._station_names
        popular = popular if popular is not None else POPULAR_STATIONS
        if not q:
            result: list[str] = []
            for name in selected:
                if name and name not in result:
                    result.append(name)
            pool_set = set(pool)
            for name in popular:
                if name in pool_set and name not in result:
                    result.append(name)
            if not result:
                result = list(pool)[:limit]
            return result[:limit]
        scored = []
        for name in pool:
            s = self._station_score(name, q)
            if s > 0:
                scored.append((s, name))
        scored.sort(key=lambda item: (-item[0], len(item[1]), item[1]))
        return [name for _, name in scored[:limit]]

    def _make_help_icon(self, parent, text: str):
        """灰色半透明感叹号图标：鼠标悬停显示说明。"""
        try:
            from PIL import Image, ImageDraw, ImageTk
            size = 36
            img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.ellipse((3, 3, size - 3, size - 3), fill=(100, 116, 139, 96))
            draw.rounded_rectangle((size // 2 - 2, 8, size // 2 + 2, 21), radius=2, fill=(255, 255, 255, 235))
            draw.ellipse((size // 2 - 2, 24, size // 2 + 2, 28), fill=(255, 255, 255, 235))
            try:
                resample = Image.Resampling.LANCZOS
            except Exception:
                resample = Image.LANCZOS
            img = img.resize((18, 18), resample)
            photo = ImageTk.PhotoImage(img)
            widget = tk.Label(parent, image=photo, bg=self.CARD, bd=0, highlightthickness=0, cursor="question_arrow")
            widget.image = photo
        except Exception:
            widget = tk.Canvas(parent, width=18, height=18, bg=self.CARD, highlightthickness=0, bd=0, cursor="question_arrow")
            widget.create_oval(1, 1, 17, 17, fill="#DDE3EC", outline="")
            widget.create_text(9, 9, text="!", fill="#64748B", font=(FONT, 9, "bold"))
        tip_state = {"tip": None}

        def show(_event=None):
            if tip_state["tip"] is not None:
                return
            tip = tk.Toplevel(self.root)
            tip.overrideredirect(True)
            try:
                tip.attributes("-topmost", True)
            except Exception:
                pass
            tk.Label(
                tip, text=text, bg="#111827", fg="#F9FAFB", font=(FONT, 9),
                wraplength=300, justify="left", padx=10, pady=8,
            ).pack()
            tip.update_idletasks()
            x = widget.winfo_rootx() + 6
            y = widget.winfo_rooty() + widget.winfo_height() + 6
            w = tip.winfo_reqwidth()
            sw = self.root.winfo_screenwidth()
            if x + w > sw - 8:
                x = max(8, sw - w - 8)
            tip.geometry(f"+{int(x)}+{int(y)}")
            tip_state["tip"] = tip

        def hide(_event=None):
            tip = tip_state["tip"]
            tip_state["tip"] = None
            if tip is not None:
                try:
                    tip.destroy()
                except Exception:
                    pass

        widget.bind("<Enter>", show)
        widget.bind("<Leave>", hide)
        return widget

    def _picker(self, parent, var, command, width: int = 16):
        wrap = ttk.Frame(parent, style="Card.TFrame")
        wrap.columnconfigure(0, weight=1)
        entry = ttk.Entry(wrap, textvariable=var, width=width, state="readonly", cursor="hand2")
        entry.grid(row=0, column=0, sticky="ew")
        arrow = tk.Label(wrap, text="▾", bg=self.CARD, fg=self.MUTED, cursor="hand2", font=(FONT, 10))
        arrow.grid(row=0, column=1, sticky="e", padx=(4, 0))
        entry.bind("<Button-1>", lambda e: command(entry))
        arrow.bind("<Button-1>", lambda e: command(entry))
        return wrap, entry

    def _close_popup(self) -> None:
        popup = self._popup
        self._popup = None
        self._popup_owner = None
        self._popup_list = None
        self._popup_search = None
        if popup is not None:
            try:
                popup.destroy()
            except Exception:
                pass

    def _on_root_click(self, event) -> None:
        """点击主窗口里弹出框以外的位置时关闭下拉框。"""
        if self._popup is None:
            return
        try:
            widget_path = str(event.widget)
            owner = self._popup_owner
            if owner is not None:
                owner_path = str(owner)
                if widget_path == owner_path or widget_path.startswith(owner_path + "."):
                    return
        except Exception:
            pass
        self._close_popup()

    def _position_popup(self, popup, anchor, width: int, height: int) -> None:
        try:
            ax = anchor.winfo_rootx()
            ay = anchor.winfo_rooty() + anchor.winfo_height() + 2
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            w = int(min(max(anchor.winfo_width(), width), max(200, sw - 20)))
            x = int(min(max(8, ax), max(8, sw - w - 8)))
            y = int(ay)
            if y + height > sh - 56:
                y = int(anchor.winfo_rooty() - height - 2)
                if y < 8:
                    y = int(max(8, sh - height - 56))
            popup.geometry(f"{w}x{height}+{x}+{y}")
        except Exception:
            try:
                popup.geometry(f"+{anchor.winfo_rootx()}+{anchor.winfo_rooty() + anchor.winfo_height() + 2}")
            except Exception:
                pass

    def _open_station_popup(self, anchor, var, multi: bool = False,
                            city_only: bool = False, city_name: str = "") -> None:
        """文本框下方的可搜索下拉框：city_only=True 只列城市；否则列车站（可按城市限定）。"""
        self._close_popup()
        if city_only:
            pool = self._city_names
            popular = POPULAR_CITIES
            search_title = "搜索城市"
        else:
            pool = list(self._station_names)
            members = self._city_station_map.get(city_name.strip(), []) if city_name else []
            if members:
                pool = list(members)
            # 把已经选中的站保留在候选池里，方便取消勾选（即使它不属于当前城市）
            for name in split_list(var.get()):
                if name and name not in pool:
                    pool.append(name)
            popular = POPULAR_STATIONS
            search_title = "搜索车站"
        popup = tk.Toplevel(self.root)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg="#CBD5E1")
        outer = tk.Frame(popup, bg=self.CARD)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        search_row = tk.Frame(outer, bg=self.CARD)
        search_row.pack(fill="x", padx=8, pady=(8, 4))
        tk.Label(
            search_row, text=search_title, bg=self.CARD, fg=self.MUTED, font=(FONT, 9)
        ).pack(side="left", padx=(0, 6))
        svar = tk.StringVar()
        search = tk.Entry(
            search_row, textvariable=svar, relief="flat", bg="#F1F5F9", fg=self.TEXT,
            insertbackground=self.TEXT, font=(FONT, 10), highlightthickness=1,
            highlightbackground="#CBD5E1", highlightcolor=self.ACCENT,
        )
        search.pack(side="left", fill="x", expand=True, ipady=4)
        list_row = tk.Frame(outer, bg=self.CARD)
        list_row.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        lb = tk.Listbox(
            list_row, height=8, activestyle="none", relief="flat", bg=self.CARD, fg=self.TEXT,
            selectbackground="#DBEAFE", selectforeground=self.TEXT, highlightthickness=0,
            font=(FONT, 10), exportselection=False,
        )
        scroll = ttk.Scrollbar(list_row, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=scroll.set)
        lb.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        foot = tk.Frame(outer, bg=self.CARD)
        foot.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(
            foot, text="↑↓ 选择 · 回车确认 · Esc 关闭" + (" · 可多选" if multi else ""),
            bg=self.CARD, fg=self.MUTED, font=(FONT, 8),
        ).pack(side="left")
        clear_label = None
        if multi:
            clear_label = tk.Label(
                foot, text="清空已选", bg=self.CARD, fg=self.ACCENT, cursor="hand2",
                font=(FONT, 8, "underline"),
            )
            clear_label.pack(side="right")
        state = {"items": []}

        def current_value():
            raw = var.get().strip()
            return split_list(raw) if multi else ([raw] if raw else [])

        def refresh(*_args):
            query = svar.get().strip()
            selected = current_value()
            selected_set = set(selected)
            names = self._station_matches(query, selected, limit=12, pool=pool, popular=popular)
            state["items"] = names
            lb.delete(0, "end")
            for name in names:
                lb.insert("end", ("✓ " if name in selected_set else "   ") + name)
            lb.selection_clear(0, "end")

        def choose(name: str) -> None:
            if multi:
                selected = current_value()
                if name in selected:
                    selected.remove(name)
                else:
                    selected.append(name)
                var.set(", ".join(selected))
                refresh()
            else:
                var.set(name)
                self._close_popup()

        def pick_index(idx: int) -> None:
            if 0 <= idx < len(state["items"]):
                choose(state["items"][idx])

        def on_click(event):
            if lb.size() > 0:
                pick_index(lb.nearest(event.y))

        def move_selection(delta: int) -> None:
            n = lb.size()
            if n == 0:
                return
            cur = lb.curselection()
            idx = max(0, min(n - 1, (cur[0] if cur else 0) + delta))
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            lb.activate(idx)
            lb.see(idx)

        def on_return(_event):
            cur = lb.curselection()
            pick_index(cur[0] if cur else 0)
            return "break"

        svar.trace_add("write", refresh)
        lb.bind("<ButtonRelease-1>", on_click)
        search.bind("<Return>", on_return)
        search.bind("<Down>", lambda e: (move_selection(1), "break")[1])
        search.bind("<Up>", lambda e: (move_selection(-1), "break")[1])
        search.bind("<Escape>", lambda e: self._close_popup())
        popup.bind("<Escape>", lambda e: self._close_popup())
        if clear_label is not None:
            clear_label.bind("<Button-1>", lambda e: (var.set(""), refresh()))
        refresh()
        self._popup = popup
        self._popup_owner = anchor.master
        self._popup_list = lb
        self._popup_search = search
        popup.update_idletasks()
        self._position_popup(popup, anchor, 360 if multi else 300, popup.winfo_reqheight())
        popup.deiconify()
        popup.lift()
        try:
            popup.attributes("-topmost", True)
        except Exception:
            pass
        try:
            search.focus_force()
        except Exception:
            pass

    def _open_seat_popup(self, anchor) -> None:
        """席别优先级下拉选择：点选顺序即优先级。"""
        self._close_popup()
        popup = tk.Toplevel(self.root)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg="#CBD5E1")
        outer = tk.Frame(popup, bg=self.CARD)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(
            outer, text="席别优先级（数字越小越优先）", bg=self.CARD, fg=self.MUTED, font=(FONT, 9),
        ).pack(anchor="w", padx=8, pady=(8, 4))
        list_row = tk.Frame(outer, bg=self.CARD)
        list_row.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        lb = tk.Listbox(
            list_row, height=10, activestyle="none", relief="flat", bg=self.CARD, fg=self.TEXT,
            selectbackground="#DBEAFE", selectforeground=self.TEXT, highlightthickness=0,
            font=(FONT, 10), exportselection=False,
        )
        scroll = ttk.Scrollbar(list_row, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=scroll.set)
        lb.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        foot = tk.Frame(outer, bg=self.CARD)
        foot.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(
            foot, text="点选顺序=优先级，再点取消",
            bg=self.CARD, fg=self.MUTED, font=(FONT, 8),
        ).pack(side="left")
        clear_label = tk.Label(
            foot, text="清空已选", bg=self.CARD, fg=self.ACCENT, cursor="hand2",
            font=(FONT, 8, "underline"),
        )
        clear_label.pack(side="right")

        def current_value():
            return split_list(self.v_seats.get())

        def refresh():
            selected = current_value()
            lb.delete(0, "end")
            for name in SEAT_TYPES:
                prefix = f"✓ {selected.index(name) + 1}. " if name in selected else "     "
                lb.insert("end", prefix + name)

        def toggle(idx: int) -> None:
            if not (0 <= idx < len(SEAT_TYPES)):
                return
            name = SEAT_TYPES[idx]
            selected = current_value()
            if name in selected:
                selected.remove(name)
            else:
                selected.append(name)
            self.v_seats.set(", ".join(selected))
            refresh()

        def on_click(event):
            if lb.size() > 0:
                toggle(lb.nearest(event.y))

        lb.bind("<ButtonRelease-1>", on_click)
        clear_label.bind("<Button-1>", lambda e: (self.v_seats.set(""), refresh()))
        popup.bind("<Escape>", lambda e: self._close_popup())
        refresh()
        self._popup = popup
        self._popup_owner = anchor.master
        self._popup_list = lb
        self._popup_search = None
        popup.update_idletasks()
        self._position_popup(popup, anchor, 320, popup.winfo_reqheight())
        popup.deiconify()
        popup.lift()
        try:
            popup.attributes("-topmost", True)
        except Exception:
            pass
        try:
            popup.focus_force()
        except Exception:
            pass

    def _open_date_popup(self, anchor) -> None:
        """文本框下方的日历下拉选择器。"""
        self._close_popup()
        try:
            current = datetime.strptime(self.v_date.get().strip(), "%Y-%m-%d").date()
        except Exception:
            current = datetime.now().date()
        state = {"year": current.year, "month": current.month}
        popup = tk.Toplevel(self.root)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg="#CBD5E1")
        outer = tk.Frame(popup, bg=self.CARD)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        head = tk.Frame(outer, bg=self.CARD)
        head.pack(fill="x", padx=8, pady=(8, 4))
        title = tk.Label(head, text="", bg=self.CARD, fg=self.TEXT, font=(FONT, 10, "bold"))

        def nav_btn(text: str, command, side: str) -> None:
            btn = tk.Button(
                head, text=text, command=command, bg=self.CARD, fg=self.TEXT,
                activebackground="#E2E8F0", relief="flat", bd=0, highlightthickness=0,
                cursor="hand2", font=(FONT, 11), padx=6, pady=0,
            )
            btn.pack(side=side)

        def shift(months: int) -> None:
            total = state["year"] * 12 + (state["month"] - 1) + months
            state["year"], month0 = divmod(total, 12)
            state["month"] = month0 + 1
            render()

        def choose(day: int) -> None:
            self.v_date.set(f"{state['year']:04d}-{state['month']:02d}-{day:02d}")
            self._close_popup()

        def render() -> None:
            for child in days.winfo_children():
                child.destroy()
            title.configure(text=f"{state['year']}年{state['month']}月")
            try:
                selected = datetime.strptime(self.v_date.get().strip(), "%Y-%m-%d").date()
            except Exception:
                selected = None
            today = datetime.now().date()
            weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(state["year"], state["month"])
            for r, week_days in enumerate(weeks):
                for c, day in enumerate(week_days):
                    if day == 0:
                        continue
                    d = datetime(state["year"], state["month"], day).date()
                    bg, fg = self.CARD, self.TEXT
                    if selected == d:
                        bg, fg = self.ACCENT, "#FFFFFF"
                    elif today == d:
                        bg, fg = "#DBEAFE", self.ACCENT
                    btn = tk.Button(
                        days, text=str(day), command=lambda dd=day: choose(dd),
                        bg=bg, fg=fg, activebackground="#BFDBFE", relief="flat", bd=0,
                        highlightthickness=0, cursor="hand2", font=(FONT, 9), padx=2, pady=2,
                    )
                    btn.grid(row=r, column=c, sticky="nsew", padx=1, pady=1)

        nav_btn("«", lambda: shift(-12), "left")
        nav_btn("‹", lambda: shift(-1), "left")
        nav_btn("»", lambda: shift(12), "right")
        nav_btn("›", lambda: shift(1), "right")
        title.pack(side="left", expand=True)
        week = tk.Frame(outer, bg=self.CARD)
        week.pack(fill="x", padx=8, pady=(2, 0))
        for i, wd in enumerate(["一", "二", "三", "四", "五", "六", "日"]):
            tk.Label(week, text=wd, width=4, bg=self.CARD, fg=self.MUTED, font=(FONT, 9)).grid(
                row=0, column=i, sticky="nsew"
            )
        for i in range(7):
            week.columnconfigure(i, weight=1)
        days = tk.Frame(outer, bg=self.CARD)
        days.pack(fill="x", padx=8, pady=(0, 8))
        for i in range(7):
            days.columnconfigure(i, weight=1)
        render()
        self._popup = popup
        self._popup_owner = anchor.master
        popup.bind("<Escape>", lambda e: self._close_popup())
        popup.update_idletasks()
        self._position_popup(popup, anchor, max(280, popup.winfo_reqwidth()), popup.winfo_reqheight())
        popup.deiconify()
        popup.lift()
        try:
            popup.attributes("-topmost", True)
        except Exception:
            pass
        try:
            popup.focus_force()
        except Exception:
            pass

    # ------------------------------------------------------------------ 配置读写

    def _load_config(self) -> None:
        cfg: dict = {}
        load_path = CONFIG_PATH
        if not load_path.exists():
            for example in (APP_DIR / "config.example.json", EXAMPLE_PATH):
                if example.exists():
                    load_path = example
                    break
        if load_path.exists():
            try:
                cfg = json.loads(load_path.read_text(encoding="utf-8-sig"))
            except Exception as e:
                messagebox.showwarning("读取配置失败", f"{load_path.name}\n{e}")
        self._base_cfg = dict(cfg)
        self.v_date.set(str(cfg.get("date", "")))
        self.v_from.set(str(cfg.get("from_station", "")))
        self.v_to.set(str(cfg.get("to_station", "")))
        self.v_dep.set(", ".join(cfg.get("departure_stations") or []))
        self.v_arr.set(", ".join(cfg.get("arrival_stations") or []))
        self.v_trains.set(", ".join(cfg.get("trains") or []))
        self.v_prefix.set(", ".join(cfg.get("train_prefixes") or []))
        self.v_seats.set(", ".join(cfg.get("seat_types") or []))
        self.v_passengers.set(", ".join(cfg.get("passengers") or []))
        self.v_ticket.set(str(cfg.get("ticket_type", "成人票")))
        answers = cfg.get("prompt_answers") or {}
        self.v_student.set("是" if str(answers.get("学生优惠", answers.get("学生票优惠", "否"))) == "是" else "否")
        self.v_disabled.set("是" if str(answers.get("残疾人", "是")) == "是" else "否")
        self.v_start.set(str(cfg.get("start_time", "")))
        self.v_duration.set(str(cfg.get("max_duration_minutes", 10)))
        self.v_interval.set(str(cfg.get("interval_seconds", 1.5)))
        self.v_jitter.set(str(cfg.get("interval_jitter_seconds", 0.5)))
        self.v_login_timeout.set(str(cfg.get("login_timeout_seconds", 300)))
        self.v_order_timeout.set(str(cfg.get("order_timeout_seconds", 180)))
        self.v_browser.set(str(cfg.get("browser_channel", "auto")))
        self.v_profile.set(str(cfg.get("profile_dir", "browser_data")))
        self.v_dry.set(bool(cfg.get("dry_run", False)))
        self.v_manual.set(bool(cfg.get("manual_confirm", False)))
        self.v_headless.set(bool(cfg.get("headless", False)))

    def _collect_config(self) -> dict | None:
        date_text = self.v_date.get().strip()
        try:
            datetime.strptime(date_text, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("格式错误", "乘车日期格式应为 YYYY-MM-DD，例如 2026-12-31。")
            return None
        from_station = self.v_from.get().strip()
        to_station = self.v_to.get().strip()
        if not from_station or not to_station:
            messagebox.showerror("缺少城市", "请填写出发城市和到达城市。")
            return None
        if from_station not in self._city_set:
            messagebox.showerror("城市无效", f"“{from_station}”不是可选城市，请点击“出发城市”重新选择。")
            return None
        if to_station not in self._city_set:
            messagebox.showerror("城市无效", f"“{to_station}”不是可选城市，请点击“到达城市”重新选择。")
            return None
        for label, city, var in (("出发站筛选", from_station, self.v_dep),
                                 ("到达站筛选", to_station, self.v_arr)):
            members = set(self._city_station_map.get(city, []))
            if not members:
                continue
            invalid = [s for s in split_list(var.get()) if s not in members]
            if invalid:
                messagebox.showerror(
                    "车站不在城市内",
                    f"{label}里的 {'、'.join(invalid)} 不属于“{city}”，请重新选择筛选站。",
                )
                return None
        start_text = self.v_start.get().strip()
        if start_text:
            try:
                datetime.strptime(start_text, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                messagebox.showerror("格式错误", "开抢时间格式应为 YYYY-MM-DD HH:MM:SS，可留空表示立即开始。")
                return None

        nums: dict[str, float] = {}
        for var, label, key in (
            (self.v_duration, "持续分钟", "max_duration_minutes"),
            (self.v_interval, "查询间隔", "interval_seconds"),
            (self.v_jitter, "随机抖动", "interval_jitter_seconds"),
            (self.v_login_timeout, "登录等待秒数", "login_timeout_seconds"),
            (self.v_order_timeout, "下单等待秒数", "order_timeout_seconds"),
        ):
            try:
                nums[key] = float(var.get())
            except ValueError:
                messagebox.showerror("格式错误", f"{label} 需要填写数字。")
                return None
        seats = split_list(self.v_seats.get())
        if not seats:
            messagebox.showerror("缺少席别", "请至少填写一个席别，例如：二等座, 一等座。")
            return None
        dry_run = bool(self.v_dry.get())
        passengers = split_list(self.v_passengers.get())
        if not dry_run and not passengers:
            messagebox.showerror("缺少乘车人", "正式抢票需要填写乘车人姓名（须与 12306 常用联系人一致）。")
            return None

        student_answer = self.v_student.get() or "否"
        disabled_answer = self.v_disabled.get() or "是"

        cfg: dict = {}
        try:
            if CONFIG_PATH.exists():
                cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        except Exception:
            cfg = dict(self._base_cfg)
        cfg.update({
            "date": date_text,
            "from_station": from_station,
            "to_station": to_station,
            "departure_stations": split_list(self.v_dep.get()),
            "arrival_stations": split_list(self.v_arr.get()),
            "trains": [t.upper() for t in split_list(self.v_trains.get())],
            "train_prefixes": [t.upper() for t in split_list(self.v_prefix.get())],
            "seat_types": seats,
            "passengers": passengers,
            "ticket_type": self.v_ticket.get().strip() or "成人票",
            "prompt_answers": {
                "学生优惠": student_answer,
                "学生票优惠": student_answer,
                "残疾人": disabled_answer,
            },
            "start_time": start_text,
            "max_duration_minutes": nums["max_duration_minutes"],
            "interval_seconds": nums["interval_seconds"],
            "interval_jitter_seconds": nums["interval_jitter_seconds"],
            "dry_run": dry_run,
            "manual_confirm": bool(self.v_manual.get()),
            "profile_dir": self.v_profile.get().strip() or "browser_data",
            "headless": bool(self.v_headless.get()),
            "browser_channel": self.v_browser.get().strip() or "auto",
            "login_timeout_seconds": nums["login_timeout_seconds"],
            "order_timeout_seconds": nums["order_timeout_seconds"],
        })
        cfg.setdefault("purpose_codes", "ADULT")
        if float(cfg["max_duration_minutes"]).is_integer():
            cfg["max_duration_minutes"] = int(cfg["max_duration_minutes"])
        return cfg

    def _save_config(self, show_status: bool = True) -> dict | None:
        cfg = self._collect_config()
        if cfg is None:
            return None
        try:
            CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception as e:
            messagebox.showerror("保存失败", str(e))
            return None
        self._base_cfg = cfg
        if show_status:
            self.status_var.set("状态：配置已保存")
            self._append_log("配置已保存到 config.json。")
        return cfg

    # ------------------------------------------------------------------ 按钮与进程

    def save_clicked(self) -> None:
        self._save_config(show_status=True)

    def start_clicked(self) -> None:
        self._start_run(once=False)

    def test_clicked(self) -> None:
        self._start_run(once=True)

    def _running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _start_run(self, once: bool) -> None:
        if self._running():
            messagebox.showinfo("正在运行", "已有任务在运行，请先点击“停止”。")
            return
        self._close_popup()
        if not getattr(sys, "frozen", False) and not SCRIPT_PATH.exists():
            messagebox.showerror("缺少主程序", f"找不到 {SCRIPT_PATH}")
            return
        cfg = self._save_config(show_status=False)
        if cfg is None:
            return
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        if getattr(sys, "frozen", False):
            base_cmd = [sys.executable]
        else:
            base_cmd = [sys.executable, "-u", str(SCRIPT_PATH)]
        if once:
            test_cfg = copy.deepcopy(cfg)
            test_cfg.update({
                "dry_run": True,
                "start_time": "",
                "headless": True,
                "max_duration_minutes": 2,
            })
            try:
                TMP_TEST_CONFIG.write_text(
                    json.dumps(test_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
            except Exception as e:
                messagebox.showerror("写入临时配置失败", str(e))
                return
            self._tmp_test = TMP_TEST_CONFIG
            cmd = base_cmd + ["--config", str(TMP_TEST_CONFIG), "--once", "--headless"]
            label = "测试查询（只查票、不登录、不下单，最长约 2 分钟）"
        else:
            self._tmp_test = None
            cmd = base_cmd + ["--config", str(CONFIG_PATH)]
            label = "抢票任务"
        kwargs = dict(
            cwd=str(APP_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.proc = subprocess.Popen(cmd, **kwargs)
        except Exception as e:
            self._tmp_test = None
            messagebox.showerror("启动失败", f"{type(e).__name__}: {e}")
            return
        self._stop_requested = False
        self._awaiting_pay = False
        self._clear_log()
        self._append_log(f"▶ 启动{label} …")
        self.status_var.set("状态：启动中…")
        self.btn_start.configure(state="disabled")
        self.btn_test.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _reader(self, proc) -> None:
        try:
            if proc.stdout is not None:
                for line in iter(proc.stdout.readline, ""):
                    self.msg_queue.put(("line", line.rstrip("\r\n")))
        except Exception as e:
            self.msg_queue.put(("line", f"[日志读取异常] {e}"))
        finally:
            try:
                code = proc.wait()
            except Exception:
                code = -1
            self.msg_queue.put(("exit", code))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "line":
                    self._append_log(str(payload))
                    self._update_status(str(payload))
                elif kind == "exit":
                    self._on_process_exit(int(payload))
        except queue.Empty:
            pass
        self.root.after(120, self._poll_queue)

    def _update_status(self, line: str) -> None:
        msg = re.sub(r"^\[\d{2}:\d{2}:\d{2}\]\s*", "", line.strip())
        if not msg:
            return
        if "请用 12306 App 扫描" in msg:
            self._awaiting_pay = False
            self.status_var.set("状态：等待扫码登录…")
        elif "登录成功" in msg:
            self.status_var.set("状态：已登录")
        elif "等待开抢时间" in msg:
            self.status_var.set("状态：等待开抢 " + msg.split("等待开抢时间", 1)[-1][:22])
        elif "到达设定的开抢时间" in msg:
            self.status_var.set("状态：开抢时间到，查询中…")
        elif "发现可买" in msg:
            self.status_var.set("状态：发现余票，正在下单…")
        elif "订单已提交成功" in msg:
            self._awaiting_pay = True
            self.status_var.set("状态：已进入支付页，请尽快支付！")
        elif "运行时间内没有抢到票" in msg:
            self.status_var.set("状态：本次未抢到票")
        elif "登录未完成" in msg or "脚本退出" in msg:
            self.status_var.set("状态：任务结束")

    def _append_log(self, line: str) -> None:
        text = self.log
        tag = None
        if any(k in line for k in ("失败", "异常", "错误", "Traceback")):
            tag = "err"
        elif any(k in line for k in ("成功", "发现可买", "已进入支付页")):
            tag = "ok"
        elif any(k in line for k in ("请用 12306", "超时", "等待开抢")):
            tag = "warn"
        text.configure(state="normal")
        if tag:
            text.insert("end", line + "\n", tag)
        else:
            text.insert("end", line + "\n")
        try:
            total = int(text.index("end-1c").split(".")[0])
            if total > 4000:
                text.delete("1.0", f"{total - 3000}.0")
        except Exception:
            pass
        text.see("end")
        text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _on_process_exit(self, code: int) -> None:
        self.proc = None
        tmp = self._tmp_test
        self._tmp_test = None
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
        stopped = self._stop_requested
        self._stop_requested = False
        if stopped:
            self._append_log("■ 任务已停止。")
            self.status_var.set("状态：已停止")
        else:
            self._append_log(f"■ 任务结束，退出码 {code}。")
            if not self._awaiting_pay:
                self.status_var.set(f"状态：任务结束（退出码 {code}）")
        self.btn_start.configure(state="normal")
        self.btn_test.configure(state="normal")
        self.btn_stop.configure(state="disabled")

    def _terminate_process(self) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                proc.terminate()
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    def stop_clicked(self) -> None:
        if not self._running():
            self.status_var.set("状态：没有运行中的任务")
            return
        self._stop_requested = True
        self.status_var.set("状态：正在停止…")
        self._append_log("正在停止任务…")
        self.btn_stop.configure(state="disabled")
        self._terminate_process()

    def _on_close(self) -> None:
        if self._running():
            if not messagebox.askyesno("退出", "抢票任务正在运行，是否停止并退出？"):
                return
            self._stop_requested = True
            self._terminate_process()
        self.root.destroy()


def main() -> None:
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    GrabApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
