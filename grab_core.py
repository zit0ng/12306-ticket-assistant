#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
12306 抢票助手（Playwright 浏览器自动化）

特点：
- 复用真实浏览器会话，支持 12306 App 扫码登录，登录状态保存在 browser_data 目录
- 通过页面内 fetch 调用 12306 余票接口高频查询（默认 1 秒一次），发现目标余票后回到页面点击“预订”
- 在确认订单页按姓名勾选乘车人、按优先级选择席别，自动提交订单
- 遇到滑块/安全验证时暂停并提示在浏览器中手动完成
- 支持 dry_run（只探测不下单）和 --once（探测到一张票即退出，适合验证脚本）

用法：
    python 12306_grab.py --config config.json
    python 12306_grab.py --config config.json --once
    python 12306_grab.py --config config.json --headless   # 仅建议 dry_run / once 使用

依赖：pip install playwright && playwright install chromium
"""

from __future__ import annotations

import argparse
import email.utils
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError
except ImportError:  # pragma: no cover
    print("缺少 playwright，请先执行：pip install playwright && playwright install chromium")
    raise

TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")  # 北京时间为 UTC+8，无夏令时，避免依赖 tzdata
BASE = "https://kyfw.12306.cn"
INIT_URL = f"{BASE}/otn/leftTicket/init"
LOGIN_URL = f"{BASE}/otn/resources/login.html"
STATION_JS_URL = f"{BASE}/otn/resources/js/framework/station_name.js"
QUERY_API = f"{BASE}/otn/leftTicket/query"

# 12306 余票接口 result 字段（按 '|' 分割后）各席别所在下标
SEAT_FIELD = {
    "优选一等座": 20,
    "高级软卧": 21,
    "其他": 22,
    "软卧": 23,
    "一等卧": 23,
    "软座": 24,
    "特等座": 25,
    "无座": 26,
    "硬卧": 28,
    "二等卧": 28,
    "硬座": 29,
    "二等座": 30,
    "一等座": 31,
    "商务座": 32,
    "动卧": 33,
}

DEFAULTS = {
    "date": "",
    "from_station": "",
    "to_station": "",
    "departure_stations": [],
    "arrival_stations": [],
    "trains": [],
    "train_prefixes": [],
    "seat_types": ["二等座"],
    "passengers": [],
    "ticket_type": "成人票",
    "prompt_answers": {
        "学生优惠": "否",
        "学生票优惠": "否",
        "残疾人": "是",
    },
    "purpose_codes": "ADULT",
    "start_time": "",
    "max_duration_minutes": 10,
    "interval_seconds": 1.5,
    "interval_jitter_seconds": 0.5,
    "dry_run": False,
    "manual_confirm": False,
    "profile_dir": "browser_data",
    "headless": False,
    "browser_channel": "auto",
    "login_timeout_seconds": 300,
    "order_timeout_seconds": 180,
}


# --------------------------------------------------------------------------
# 工具函数
# --------------------------------------------------------------------------

def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def beep() -> None:
    try:
        import winsound  # Windows
        winsound.Beep(1000, 400)
    except Exception:
        try:
            print("\a", end="", flush=True)
        except Exception:
            pass


def enter_pressed() -> bool:
    """非阻塞检测终端里的回车键（Windows）。"""
    try:
        if os.name == "nt":
            import msvcrt
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                return ch in ("\r", "\n")
    except Exception:
        return False
    return False


def load_config(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        candidates = [p.with_name("config.example.json")]
        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.append(Path(meipass) / "config.example.json")
        chosen = None
        for example in candidates:
            if example.exists():
                chosen = example
                break
        if chosen is None:
            raise SystemExit(f"找不到配置文件：{p}")
        print(f"未找到 {p.name}，改用 {chosen.name} 作为示例配置。")
        p = chosen
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"配置文件 JSON 格式有误：{e}")
    cfg = dict(DEFAULTS)
    cfg.update(data or {})

    for key in ("date", "from_station", "to_station"):
        if not str(cfg.get(key, "")).strip():
            raise SystemExit(f"配置缺少必填项：{key}")
    try:
        datetime.strptime(cfg["date"], "%Y-%m-%d")
    except ValueError:
        raise SystemExit("date 格式应为 YYYY-MM-DD，例如 2026-12-29")
    if cfg.get("start_time"):
        try:
            datetime.strptime(cfg["start_time"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise SystemExit("start_time 格式应为 YYYY-MM-DD HH:MM:SS，例如 2026-12-17 14:00:00")
    if not cfg.get("seat_types"):
        raise SystemExit("seat_types 至少填一个席别")
    for s in cfg["seat_types"]:
        if s not in SEAT_FIELD:
            raise SystemExit(f"不支持的席别：{s}；可用：{', '.join(SEAT_FIELD)}")
    cfg["trains"] = [str(t).strip().upper() for t in (cfg.get("trains") or []) if str(t).strip()]
    cfg["train_prefixes"] = [str(t).strip().upper() for t in (cfg.get("train_prefixes") or []) if str(t).strip()]
    cfg["passengers"] = [str(t).strip() for t in (cfg.get("passengers") or []) if str(t).strip()]
    cfg["departure_stations"] = [str(t).strip() for t in (cfg.get("departure_stations") or []) if str(t).strip()]
    cfg["arrival_stations"] = [str(t).strip() for t in (cfg.get("arrival_stations") or []) if str(t).strip()]
    return cfg


def load_stations(ctx, cache_file: Path) -> dict:
    """读取 12306 车站名称 -> telecode 映射，远程失败时使用本地缓存。"""
    raw: bytes | None = None
    try:
        resp = ctx.request.get(STATION_JS_URL, timeout=20000)
        if resp.ok:
            raw = resp.body()
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_bytes(raw)
    except Exception as e:
        log(f"获取车站列表失败（将使用本地缓存）：{str(e)[:120]}")
    if raw is None and cache_file.exists():
        raw = cache_file.read_bytes()
    if not raw:
        raise SystemExit("没有可用的车站名称数据，请检查网络后重试。")

    text = None
    for enc in ("utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")

    mapping: dict[str, str] = {}
    city_first_code: dict[str, str] = {}
    for part in text.split("@")[1:]:
        fields = part.split("|")
        if len(fields) >= 3:
            name, code = fields[1].strip(), fields[2].strip()
            if name and code:
                mapping.setdefault(name, code)
            if len(fields) >= 8:
                city = fields[7].strip()
                if city and code and city not in city_first_code:
                    city_first_code[city] = code
    # 12306 会按同城展开查询：城市没有同名站时，用该城市第一个车站的 code 作为入口
    for city, code in city_first_code.items():
        mapping.setdefault(city, code)
    if not mapping:
        raise SystemExit("车站名称数据解析失败。")
    return mapping


def is_logged_in(page) -> bool:
    """用 12306 的 checkUser 接口判断登录状态。"""
    try:
        return bool(page.evaluate(
            """async () => {
                try {
                    const r = await fetch('/otn/login/checkUser', {
                        method: 'POST', credentials: 'include',
                        headers: {'X-Requested-With': 'XMLHttpRequest'}
                    });
                    const j = await r.json();
                    return !!(j && j.data && j.data.flag);
                } catch (e) { return false; }
            }"""
        ))
    except Exception:
        return False


def ensure_login(page, cfg: dict) -> bool:
    if is_logged_in(page):
        return True
    try:
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
    except Exception as e:
        log(f"打开登录页失败：{str(e)[:120]}")
        return False
    try:
        tab = page.locator("text=扫码登录").first
        if tab.count() and tab.is_visible():
            tab.click(timeout=3000)
    except Exception:
        pass
    try:
        # 登录页按 1440/1707 宽度会把右侧二维码裁掉；轻微缩小页面，保证二维码完整可见。
        page.evaluate("document.body.style.zoom = '0.78'")
    except Exception:
        pass
    beep()
    log("请用 12306 App 扫描浏览器里的二维码登录（约 1~2 分钟后自动继续）。")
    end = time.time() + float(cfg.get("login_timeout_seconds", 300))
    while time.time() < end:
        try:
            if is_logged_in(page):
                log("登录成功。")
                page.wait_for_timeout(800)
                return True
        except Exception:
            pass
        try:
            page.wait_for_timeout(1500)
        except Exception:
            break
    log("等待扫码登录超时。")
    return False


def detect_browser_channel(cfg: dict) -> str | None:
    """优先用本机安装的 Chrome/Edge，指纹比 Playwright 内置 Chromium 更接近普通用户。
    browser_channel: auto | chrome | msedge | chromium
    """
    choice = str(cfg.get("browser_channel", "auto") or "auto").strip().lower()
    if choice in ("chromium", "bundled", "none", "playwright"):
        return None
    if choice in ("chrome", "msedge"):
        return choice
    bases = []
    for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        value = os.environ.get(env)
        if value:
            bases.append(Path(value))
    for base in bases:
        if (base / "Google" / "Chrome" / "Application" / "chrome.exe").exists():
            return "chrome"
    for base in bases:
        if (base / "Microsoft" / "Edge" / "Application" / "msedge.exe").exists():
            return "msedge"
    return None


def server_time_offset(ctx) -> float:
    """用 12306 响应头 Date 计算本机时间与服务端的误差（秒）。"""
    try:
        resp = ctx.request.get(INIT_URL, timeout=15000)
        header = resp.headers.get("date")
        if header:
            dt = email.utils.parsedate_to_datetime(header)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            offset = dt.timestamp() - time.time()
            log(f"服务器时间校准：{offset:+.2f} 秒")
            return offset
    except Exception:
        pass
    return 0.0


def wait_until_start(cfg: dict, offset: float, page=None) -> None:
    start = cfg.get("start_time")
    if not start:
        return
    target = datetime.strptime(start, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ).timestamp()
    last_report = 0.0
    login_checked = False
    while True:
        remain = target - (time.time() + offset)
        if remain <= 0.25:
            log("到达设定的开抢时间。")
            return
        if page is not None and not login_checked and remain <= 600:
            login_checked = True
            log("开抢前 10 分钟预检登录状态 …")
            try:
                ok = is_logged_in(page)
            except Exception:
                ok = False
            if ok:
                log("登录状态有效。")
            else:
                log("登录状态已失效，请重新扫码登录（开抢前完成）。")
                if not ensure_login(page, cfg):
                    raise SystemExit("开抢前登录未完成，脚本退出。")
        now = time.time()
        if now - last_report >= 30:
            log(f"等待开抢时间 {start}（约剩 {int(remain)} 秒，按 12306 服务器时间）…")
            last_report = now
        time.sleep(min(max(remain - 0.25, 0.05), 20))


# --------------------------------------------------------------------------
# 查询
# --------------------------------------------------------------------------

FETCH_JS = """
async (url) => {
    try {
        const r = await fetch(url, {
            credentials: 'include', cache: 'no-store',
            headers: {
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json, text/javascript, */*; q=0.01'
            }
        });
        const t = await r.text();
        let j = null;
        try { j = JSON.parse(t); } catch (e) {}
        return {ok: r.ok, status: r.status, finalUrl: r.url, json: j,
                snippet: j ? '' : t.slice(0, 200)};
    } catch (e) {
        return {ok: false, error: String(e)};
    }
}
"""


def is_available(value: str) -> bool:
    value = (value or "").strip()
    return value == "有" or (value.isdigit() and int(value) > 0)


def train_wanted(code: str, cfg: dict) -> bool:
    code = code.upper()
    if cfg["trains"]:
        return code in cfg["trains"]
    if cfg["train_prefixes"]:
        return any(code.startswith(p) for p in cfg["train_prefixes"])
    return True


def poll_once(page, cfg: dict, codes: dict) -> tuple[list, str | None]:
    """查询一次余票接口，返回可下单候选列表或错误信息。"""
    url = (
        f"{QUERY_API}?leftTicketDTO.train_date={cfg['date']}"
        f"&leftTicketDTO.from_station={codes['from']}"
        f"&leftTicketDTO.to_station={codes['to']}"
        f"&purpose_codes={cfg.get('purpose_codes', 'ADULT')}"
    )
    res = page.evaluate(FETCH_JS, url)
    if not res or not res.get("ok"):
        return [], str((res or {}).get("error") or "网络请求失败")
    data = res.get("json")
    if not data:
        return [], f"接口返回非 JSON：{str(res.get('snippet', ''))[:120]}"
    if not data.get("status"):
        return [], " ".join(map(str, data.get("messages") or [])) or "接口 status=false"
    rows = ((data.get("data") or {}).get("result")) or []
    candidates = []
    for raw in rows:
        fields = raw.split("|")
        if len(fields) < 34:
            continue
        try:
            can_buy = fields[11]
            code = fields[3].strip()
        except IndexError:
            continue
        if can_buy != "Y" or not train_wanted(code, cfg):
            continue
        from_code = fields[6].strip()
        to_code = fields[7].strip()
        # 同城多站（如 北京/北京南、上海/上海虹桥）时按实际上下车站过滤
        if codes.get("dep_codes") and from_code not in codes["dep_codes"]:
            continue
        if codes.get("arr_codes") and to_code not in codes["arr_codes"]:
            continue
        for seat in cfg["seat_types"]:
            idx = SEAT_FIELD[seat]
            value = fields[idx] if idx < len(fields) else ""
            if is_available(value):
                candidates.append({
                    "code": code,
                    "train_no": fields[2],
                    "from_code": from_code,
                    "to_code": to_code,
                    "depart": fields[8],
                    "arrive": fields[9],
                    "duration": fields[10],
                    "seat": seat,
                    "avail": value,
                })
                break  # 同一车次取优先级最高的席别
    if cfg["trains"]:
        rank = {t: i for i, t in enumerate(cfg["trains"])}
        candidates.sort(key=lambda c: rank.get(c["code"].upper(), len(rank) + 1))
    return candidates, None


# --------------------------------------------------------------------------
# 页面操作
# --------------------------------------------------------------------------

FILL_QUERY_JS = """
([fromCode, fromName, toCode, toName, dateStr]) => {
    const setVal = (sel, v) => {
        const el = document.querySelector(sel);
        if (el) el.value = v;
    };
    setVal('#fromStation', fromCode);
    setVal('#fromStationText', fromName);
    setVal('#toStation', toCode);
    setVal('#toStationText', toName);
    const d = document.querySelector('#train_date');
    if (d) {
        d.value = dateStr;
        d.dispatchEvent(new Event('input', {bubbles: true}));
        d.dispatchEvent(new Event('change', {bubbles: true}));
    }
    return {
        from: (document.querySelector('#fromStation') || {}).value || '',
        to: (document.querySelector('#toStation') || {}).value || '',
        date: d ? d.value : ''
    };
}
"""


def open_init(page) -> None:
    if "/otn/leftTicket/init" not in page.url:
        page.goto(INIT_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(700)


def fill_query(page, cfg: dict, codes: dict) -> dict:
    return page.evaluate(
        FILL_QUERY_JS,
        [codes["from"], cfg["from_station"], codes["to"], cfg["to_station"], cfg["date"]],
    )


def click_and_wait_query(page, timeout: float = 12.0) -> bool:
    try:
        with page.expect_response(
            lambda r: "/otn/leftTicket/query" in r.url, timeout=int(timeout * 1000)
        ) as info:
            page.click("#query_ticket", timeout=5000)
        try:
            info.value.finished()
        except Exception:
            pass
        page.wait_for_timeout(250)
        return True
    except PWTimeoutError:
        return False
    except Exception as e:
        log(f"查询操作异常：{str(e).splitlines()[0][:140]}")
        return False


FIND_ROW_JS = """
(cand) => {
    document.querySelectorAll('#queryLeftTable tr[data-grab-target]').forEach(r => r.removeAttribute('data-grab-target'));
    const rows = [...document.querySelectorAll('#queryLeftTable tr')];
    for (const r of rows) {
        const a = r.querySelector('a.number');
        if (!a || ((a.textContent || '').trim() !== cand.code)) continue;
        const aid = a.id || '';
        // 同一车次可能对应多个到站，按 车次号_出发站码_到达站码 精确匹配本次要订的区间
        if (cand.train_no && aid && aid.includes('_')) {
            const tail = `_${cand.from_code}_${cand.to_code}`;
            if (aid !== `${cand.train_no}${tail}` && !aid.endsWith(tail)) continue;
        }
        const btn = r.querySelector('a.btn72');
        if (!btn) continue;
        r.setAttribute('data-grab-target', '1');
        const seats = [...r.querySelectorAll('td[id]')].map(td => ({
            seat: (td.id.split('_')[0] || ''), text: (td.innerText || '').trim()
        }));
        return {found: true, buttonText: (btn.innerText || '').trim(), seats: seats};
    }
    return {found: false};
}
"""


def find_row(page, cand: dict) -> dict:
    try:
        return page.evaluate(FIND_ROW_JS, cand) or {"found": False}
    except Exception:
        return {"found": False}


def wait_for_row(page, cand: dict, timeout: float = 6.0) -> dict:
    end = time.time() + timeout
    info = {"found": False}
    while time.time() < end:
        info = find_row(page, cand)
        if info.get("found"):
            return info
        page.wait_for_timeout(250)
    return info


def click_first_visible(page, selectors: list[str]) -> str | None:
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() and loc.first.is_visible():
                loc.first.click(timeout=3000)
                return sel
        except Exception:
            continue
    return None


SELECT_PASSENGERS_JS = r"""
(names) => {
    const boxes = [...document.querySelectorAll('input[id^="normalPassenger_"]')];
    const info = boxes.map(cb => {
        const holder = cb.closest('li') || cb.parentElement || document.body;
        let label = '';
        if (cb.id) {
            const lab = document.querySelector(`label[for="${cb.id}"]`);
            if (lab) label = lab.innerText || lab.textContent || '';
        }
        const text = (label || holder.innerText || holder.textContent || '').replace(/\s+/g, ' ').trim();
        return {cb: cb, text: text};
    });
    const out = {picked: [], missing: [], available: info.map(x => x.text.slice(0, 60))};
    const ordered = [...names].sort((a, b) => (b || '').length - (a || '').length);
    for (const n of ordered) {
        if (!n) continue;
        let hit = false;
        for (const it of info) {
            if (!it.text || !it.text.includes(n)) continue;
            hit = true;
            if (!it.cb.checked) it.cb.click();
        }
        if (hit) out.picked.push(n); else out.missing.push(n);
    }
    return out;
}
"""


def select_passengers(page, names: list[str]) -> dict:
    try:
        return page.evaluate(SELECT_PASSENGERS_JS, names)
    except Exception as e:
        log(f"勾选乘车人失败：{str(e)[:120]}")
        return {"picked": [], "missing": names, "available": []}


CHOOSE_TICKET_TYPE_JS = r"""
(text) => {
    let sels = [...document.querySelectorAll('select[id^="ticketType_"]')];
    if (!sels.length) {
        sels = [...document.querySelectorAll('select')].filter(s => {
            const texts = [...s.options].map(o => (o.textContent || '').trim());
            return texts.some(t => t.includes('成人票')) && texts.some(t => t.includes('学生票'));
        });
    }
    if (!sels.length) return {ok: false, reason: 'no-ticket-type-select', options: []};
    const options = [...sels[0].options].map(o => (o.textContent || '').trim());
    const chosen = [];
    for (const s of sels) {
        const idx = [...s.options].findIndex(o => (o.textContent || '').includes(text));
        if (idx < 0) return {ok: false, reason: 'option-not-found', options: options};
        s.selectedIndex = idx;
        s.dispatchEvent(new Event('change', {bubbles: true}));
        chosen.push((s.options[idx].textContent || '').trim());
    }
    return {ok: true, chosen: [...new Set(chosen)]};
}
"""


def choose_ticket_type(page, ticket_type: str) -> dict:
    try:
        return page.evaluate(CHOOSE_TICKET_TYPE_JS, ticket_type) or {"ok": False}
    except Exception as e:
        log(f"选择票种失败：{str(e)[:120]}")
        return {"ok": False, "reason": "evaluate-error"}


CHOOSE_SEAT_JS = r"""
(seatTypes) => {
    const result = {ok: false, reason: '', options: []};
    const sels = [...document.querySelectorAll('select[id^="seatType_"]')];
    if (sels.length) {
        result.options = [...sels[0].options].map(o => ({text: (o.textContent || '').trim(), value: o.value}));
        for (const want of seatTypes) {
            let allHave = true;
            for (const s of sels) {
                if (![...s.options].some(o => (o.textContent || '').includes(want))) { allHave = false; break; }
            }
            if (!allHave) continue;
            const chosen = [];
            for (const s of sels) {
                const idx = [...s.options].findIndex(o => (o.textContent || '').includes(want));
                s.selectedIndex = idx;
                s.dispatchEvent(new Event('change', {bubbles: true}));
                chosen.push((s.options[idx].textContent || '').trim());
            }
            result.ok = true;
            result.seat = want;
            result.chosen = [...new Set(chosen)];
            result.reason = 'select';
            return result;
        }
        result.reason = 'no-matching-option';
        return result;
    }
    // 旧版页面：席别是 radio
    const radios = [...document.querySelectorAll('input[type="radio"]')];
    for (const want of seatTypes) {
        for (const r of radios) {
            if (!/seat/i.test((r.id || '') + ' ' + (r.name || ''))) continue;
            let txt = '';
            if (r.id) {
                const lab = document.querySelector(`label[for="${r.id}"]`);
                if (lab) txt = lab.innerText || '';
            }
            if (!txt) {
                const p = r.closest('label') || r.parentElement;
                if (p) txt = p.innerText || '';
            }
            if ((txt || '').includes(want)) {
                if (!r.checked) r.click();
                result.ok = true;
                result.seat = want;
                result.reason = 'radio';
                return result;
            }
        }
    }
    result.reason = 'no-seat-control';
    return result;
}
"""


def choose_seat(page, seat_types: list[str]) -> dict:
    try:
        return page.evaluate(CHOOSE_SEAT_JS, seat_types) or {"ok": False}
    except Exception as e:
        log(f"选择席别失败：{str(e)[:120]}")
        return {"ok": False, "reason": "evaluate-error"}


ANSWER_PROMPTS_JS = r"""
(rules) => {
    const out = [];
    const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
    const visible = (el) => {
        if (!el || !el.getBoundingClientRect) return false;
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        return parseFloat(st.opacity || '1') > 0;
    };
    const tokens = (ans) => ans === '否'
        ? ['否', '不使用', '不享受', '不需要', '不同意', '不接受', '取消']
        : ['是', '同意', '接受', '需要', '使用', '分配', '确定'];
    const textOf = (el) => {
        const tag = (el.tagName || '').toLowerCase();
        let txt = norm(el.innerText || el.textContent);
        if (!txt && tag === 'input') {
            if (el.labels && el.labels[0]) txt = norm(el.labels[0].innerText || el.labels[0].textContent);
            if (!txt && el.parentElement) txt = norm(el.parentElement.innerText || el.parentElement.textContent);
            if (!txt) txt = norm(el.value);
        }
        return txt;
    };
    const score = (el, ans) => {
        if (!visible(el) || el.hasAttribute('data-grab-answered')) return -1;
        const tag = (el.tagName || '').toLowerCase();
        if (!['a', 'button', 'label', 'input', 'span', 'div', 'li'].includes(tag)) return -1;
        if (tag === 'input' && !['radio', 'button', 'submit'].includes(el.type || '')) return -1;
        const txt = textOf(el);
        if (!txt || txt.length > 16 || txt.includes('是否')) return -1;
        const ts = tokens(ans);
        let s = -1;
        for (let i = 0; i < ts.length; i++) {
            const t = ts[i];
            if (txt === t) { s = 100 - i; break; }
            if (t.length >= 2 && txt.includes(t)) s = Math.max(s, 50 - i);
        }
        if (s < 0) return -1;
        if (['a', 'button', 'label'].includes(tag)) s += 10;
        if (tag === 'input' && el.type === 'radio') s += 10;
        try { if (getComputedStyle(el).cursor === 'pointer') s += 5; } catch (e) {}
        if (el.hasAttribute('onclick') || /button|radio|option/.test(el.getAttribute('role') || '')) s += 5;
        if (tag === 'span' || tag === 'div') s -= 3;
        return s;
    };
    for (const [keyword, answer] of Object.entries(rules)) {
        const kwEls = [...document.querySelectorAll('body *')].filter(
            el => visible(el) && norm(el.innerText || el.textContent).includes(keyword)
        );
        const leaves = kwEls.filter(el => ![...el.children].some(
            ch => visible(ch) && norm(ch.innerText || ch.textContent).includes(keyword)
        ));
        let done = false;
        for (const leaf of leaves) {
            let anc = leaf;
            for (let depth = 0; depth < 9 && anc && !done; depth++) {
                if (anc === document.body || anc === document.documentElement) break;
                const controls = [...anc.querySelectorAll('a,button,label,input,span,div,li')]
                    .map(el => ({el, score: score(el, answer)}))
                    .filter(x => x.score >= 0)
                    .sort((a, b) => b.score - a.score || textOf(a.el).length - textOf(b.el).length);
                if (controls.length) {
                    const target = controls[0].el;
                    const clickedText = textOf(target) || norm(target.value || '');
                    const isRadio = target.matches('input[type=radio]')
                        || (target.tagName === 'LABEL' && target.querySelector('input[type=radio]'))
                        || (target.control && target.control.matches && target.control.matches('input[type=radio]'));
                    target.setAttribute('data-grab-answered', '1');
                    try { target.scrollIntoView({block: 'center'}); } catch (e) {}
                    target.click();
                    out.push({keyword: keyword, answer: answer, clicked: clickedText, tag: target.tagName, extra: ''});
                    if (isRadio) {
                        const findConfirm = (host) => [...host.querySelectorAll('a,button')].find(b => {
                            if (!visible(b) || b === target) return false;
                            const t = norm(b.innerText || b.textContent);
                            return ['确定', '确认', '提交'].includes(t);
                        }) || null;
                        let host = anc;
                        let confirmBtn = findConfirm(host);
                        for (let k = 0; k < 4 && host && !confirmBtn; k++) {
                            host = host.parentElement;
                            if (!host || host === document.body) break;
                            if (!norm(host.innerText || host.textContent).includes(keyword)) continue;
                            confirmBtn = findConfirm(host);
                        }
                        if (confirmBtn) {
                            confirmBtn.setAttribute('data-grab-answered', '1');
                            confirmBtn.click();
                            out[out.length - 1].extra = norm(confirmBtn.innerText || confirmBtn.textContent);
                        }
                    }
                    done = true;
                }
                anc = anc.parentElement;
            }
            if (done) break;
        }
    }
    return out;
}
"""


def switch_to_adult_ticket(cfg: dict, reason: str = "") -> None:
    """学生票被 12306 拦下时，自动改用成人票并重试，学生优惠提示也改回“否”。"""
    if cfg.get("ticket_type") != "学生票":
        return
    cfg["ticket_type"] = "成人票"
    answers = cfg.get("prompt_answers") or {}
    for key in list(answers.keys()):
        if "学生" in key:
            answers[key] = "否"
    log("学生票下单未成功" + (f"（{reason[:80]}）" if reason else "") + "，自动改用成人票重试。")


def handle_prompts(page, cfg: dict) -> int:
    """按 prompt_answers 配置回答页面里的“是否使用学生优惠 / 是否分配残疾人座位”等提示。"""
    rules = cfg.get("prompt_answers") or {}
    if not rules:
        return 0
    try:
        clicked = page.evaluate(ANSWER_PROMPTS_JS, rules) or []
    except Exception:
        return 0
    for item in clicked:
        extra = item.get("extra") or ""
        log(f"检测到提示（{item.get('keyword')}），已点击“{item.get('clicked') or item.get('answer')}”"
            + (f"，并点击“{extra}”" if extra else ""))
    return len(clicked)


def install_dialog_handler(page, cfg: dict) -> None:
    """处理浏览器原生 confirm/alert：含关键词的提示按配置选择 是/否。"""
    def _on_dialog(dialog):
        try:
            message = dialog.message or ""
        except Exception:
            message = ""
        answer = None
        for keyword, value in (cfg.get("prompt_answers") or {}).items():
            if keyword in message:
                answer = value
                break
        try:
            if answer == "否":
                dialog.dismiss()
                log(f"检测到原生弹窗“{message[:40]}”，已选择：否")
            elif answer == "是":
                dialog.accept()
                log(f"检测到原生弹窗“{message[:40]}”，已选择：是")
            else:
                dialog.dismiss()
        except Exception:
            pass
    page.on("dialog", _on_dialog)


def wait_order_result(page, cfg: dict, auto_confirm: bool = False) -> str:
    """等待下单结果：success / retry"""
    end = time.time() + float(cfg.get("order_timeout_seconds", 180))
    clicked_confirm = False
    captcha_noted = False
    while time.time() < end:
        handle_prompts(page, cfg)
        if auto_confirm and not clicked_confirm:
            try:
                loc = page.locator("#qr_submit_id")
                if loc.count() and loc.first.is_visible():
                    loc.first.click(timeout=2500)
                    clicked_confirm = True
                    log("已点击“确认提交”。")
            except Exception:
                pass
        try:
            body = page.locator("body").inner_text(timeout=2000)
        except Exception:
            body = ""
        url = page.url
        lines = {ln.strip() for ln in (body or "").splitlines() if ln.strip()}
        if "payOrder" in url or "订单提交成功" in body or "支付订单" in lines or "支付订单信息" in body:
            return "success"
        captcha = (
            "拖动滑块" in body or "安全验证" in body
            or page.locator("#nc_1_wrapper, .nc-container, iframe[src*='nc_']").count() > 0
        )
        if captcha:
            if not captcha_noted:
                log("出现滑块/安全验证：请在浏览器里手动完成，脚本会继续等待结果。")
                beep()
                captcha_noted = True
        else:
            captcha_noted = False
        if "订票失败" in body:
            m = re.search(r"订票失败[!！]?\s*(?:原因[:：]\s*)?(.{0,160})", body, re.S)
            detail = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
            log("下单未成功：订票失败" + (f"（{detail[:160]}）" if detail else ""))
            if cfg.get("ticket_type") == "学生票" and any(
                k in detail for k in ("学生", "优惠", "区间", "次数", "核验", "资质")
            ):
                switch_to_adult_ticket(cfg, detail)
            return "retry"
        for bad in ("余票不足", "车票已售完", "已售完", "排队人数超过", "系统繁忙",
                    "提交失败", "操作失败", "网络可能存在问题", "学生优惠资质",
                    "优惠区间不符", "优惠次数超出"):
            if bad in body:
                log(f"下单未成功：{bad}")
                if cfg.get("ticket_type") == "学生票" and bad in (
                    "学生优惠资质", "优惠区间不符", "优惠次数超出"
                ):
                    switch_to_adult_ticket(cfg, bad)
                return "retry"
        page.wait_for_timeout(600)
    log("等待下单结果超时。")
    return "retry"


def complete_confirm(page, cfg: dict) -> str:
    end = time.time() + 20
    while time.time() < end:
        if page.locator("#normal_passenger_id, input[id^='normalPassenger_']").count():
            break
        page.wait_for_timeout(400)
    else:
        log("确认订单页没有出现乘车人列表（可能未登录或页面已改版）。")
        return "retry"

    if cfg.get("manual_confirm"):
        log("manual_confirm=true：请在浏览器中手动选择乘车人/席别并提交订单，脚本等待支付页出现。")
        return wait_order_result(page, cfg, auto_confirm=False)

    picked = select_passengers(page, cfg["passengers"])
    log(f"乘车人：已勾选 {picked.get('picked')}；未找到 {picked.get('missing')}")
    if not picked.get("picked"):
        log(f"没有匹配到乘车人，请检查 passengers 是否与常用联系人一致。页面乘车人：{picked.get('available')}")
        return "retry"

    ticket = choose_ticket_type(page, str(cfg.get("ticket_type", "成人票")))
    if ticket.get("ok"):
        log(f"票种：{ticket.get('chosen')}")
    else:
        opts = ticket.get("options") or []
        log(f"没有把票种设为“{cfg.get('ticket_type')}”（reason={ticket.get('reason')}，"
            f"可选项={opts[:8]}），放弃本次提交。")
        if cfg.get("ticket_type") == "学生票":
            switch_to_adult_ticket(cfg, f"票种选择失败：{ticket.get('reason')}")
        return "retry"
    page.wait_for_timeout(400)

    seat = choose_seat(page, cfg["seat_types"])
    if seat.get("ok"):
        log(f"已选择席别：{seat.get('chosen') or seat.get('seat')}")
    else:
        opts = seat.get("options") or []
        names = [o.get("text") for o in opts][:8]
        log(f"确认页没有目标席别（reason={seat.get('reason')}，可选项={names}），放弃本次提交。")
        return "retry"

    page.wait_for_timeout(400)
    handle_prompts(page, cfg)
    clicked = click_first_visible(page, [
        "#submitOrder_id",
        "a:has-text('提交订单')",
        "button:has-text('提交订单')",
    ])
    if not clicked:
        log("找不到“提交订单”按钮。")
        return "retry"
    log("已点击“提交订单”，等待确认/验证 …")
    return wait_order_result(page, cfg, auto_confirm=True)


def try_book(ctx, page, cfg: dict, codes: dict, cand: dict) -> tuple[str, object]:
    """点击预订 → 确认订单页 → 提交。返回 (status, page)。status: success / retry"""
    code = cand["code"]
    try:
        open_init(page)
        if not is_logged_in(page):
            log("登录状态已失效，请重新扫码登录。")
            if not ensure_login(page, cfg):
                return "retry", page
            open_init(page)
        fill_query(page, cfg, codes)
        if not click_and_wait_query(page):
            log("刷新余票列表超时。")
            return "retry", page
        info = wait_for_row(page, cand, timeout=6)
        if not info.get("found"):
            log(f"查询结果里没有车次 {code}（{cand['from_code']}→{cand['to_code']}）的“预订”按钮。")
            return "retry", page

        log(f"点击预订：{code} {cand['depart']}→{cand['arrive']}，目标席别 {cand['seat']}（余票 {cand['avail']}）")
        pages_before = len(ctx.pages)
        page.locator('#queryLeftTable tr[data-grab-target="1"] a.btn72').first.click(timeout=5000)
        page.wait_for_timeout(1500)
        if len(ctx.pages) > pages_before:
            page = ctx.pages[-1]
            install_dialog_handler(page, cfg)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass

        end = time.time() + 15
        while time.time() < end and "confirmPassenger" not in page.url:
            page.wait_for_timeout(300)
        if "confirmPassenger" not in page.url:
            if not is_logged_in(page):
                log("点击预订后要求重新登录，请扫码。")
                if ensure_login(page, cfg):
                    open_init(page)
            else:
                try:
                    msg = page.evaluate(
                        "() => [...document.querySelectorAll('.layui-layer-content, .ui-dialog-content, "
                        ".modal, .dialog, .layui-layer')].map(e => (e.innerText || '').trim())"
                        ".filter(Boolean).slice(0, 3).join(' | ')"
                    )
                except Exception:
                    msg = ""
                log("没有进入确认订单页。" + (f"页面提示：{str(msg)[:200]}" if msg else ""))
            return "retry", page

        page.wait_for_timeout(800)
        status = complete_confirm(page, cfg)
        return status, page
    except Exception as e:
        log(f"下单流程异常：{str(e).splitlines()[0][:160]}")
        return "retry", page


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="12306 抢票助手（Playwright 浏览器自动化）")
    parser.add_argument("--config", default="config.json", help="配置文件路径")
    parser.add_argument("--once", action="store_true", help="探测到第一张可买票就退出（不登录、不下单）")
    parser.add_argument("--headless", action="store_true", help="无头模式（正式抢票不建议）")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.headless:
        cfg["headless"] = True
    once = bool(args.once or cfg.get("dry_run"))

    # 预售期检查：预售期 15 天（含当天），即乘车日 - 14 天开售
    today = datetime.now(TZ).date()
    travel = datetime.strptime(cfg["date"], "%Y-%m-%d").date()
    delta = (travel - today).days
    if delta < 0:
        raise SystemExit(f"乘车日期 {travel} 已经过去。")
    if delta > 14:
        open_day = travel - timedelta(days=14)
        msg = (f"目标日期 {travel} 距今天 {delta} 天，尚未进入 15 天预售期（含当天），"
               f"预计 {open_day} 开售（以 12306 实际为准）。")
        if not cfg.get("start_time"):
            raise SystemExit(msg + " 请在开售当天、提前 10 分钟启动本脚本，并把 start_time 设为该站起售时间。")
        log(msg + " 将按 start_time 等待；如等待时间过长，建议开售当天再启动。")
    if not once and not cfg["passengers"]:
        raise SystemExit("正式抢票需要在 config.json 的 passengers 里填写乘车人姓名（与 12306 常用联系人一致）。")

    config_dir = Path(args.config).resolve().parent
    profile_dir = Path(cfg["profile_dir"])
    if not profile_dir.is_absolute():
        profile_dir = config_dir / profile_dir

    log(f"目标：{cfg['from_station']}({cfg['start_time'] or '立即开始'}) → {cfg['to_station']}，"
        f"日期 {cfg['date']}，席别 {'/'.join(cfg['seat_types'])}，"
        f"车次 {cfg['trains'] or cfg['train_prefixes'] or '不限'}")
    log("模式：" + ("只探测（不登录、不下单）" if once else "正式抢票（自动提交订单，需扫码登录）"))

    with sync_playwright() as p:
        channel = detect_browser_channel(cfg)
        launch_kwargs = dict(
            headless=bool(cfg["headless"]),
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            viewport={"width": 1440, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        try:
            if channel:
                ctx = p.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir), channel=channel, **launch_kwargs
                )
            else:
                ctx = p.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir), **launch_kwargs
                )
        except Exception as e:
            if not channel:
                raise
            log(f"启动本机 {channel} 失败（{str(e).splitlines()[0][:100]}），改用内置 Chromium。")
            channel = None
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir), **launch_kwargs
            )
        log(f"浏览器内核：{channel or 'Playwright Chromium'}（UA 由浏览器自身生成）")
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(10000)
        install_dialog_handler(page, cfg)
        success = False
        try:
            stations = load_stations(ctx, config_dir / "cache" / "station_name.js")
            codes = {}
            for key, name_key in (("from", "from_station"), ("to", "to_station")):
                name = cfg[name_key].strip()
                if name not in stations:
                    raise SystemExit(f"找不到车站“{name}”，请使用站名全称，例如 北京南、上海虹桥。")
                codes[key] = stations[name]
            for key, cfg_key in (("dep_codes", "departure_stations"), ("arr_codes", "arrival_stations")):
                resolved = []
                for name in cfg.get(cfg_key) or []:
                    if name not in stations:
                        raise SystemExit(f"找不到车站“{name}”（{cfg_key}），请使用站名全称。")
                    resolved.append(stations[name])
                codes[key] = resolved
            log(f"车站码：{cfg['from_station']}={codes['from']}，{cfg['to_station']}={codes['to']}")
            if cfg["departure_stations"] or cfg["arrival_stations"]:
                log(f"站名筛选：出发 {cfg['departure_stations'] or '不限'}，到达 {cfg['arrival_stations'] or '不限'}")

            try:
                ctx.request.get(INIT_URL, timeout=20000)  # 预热 cookie
            except Exception:
                pass

            if not once:
                if cfg["headless"]:
                    log("提示：--headless 下无法扫码/滑块，建议正式抢票使用有头浏览器。")
                if not ensure_login(page, cfg):
                    raise SystemExit("登录未完成，脚本退出。")
            open_init(page)

            offset = server_time_offset(ctx)
            wait_until_start(cfg, offset, page if not once else None)

            deadline = time.time() + float(cfg["max_duration_minutes"]) * 60
            attempts = 0
            last_status = 0.0
            consecutive_errors = 0

            while time.time() < deadline:
                attempts += 1
                try:
                    if "/otn/leftTicket/init" not in page.url:
                        open_init(page)
                    candidates, err = poll_once(page, cfg, codes)
                except Exception as e:
                    candidates, err = [], f"浏览器异常：{str(e).splitlines()[0][:120]}"

                if err:
                    consecutive_errors += 1
                    if consecutive_errors <= 3 or consecutive_errors % 20 == 0:
                        log(f"查询失败（第 {consecutive_errors} 次）：{str(err)[:160]}")
                    time.sleep(min(10.0, 1.0 * consecutive_errors))
                    continue
                consecutive_errors = 0

                if candidates:
                    cand = candidates[0]
                    log(f"发现可买：{cand['code']} {cand['depart']}→{cand['arrive']}，"
                        f"{cand['seat']} 余票 {cand['avail']}")
                    if once:
                        print("探测成功：当前有符合条件的目标余票（--once / dry_run 不下单）。")
                        success = True
                        break
                    status, page = try_book(ctx, page, cfg, codes, cand)
                    if status == "success":
                        success = True
                        break
                    time.sleep(0.5)
                    continue

                if time.time() - last_status >= 10:
                    log(f"第 {attempts} 次查询：暂无目标余票"
                        f"（间隔约 {cfg['interval_seconds']}±{cfg.get('interval_jitter_seconds', 0)} 秒）")
                    last_status = time.time()
                base = float(cfg["interval_seconds"])
                jitter = max(0.0, float(cfg.get("interval_jitter_seconds", 0) or 0))
                time.sleep(max(0.2, base + random.uniform(-jitter, jitter)))

            if success and not once:
                log("订单已提交成功，已进入支付页。请在浏览器里完成支付（时限以页面提示为准）。")
                beep()
                if not cfg["headless"]:
                    print("支付过程中若出现“是否使用学生优惠 / 是否分配残疾人座位”等提示，脚本会按默认选择自动处理。"
                          "支付完成后关闭浏览器窗口即可退出（终端按回车也可）。", flush=True)
                    handle_prompts(page, cfg)
                    hold_until = time.time() + 1800
                    while time.time() < hold_until:
                        try:
                            if page.is_closed():
                                break
                            handle_prompts(page, cfg)
                            if enter_pressed():
                                break
                            page.wait_for_timeout(600)
                        except Exception:
                            break
            elif not success:
                log("运行时间内没有抢到票。可增大 max_duration_minutes 后重试，或使用官方候补。")
            return 0 if success else 1
        finally:
            try:
                ctx.close()
            except Exception:
                pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断。")
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as exc:  # 最外层兜底，打印易读的错误
        print(f"运行异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
