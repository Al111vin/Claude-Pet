"""Claude 桌宠「克劳德」(英文界面叫 Claude) —— 住在桌面上的 Claude

运行:  pyw desktop_pet.py            (需要 Python 3 和 Pillow; Mac 上是 python3 desktop_pet.py, 底层见 pet_macos.py)
操作:  单击 = 挥手打招呼      双击 = 跳一跳        拖动 = 拎起来(松手会掉下去)
      滚轮 = 调大小          右键 = 菜单          鼠标靠近时她会看着你
界面:  详细面板、头顶卡片和工具条平时收着, 鼠标放到她身上才出来(右键菜单“自动隐藏界面”可以关掉)。
隐藏:  右键菜单“隐藏到托盘”后只留右下角的托盘图标: 单击图标 = 显示/隐藏, 右键图标 = 小菜单;
      再打开一次程序也会让她出来。Mac 上是菜单栏右上角的图标, 点开是同样的小菜单。
形象:  默认用 claude_art.py 里用代码画的 Q 版形象;
      也可以把 Codex 格式的宠物图集(8 列 x 11 行)存成 pet/atlas.png 来替换。
联动:  Claude Code 的钩子会写 ~/.claude/pet_status.json(工作状态) 和 pet_tasks.json(任务进度),
      她会跟着切换动作, 右键菜单里能看到任务完成度。
菜单:  还能新建 Code 会话 / 新建聊天 / 打开 Claude / 查看套餐用量(用 claude:// 链接打开桌面版)。
"""
import base64
import bisect
import ctypes
import glob
import io
import json
import math
import os
import plistlib
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from collections import OrderedDict
from datetime import datetime
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import claude_art as art

WINDOWS, MACOS = sys.platform == "win32", sys.platform == "darwin"
if WINDOWS:
    import ctypes.wintypes as wt
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
pet_macos, MAC_IMPORT_ERROR = None, None
if MACOS:
    try:
        import pet_macos            # Mac 的透明窗口、菜单栏图标(用 ctypes 调系统接口)
    except Exception as _e:         # 万一加载不了: 退回 Tk 自己的透明窗口, 没有菜单栏图标
        MAC_IMPORT_ERROR = repr(_e)

VERSION = "1.0.0"
HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = bool(getattr(sys, "frozen", False))            # 打包运行(见 ClaudePet.spec)
APP_DIR = os.path.dirname(sys.executable) if FROZEN else HERE           # exe 所在文件夹 / Mac 是 .app/Contents/MacOS
ASSET_DIR = getattr(sys, "_MEIPASS", HERE)                              # 图集这些素材: 打包版在包里
BUNDLE_ID = "io.github.al111vin.claudepet"                              # Mac 的程序标识, 也是登录启动项的名字
APP_BUNDLE = os.path.normpath(os.path.join(APP_DIR, "..", "..")) if (FROZEN and MACOS) else None   # Claude Pet.app
# 设置、读数、错误日志: 源码版放在仓库文件夹里; 打包版放 %APPDATA%\Claude Pet,
# Mac 是 ~/Library/Application Support/Claude Pet (程序本身可能在只读或会被删的地方)
DATA_DIR = HERE
if FROZEN:
    DATA_DIR = (os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Claude Pet") if MACOS
                else os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Claude Pet"))
    os.makedirs(DATA_DIR, exist_ok=True)
TICK_MS = 40
CHAR_HEIGHT = 220                      # “中”号时人物高度(像素, 100% 屏幕缩放下)
SIZE_PRESETS = [("size_s", 0.7), ("size_m", 1.0), ("size_l", 1.35), ("size_xl", 1.7)]   # (文字键, 倍数)
SCALE_MIN, SCALE_MAX = 0.5, 2.2
SETTINGS_FILE = os.path.join(DATA_DIR, "pet_settings.json")
ATLAS_FILE = os.path.join(ASSET_DIR, "pet", "atlas.png")
STATUS_FILE = os.path.join(os.path.expanduser("~"), ".claude", "pet_status.json")
TASK_FILE = os.path.join(os.path.expanduser("~"), ".claude", "pet_tasks.json")
CLAUDE_APP_ID = "Claude_pzs8sxrjxfjjc!Claude"            # 桌面版 Claude 的应用编号(用来唤到前台)
MAC_CLAUDE_BUNDLE = "com.anthropic.claudefordesktop"     # Mac 上桌面版 Claude 的 bundle id
USAGE_URL = "https://claude.ai/settings/usage"
TASK_FRESH_SECS = 3 * 3600                               # Claude 一直在忙的任务, 最多也只显示到 3 小时没更新
TASK_DONE_SECS = 60                                      # 全部做完后“全部完成”只亮 1 分钟, 然后卡片和面板里都收起
TASK_IDLE_SECS = 20 * 60                                 # 没做完但 20 分钟没动静(Claude 也没在忙它)也收起
HOVER_SHOW_SECS = 0.2                                    # 自动隐藏界面时: 鼠标在她身上停这么久才叫出界面(划过去不闪)
HOVER_HIDE_SECS = 0.8                                    # 鼠标离开界面这么久后收起
PROJECTS_DIR = os.path.join(os.path.expanduser("~"), ".claude", "projects")   # Claude Code 对话记录
USAGE_WINDOW = 7 * 86400                                 # 本地用量统计最近 7 天
CALIB_FILE = os.path.join(DATA_DIR, "usage_calibration.json")   # 真实额度读数(用来推算额度大小)
WINDOW_LEN = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}
LOG_FILE = os.path.join(DATA_DIR, "pet_error.log")
WATER_EVERY = 45 * 60
STAND_EVERY = 60 * 60
CACHE_BYTES = 160 * 1024 * 1024

# Claude 风格配色: 暖米白底 + 陶土橙点缀
C_BG, C_HOVER, C_LINE = "#FAF9F5", "#F0EEE6", "#DDD8CB"
C_TEXT, C_MUTED = "#3D3929", "#8A8578"
C_ACCENT, C_ACCENT_DARK, C_OFF = "#D97757", "#B85C3C", "#D6D1C4"
FONT = ("Microsoft YaHei UI", 10)
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
FONT_SMALL = ("Microsoft YaHei UI", 8)
if MACOS:                              # Mac 上 Tk 的字号按点算(1 点 ≈ Windows 100% 缩放下 1 像素), 系统菜单用 13 点
    FONT, FONT_BOLD, FONT_SMALL = ("PingFang SC", 13), ("PingFang SC", 13, "bold"), ("PingFang SC", 11)

# ======================= 界面文字(中文 / English, 右键菜单里切换) =======================
LANGS = [("zh", "中文"), ("en", "English")]
LANG = "zh"
TEXT = {
    "zh": {
        "pet_name": "克劳德",
        "click_lines": ["嗨，我是克劳德~", "有什么需要我帮忙的吗？", "今天也辛苦啦", "嗯？怎么啦？",
                        "写代码累了就歇一会儿吧", "我会认真想一想的", "你的代码一定能跑通！", "摸摸头~"],
        "idle_lines": ["今天想做点什么呢…", "我在呢", "嗯……让我想想", "看会儿书好了", "陪着你哦"],
        "wake_lines": ["唔…被你吵醒了", "再睡五分钟嘛…", "我醒啦！"],
        "greet_morning": "早上好！今天也一起加油~", "greet_noon": "中午啦，记得吃饭~",
        "greet_afternoon": "下午好，我来陪你啦", "greet_evening": "晚上好~", "greet_night": "这么晚了，早点休息哦",
        "st_work": "我在努力干活…", "st_wait": "需要你确认一下~", "st_input": "轮到你啦~",
        "st_done": "做完啦！来检查一下吧", "st_fail": "出错了…",
        "hdr_work": "工作中", "hdr_wait": "等你确认", "hdr_review": "待审阅", "hdr_fail": "出错了", "hdr_done": "完成",
        "card_wait": "需要你确认一下", "card_fail": "出错了，去看看吧", "card_working": "正在工作…",
        "card_all_done": "全部完成 · 共 {n} 步", "card_in_progress": "进行中", "task_default": "当前任务",
        "task_all_done": "任务全部完成啦！（{d}/{t}）", "task_step": "又完成一步~（{d}/{t}）",
        "win_5h": "5 小时", "win_week": "每周",
        "resets": "{t} 重置", "starts_on_use": "开始用了才计时", "left_pct": "剩 {p}%",
        "today_tokens": "今天 Claude Code：{n} tokens", "counting": "正在统计用量…",
        "btn_chat": "新建聊天", "btn_open": "打开 Claude", "btn_usage": "用量页",
        "quota_low": "5 小时额度只剩 {p}% 左右了，悠着点~", "quota_almost": "额度快用完啦，只剩 {p}% 了",
        "chat_quota": "5 小时额度还剩大约 {p}% 哦", "chat_today": "今天已经用了 {n} tokens 啦",
        "chat_time": "现在是 {t} 哦",
        "open_fail": "打不开…Claude 桌面版装好了吗？", "open_session": "去新建一个会话~",
        "open_chat": "开个新聊天~", "open_usage": "用量页面打开啦",
        "slept": "睡饱啦~", "dizzy": "晕…晕乎乎的…", "landed": "稳稳落地！", "water": "该喝口水啦！",
        "stand": "坐好久了，起来活动一下吧", "whoa": "哇啊——", "hup": "嘿咻！", "night": "晚安~", "bye": "拜拜~",
        "m_play": "互动", "m_talk": "说话", "m_wave": "挥手", "m_jump": "跳一跳",
        "m_wake": "叫醒", "m_sleep": "睡一会儿", "m_size": "大小",
        "size_s": "小", "size_m": "中", "size_l": "大", "size_xl": "特大",
        "m_card": "头顶任务卡片", "m_follow": "眼睛跟着鼠标", "m_wander": "到处走动", "m_remind": "喝水 / 休息提醒",
        "m_lang": "语言", "m_quit": "退出", "m_footer": "鼠标移到她身上会出现工具条",
        "lang_set": "好哒，说中文~",
        "m_hide": "隐藏到托盘", "back": "我回来啦~", "m_autohide": "自动隐藏界面",
        "tray_name": "克劳德", "tray_show": "显示克劳德", "tray_hide": "隐藏克劳德", "hdr_input": "轮到你",
        "tray_left": "5 小时额度剩 {p}%", "tray_click_show": "单击显示", "tray_click_hide": "单击隐藏",
        "m_connect": "连接 Claude Code", "m_autostart": "开机自启",
        "hooks_on": "连好啦！新开一个 Claude Code 会话就能联动~", "hooks_off": "已经和 Claude Code 断开了",
        "hooks_err_json": "settings.json 格式不对，我没敢动它", "hooks_err_hook": "找不到钩子程序…",
        "hooks_err_io": "写不进 settings.json…",
        "autostart_on": "好哒，开机我就来陪你~", "autostart_off": "开机就不自己出来啦", "autostart_fail": "开机自启没设置成…",
        "move_first": "先把我拖进“应用程序”文件夹，再打开这个开关吧~",
    },
    "en": {
        "pet_name": "Claude",
        "click_lines": ["Hi, I'm Claude~", "Anything I can help with?", "Thanks for working so hard today",
                        "Hm? What's up?", "Tired of coding? Take a little break", "Let me think it through",
                        "Your code is going to run, I just know it!", "Head pat~"],
        "idle_lines": ["What shall we make today…", "I'm right here", "Hmm… let me think", "Maybe I'll read a bit",
                       "Keeping you company~"],
        "wake_lines": ["Mm… you woke me up", "Five more minutes…", "I'm up!"],
        "greet_morning": "Good morning! Let's make today great~", "greet_noon": "It's noon — don't forget lunch~",
        "greet_afternoon": "Good afternoon, I'm here with you", "greet_evening": "Good evening~",
        "greet_night": "It's getting late — rest soon, OK?",
        "st_work": "Working hard on it…", "st_wait": "I need your OK on something~", "st_input": "Your turn~",
        "st_done": "All done! Come take a look", "st_fail": "Something went wrong…",
        "hdr_work": "Working", "hdr_wait": "Needs you", "hdr_review": "To review", "hdr_fail": "Error",
        "hdr_done": "Done",
        "card_wait": "Needs your confirmation", "card_fail": "Something went wrong — take a look",
        "card_working": "Working…", "card_all_done": "All done · {n} steps", "card_in_progress": "In progress",
        "task_default": "Current task",
        "task_all_done": "All tasks done! ({d}/{t})", "task_step": "Another step done~ ({d}/{t})",
        "win_5h": "5-hour", "win_week": "Weekly",
        "resets": "resets {t}", "starts_on_use": "starts on first use", "left_pct": "{p}% left",
        "today_tokens": "Claude Code today: {n} tokens", "counting": "Counting usage…",
        "btn_chat": "New chat", "btn_open": "Open Claude", "btn_usage": "Usage",
        "quota_low": "Only about {p}% of the 5-hour limit left — pace yourself~",
        "quota_almost": "Almost out — only {p}% left",
        "chat_quota": "About {p}% of the 5-hour limit left", "chat_today": "{n} tokens used today",
        "chat_time": "It's {t} now",
        "open_fail": "Couldn't open it… is the Claude app installed?", "open_session": "Starting a new session~",
        "open_chat": "Opening a new chat~", "open_usage": "Usage page is open",
        "slept": "What a nice nap~", "dizzy": "So… dizzy…", "landed": "Stuck the landing!",
        "water": "Time for a sip of water!", "stand": "You've been sitting a while — get up and stretch",
        "whoa": "Whoaaa—", "hup": "Hup!", "night": "Good night~", "bye": "Bye~",
        "m_play": "Play", "m_talk": "Talk", "m_wave": "Wave", "m_jump": "Jump",
        "m_wake": "Wake up", "m_sleep": "Take a nap", "m_size": "Size",
        "size_s": "S", "size_m": "M", "size_l": "L", "size_xl": "XL",
        "m_card": "Task card", "m_follow": "Eyes follow the mouse", "m_wander": "Walk around",
        "m_remind": "Water & break reminders",
        "m_lang": "Language", "m_quit": "Quit", "m_footer": "Hover over her to show the toolbar",
        "lang_set": "Okay, English it is~",
        "m_hide": "Hide to tray", "back": "I'm back~", "m_autohide": "Auto-hide UI",
        "tray_name": "Claude", "tray_show": "Show Claude", "tray_hide": "Hide Claude", "hdr_input": "Your turn",
        "tray_left": "{p}% of 5-hour limit left", "tray_click_show": "Click to show",
        "tray_click_hide": "Click to hide",
        "m_connect": "Connect to Claude Code", "m_autostart": "Start with Windows",
        "hooks_on": "Connected! Start a new Claude Code session to link up~",
        "hooks_off": "Disconnected from Claude Code",
        "hooks_err_json": "settings.json isn't valid JSON, so I left it alone",
        "hooks_err_hook": "Can't find the hook program…", "hooks_err_io": "Couldn't write settings.json…",
        "autostart_on": "Okay, I'll start with Windows~", "autostart_off": "I won't start with Windows anymore",
        "autostart_fail": "Couldn't change the startup setting…",
        "move_first": "Move me to the Applications folder first, then turn this on~",
    },
}
if MACOS:       # Mac 上的叫法: 开机自启 → 登录时打开, 托盘 → 菜单栏
    TEXT["zh"].update({"m_autostart": "登录时打开", "m_hide": "隐藏到菜单栏"})
    TEXT["en"].update({"m_autostart": "Open at Login", "autostart_on": "Okay, I'll open when you log in~",
                       "autostart_off": "I won't open at login anymore", "m_hide": "Hide to menu bar"})
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def tr(key, **kw):
    """当前语言的文字(缺的按中文); 带参数时套进 {占位符}。"""
    s = TEXT.get(LANG, TEXT["zh"]).get(key, TEXT["zh"].get(key, key))
    return s.format(**kw) if kw and isinstance(s, str) else s


def set_lang(code):
    global LANG
    LANG = code if code in TEXT else "zh"


def system_lang():
    """还没存过语言(第一次打开)时用: Windows 显示语言是中文(简体、繁体都算)就用中文, 其他都用英文。
    Mac 看系统的首选语言(“语言与地区”里排第一的)。"""
    if MACOS:
        try:
            return "zh" if pet_macos and pet_macos.preferred_language().lower().startswith("zh") else "en"
        except Exception:
            return "en"
    try:
        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except Exception:
        return "en"
    return "zh" if langid & 0x3FF == 0x04 else "en"   # 低 10 位是主语言, 0x04 = 中文


def fmt_reset(ts, weekly):
    """额度重置时间: 5 小时窗口显示几点, 每周窗口显示日期。"""
    dt = datetime.fromtimestamp(round(ts / 60) * 60)
    if not weekly:
        t = f"{dt:%H:%M}"
    else:
        t = f"{MONTHS[dt.month - 1]} {dt.day}" if LANG == "en" else f"{dt:%m/%d}"
    return tr("resets", t=t)


# 一次性动作: 播几遍
ONE_SHOT = {"wave": 2, "jump": 1, "eat": 2, "dizzy": 3}
# Claude Code 状态 -> (动作, 气泡文字键, 持续秒数; None = 一直保持到状态改变)
STATUS_MAP = {
    "running": ("work", "st_work", None), "working": ("work", "st_work", None),
    "thinking": ("work", None, None),
    "waiting": ("wait", "st_wait", None), "permission": ("wait", "st_wait", None),
    "input": ("input", "st_input", 20),
    "done": ("celebrate", "st_done", 25), "stop": ("celebrate", "st_done", 25),
    "review": ("review", None, 25),
    "failed": ("fail", "st_fail", 12), "error": ("fail", "st_fail", 12),
}
# Claude 做完了 / 轮到你: 不用特别的动作, 跟平时一样安安静静站着看你(看书、等待那两行图集帧会抖)
CALM_STATUS = {"review", "input"}


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def log_error(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:
        pass


if pet_macos:
    pet_macos.LOG = lambda msg: log_error(msg)       # 菜单栏回调里出的错(按名字找, 测试里改了 log_error 也跟着走)


def open_target(*args):
    """打开链接 / 程序。Windows 用 startfile; Mac 用 open 命令(参数照传, 比如 "-b", bundle id), 打不开就报错。"""
    if WINDOWS:
        os.startfile(args[0])
        return
    r = subprocess.run(["open" if MACOS else "xdg-open", *args], capture_output=True, text=True, timeout=10)
    if r.returncode:
        raise OSError(f"exit {r.returncode}: {(r.stderr or '').strip()[:200]}")


def greeting():
    h = datetime.now().hour
    if 5 <= h < 11:
        return tr("greet_morning")
    if 11 <= h < 14:
        return tr("greet_noon")
    if 14 <= h < 18:
        return tr("greet_afternoon")
    if 18 <= h < 23:
        return tr("greet_evening")
    return tr("greet_night")


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(d):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


# ======================= Windows 底层: 逐像素透明窗口(Mac 的在 pet_macos.py) =======================
if WINDOWS:
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]


def _setup_prototypes():
    user32.GetParent.restype = wt.HWND
    user32.GetParent.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    user32.GetDC.argtypes = [wt.HWND]
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateDIBSection.restype = wt.HBITMAP
    gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wt.HANDLE, wt.DWORD]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wt.HDC]
    user32.UpdateLayeredWindow.restype = wt.BOOL
    user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                           wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF,
                                           ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
    for name in ("GetWindowLongPtrW", "GetWindowLongW"):
        if hasattr(user32, name):
            fn = getattr(user32, name)
            fn.restype = ctypes.c_ssize_t
            fn.argtypes = [wt.HWND, ctypes.c_int]
            break
    for name in ("SetWindowLongPtrW", "SetWindowLongW"):
        if hasattr(user32, name):
            fn = getattr(user32, name)
            fn.restype = ctypes.c_ssize_t
            fn.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
            break


def toplevel_hwnd(widget):
    return user32.GetParent(widget.winfo_id())


class LayeredWindow:
    """用 UpdateLayeredWindow 显示带透明通道的图片: 边缘平滑, 透明处点击穿透。"""

    def __init__(self, root):
        _setup_prototypes()
        self.hwnd = toplevel_hwnd(root)
        get = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
        put = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
        ex = get(self.hwnd, -20)
        put(self.hwnd, -20, ex | 0x00080000 | 0x00000080)     # WS_EX_LAYERED | WS_EX_TOOLWINDOW

    def show(self, img, x, y):
        w, h = img.size
        r, g, b, a = img.convert("RGBa").split()
        data = Image.merge("RGBA", (b, g, r, a)).tobytes()
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bmi = BITMAPINFOHEADER(40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(screen, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        ok = False
        if hbmp and bits:
            ctypes.memmove(bits, data, len(data))
            old = gdi32.SelectObject(mem, hbmp)
            blend = BLENDFUNCTION(0, 0, 255, 1)
            ok = bool(user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wt.POINT(int(x), int(y))),
                                                 ctypes.byref(wt.SIZE(w, h)), mem,
                                                 ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), 2))
            gdi32.SelectObject(mem, old)
            gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)
        return ok


def round_corners(win):
    """Windows 11 原生圆角 + 细边框(其他系统上静默跳过)。"""
    try:
        hwnd = toplevel_hwnd(win)
        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wt.HWND(hwnd), 33, ctypes.byref(pref), 4)
        r, g, b = rgb(C_LINE)
        color = ctypes.c_uint(r | (g << 8) | (b << 16))
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(wt.HWND(hwnd), 34, ctypes.byref(color), 4) == 0
    except Exception:
        return False


def work_area(root):
    """能站的屏幕范围(去掉任务栏; Mac 去掉菜单栏和程序坞): (左, 上, 右, 下), Windows 是像素, Mac 是点。"""
    if MACOS:
        info = None
        try:
            info = pet_macos.screen_info() if pet_macos else None
        except Exception as e:
            log_error(f"screen info: {e!r}")
        return info[0] if info else (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    try:
        r = wt.RECT()
        ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom
    except Exception:
        return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


# ======================= 托盘图标: 藏起来以后从右下角叫她回来 =======================
WM_APP = 0x8000
WM_TRAY, WM_TRAY_SHOW, WM_TRAY_TIP, WM_TRAY_STOP = WM_APP + 1, WM_APP + 2, WM_APP + 3, WM_APP + 4
TRAY_CLASS = "ClaudeDesktopPetTray"          # 再打开一次程序时, 新进程靠这个窗口类名找到正在跑的她
LRESULT = ctypes.c_ssize_t
if WINDOWS:
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                    ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                    ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                    ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                    ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                    ("guidItem", GUID), ("hBalloonIcon", wt.HICON)]


def _tray_prototypes():
    """64 位下句柄和消息参数必须声明类型, 不然会被截成 32 位。"""
    sigs = [
        (user32, "RegisterClassExW", wt.ATOM, [ctypes.POINTER(WNDCLASSEXW)]),
        (user32, "UnregisterClassW", wt.BOOL, [wt.LPCWSTR, wt.HINSTANCE]),
        (user32, "CreateWindowExW", wt.HWND, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                              ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]),
        (user32, "DefWindowProcW", LRESULT, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]),
        (user32, "GetMessageW", wt.BOOL, [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]),
        (user32, "TranslateMessage", wt.BOOL, [ctypes.POINTER(wt.MSG)]),
        (user32, "DispatchMessageW", LRESULT, [ctypes.POINTER(wt.MSG)]),
        (user32, "PostMessageW", wt.BOOL, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]),
        (user32, "DestroyWindow", wt.BOOL, [wt.HWND]),
        (user32, "PostQuitMessage", None, [ctypes.c_int]),
        (user32, "RegisterWindowMessageW", wt.UINT, [wt.LPCWSTR]),
        (user32, "LoadImageW", wt.HANDLE, [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]),
        (user32, "LoadIconW", wt.HICON, [wt.HINSTANCE, ctypes.c_void_p]),
        (user32, "DestroyIcon", wt.BOOL, [wt.HICON]),
        (user32, "CreatePopupMenu", wt.HMENU, []),
        (user32, "AppendMenuW", wt.BOOL, [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]),
        (user32, "TrackPopupMenu", ctypes.c_int, [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                                  wt.HWND, ctypes.c_void_p]),
        (user32, "DestroyMenu", wt.BOOL, [wt.HMENU]),
        (user32, "SetForegroundWindow", wt.BOOL, [wt.HWND]),
        (user32, "GetCursorPos", wt.BOOL, [ctypes.POINTER(wt.POINT)]),
        (user32, "FindWindowW", wt.HWND, [wt.LPCWSTR, wt.LPCWSTR]),
        (user32, "SetTimer", ctypes.c_size_t, [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]),
        (user32, "KillTimer", wt.BOOL, [wt.HWND, ctypes.c_size_t]),
        (user32, "GetSystemMetrics", ctypes.c_int, [ctypes.c_int]),
        (shell32, "Shell_NotifyIconW", wt.BOOL, [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]),
        (kernel32, "GetModuleHandleW", wt.HMODULE, [wt.LPCWSTR]),
    ]
    for dll, name, res, args in sigs:
        fn = getattr(dll, name)
        fn.restype, fn.argtypes = res, args


def make_tray_icon(provider, path=None, sizes=None):
    """托盘图标: 从 idle 第一帧截出她的脸, 裁成圆形, 存成多尺寸 .ico(默认放在临时文件夹)。返回路径。
    Mac 的菜单栏图标存成 36 像素的 .png(显示成 18 点, Retina 两倍)。
    打包时也用它做程序图标(见 ClaudePet.spec: .ico 尺寸到 256; Mac 的 .icns 是 1024, 四周留白)。"""
    ext = os.path.splitext(path)[1].lower() if path else (".png" if MACOS else ".ico")
    sizes = sizes or {".png": (36,), ".icns": (1024,)}.get(ext, (64, 48, 40, 32, 24, 20, 16))
    img = provider.frame("idle", 0, None, False, False, max(480, min(max(sizes), 256) * 4))
    a = img.getchannel("A")
    x0, y0, x1, y1 = a.getbbox() or (0, 0, img.width, img.height)
    h = y1 - y0
    head = a.crop((0, y0, img.width, y0 + round(h * 0.35))).getbbox()      # 头部的左右范围
    cx = (head[0] + head[2]) / 2 if head else img.width / 2
    side = round(h * 0.33)
    left, top = round(cx - side / 2), y0 + round(h * 0.05)
    face = img.crop((left, top, left + side, top + side))
    icons = []
    for s in sizes:
        ic = face.convert("RGBa").resize((s, s), Image.LANCZOS).convert("RGBA")
        if s <= 24:
            ic = ic.filter(ImageFilter.UnsharpMask(radius=0.6, percent=60, threshold=1))   # 小图稍微锐化
        mask = Image.new("L", (s * 4, s * 4), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, s * 4 - 1, s * 4 - 1), fill=255)
        ic.putalpha(Image.composite(ic.getchannel("A"), Image.new("L", (s, s), 0), mask.resize((s, s), Image.LANCZOS)))
        icons.append(ic)
    path = path or os.path.join(tempfile.gettempdir(), "claude_pet_tray" + ext)
    if ext == ".ico":
        icons[0].save(path, format="ICO", sizes=[im.size for im in icons], append_images=icons[1:],
                      bitmap_format="bmp")
    elif ext == ".icns":                           # Mac 程序图标: 圆脸四周留白, 和别的程序图标一样大
        s = icons[0].width
        pad = round(s * 0.1)
        big = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        big.alpha_composite(_smooth(icons[0], (s - 2 * pad, s - 2 * pad)), (pad, pad))
        big.save(path, format="ICNS")
    else:
        icons[0].save(path, format="PNG")
    return path


class TrayIcon:
    """右下角通知区域的图标: 单击 = 显示/隐藏, 双击 = 显示, 右键 = 小菜单(显示或隐藏 / 退出)。
    跑在自己的线程里(有自己的消息循环); 事件放进 self.events, 由桌宠主循环取出来处理。"""

    def __init__(self, icon_path, menu_items):
        self.icon_path, self.menu_items = icon_path, menu_items     # menu_items() -> [(事件, 文字) 或 None]
        self.events = queue.SimpleQueue()
        self.tip = tr("tray_name")
        self.hwnd = self.hicon = None
        self.own_icon = self.added = self.skip_up = False
        self.retries, self.taskbar_created = 0, None
        self._ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self.thread.start()
        self._ready.wait(3)

    def _run(self):
        hinst = None
        try:
            _tray_prototypes()
            hinst = kernel32.GetModuleHandleW(None)
            self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
            self._proc = WNDPROC(self._wndproc)                    # 留着引用, 不然回调会被回收
            wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), style=0x0008, lpfnWndProc=self._proc,
                             hInstance=hinst, lpszClassName=TRAY_CLASS)            # CS_DBLCLKS
            user32.RegisterClassExW(ctypes.byref(wc))
            self.hwnd = user32.CreateWindowExW(0, TRAY_CLASS, "Claude Pet", 0, 0, 0, 0, 0, None, None, hinst, None)
            if self.icon_path:
                s = user32.GetSystemMetrics(49)                    # SM_CXSMICON: 托盘图标大小(已按屏幕缩放)
                self.hicon = user32.LoadImageW(None, self.icon_path, 1, s, s, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
                self.own_icon = bool(self.hicon)
            if not self.hicon:
                self.hicon = user32.LoadIconW(None, 32512)         # 退而求其次: 系统默认程序图标
            if self.hwnd:
                self._add()
        except Exception as e:
            log_error(f"tray: {e!r}")
        finally:
            self._ready.set()
        if not self.hwnd:
            return
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnregisterClassW(TRAY_CLASS, hinst)

    def _notify(self, op):
        nid = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1)
        if op != 2:                                                # NIM_DELETE 只要窗口和编号
            nid.uFlags = 0x1 | 0x2 | 0x4                           # NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = self.hicon
            tip = self.tip
            while len(tip.encode("utf-16-le")) > 254:              # 最多 127 个 UTF-16 字符(留一个给结尾的 0)
                tip = tip[:-1]
            nid.szTip = tip
        return shell32.Shell_NotifyIconW(op, ctypes.byref(nid))

    def _add(self):
        """加图标(已经在就更新); 开机时任务栏可能还没准备好, 失败就每 2 秒再试, 最多一分钟。"""
        self.added = bool(self._notify(0)) or bool(self._notify(1))   # NIM_ADD, 不行再 NIM_MODIFY
        if not self.added and self.retries < 30:
            self.retries += 1
            user32.SetTimer(self.hwnd, 1, 2000, None)

    def _menu(self):
        items = self.menu_items()
        hmenu = user32.CreatePopupMenu()
        for i, it in enumerate(items, 1):
            if it is None:
                user32.AppendMenuW(hmenu, 0x0800, 0, None)         # MF_SEPARATOR
            else:
                user32.AppendMenuW(hmenu, 0, i, it[1])             # MF_STRING, 编号 = 第几项
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)                      # 不先这样, 点别处时菜单不会自己消失
        cmd = user32.TrackPopupMenu(hmenu, 0x0100 | 0x0080 | 0x0020 | 0x0002, pt.x, pt.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, 0, 0, 0)                    # WM_NULL
        user32.DestroyMenu(hmenu)
        if 0 < cmd <= len(items) and items[cmd - 1]:
            self.events.put(items[cmd - 1][0])

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_TRAY:
                ev = lp & 0xFFFF
                if ev == 0x0202:                                   # WM_LBUTTONUP: 单击 = 显示/隐藏
                    if self.skip_up:
                        self.skip_up = False                       # 双击的第二下松开, 不再切换
                    else:
                        self.events.put("toggle")
                elif ev == 0x0203:                                 # WM_LBUTTONDBLCLK: 双击总是显示
                    self.skip_up = True
                    self.events.put("show")
                elif ev == 0x0205:                                 # WM_RBUTTONUP: 右键菜单
                    self._menu()
                return 0
            if msg == WM_TRAY_SHOW:                                # 又打开了一次程序
                self.events.put("show")
                return 0
            if msg == WM_TRAY_TIP:
                if self.added:
                    self._notify(1)                                # NIM_MODIFY
                return 0
            if msg == WM_TRAY_STOP:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == 0x0113:                                      # WM_TIMER: 再试一次加图标
                user32.KillTimer(hwnd, 1)
                self._add()
                return 0
            if msg == 0x0010:                                      # WM_CLOSE(比如 taskkill): 正常退出
                self.events.put("quit")
                return 0
            if msg == 0x0002:                                      # WM_DESTROY: 拿掉图标, 结束消息循环
                self._notify(2)
                if self.own_icon:
                    user32.DestroyIcon(self.hicon)
                user32.PostQuitMessage(0)
                return 0
            if self.taskbar_created and msg == self.taskbar_created:   # 资源管理器重启了, 图标要重新加
                self.retries = 0
                self._add()
                return 0
        except Exception as e:
            log_error(f"tray proc: {e!r}")
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def set_tip(self, text):
        if text != self.tip:
            self.tip = text
            if self.hwnd:
                user32.PostMessageW(self.hwnd, WM_TRAY_TIP, 0, 0)

    def stop(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_TRAY_STOP, 0, 0)
            self.thread.join(2)


LOCK_FILE = os.path.join(os.path.expanduser("~"), "Library", "Caches", "claude-pet.lock")   # Mac: 只开一只(见 already_running)


def show_running_pet():
    """已经开着一只了(也许藏在托盘里): 叫她出来。Mac 上给锁文件里记的那个进程发 SIGUSR1。"""
    try:
        if MACOS:
            with open(LOCK_FILE, encoding="utf-8") as f:
                os.kill(int(f.read().strip()), signal.SIGUSR1)
            return
        _tray_prototypes()
        hwnd = user32.FindWindowW(TRAY_CLASS, None)
        if hwnd:
            user32.PostMessageW(hwnd, WM_TRAY_SHOW, 0, 0)
    except Exception:
        pass


class NoTray:
    """没有托盘 / 菜单栏图标时的替身(Mac 上建不了图标时用): 没有图标, 右键菜单里也就不放“隐藏”。"""

    def __init__(self, *a, **k):
        self.hwnd, self.events = None, queue.SimpleQueue()

    def set_tip(self, text):
        pass

    def stop(self):
        pass


# ======================= 形象来源 =======================
class VectorArt:
    """claude_art.py 里用代码画的形象。"""

    def __init__(self):
        self.actions = {k: (v[0], v[1]) for k, v in art.ACTIONS.items()}

    def canvas(self, char_px):
        return art.canvas_size(char_px)

    def head_top(self, char_px):
        return round((art.FY - 294) * char_px / art.CHAR_H)

    def feet_margin(self, char_px):
        return round((art.CH - art.FY) * char_px / art.CHAR_H)

    def frame(self, action, i, look, blink, mirror, char_px):
        return art.render(art.make_pose(action, i, look, blink), char_px, mirror)


CODEX_ROWS = [("idle", 6), ("run", 8), ("run_left", 8), ("wave", 4), ("jump", 5), ("fail", 8),
              ("wait", 6), ("work", 6), ("review", 6), ("look_a", 8), ("look_b", 8)]


def chroma_key(im):
    """绿幕 -> 透明(全用 Pillow 的通道运算, 大图也很快), 顺便去掉边缘的绿色溢色。"""
    from PIL import ImageChops
    r, g, b = im.convert("RGB").split()
    m = ImageChops.lighter(r, b)                                   # max(r, b)
    is_green = ImageChops.multiply(g.point(lambda v: 255 if v > 100 else 0),
                                   ImageChops.subtract(g, m).point(lambda v: 255 if v > 60 else 0))
    g2 = ImageChops.darker(g, m.point(lambda v: min(255, v + 10)))
    return Image.merge("RGBA", (r, g2, b, ImageChops.invert(is_green)))


class AtlasArt:
    """Codex 格式的宠物图集: 8 列 x 11 行, 行顺序见 CODEX_ROWS。"""
    ALIAS = {"drag": ("jump", [2]), "fall": ("jump", [3]), "sleep": ("idle", [3]),
             "eat": ("jump", None), "dizzy": ("fail", None)}
    MS = {"idle": 180, "run": 95, "run_left": 95, "wave": 150, "jump": 110, "fail": 170,
          "wait": 260, "work": 130, "review": 300}
    # 待机那 6 帧是分开画的, 相邻两帧轮廓差 6~9%(头发、裙摆的线条每帧都不一样), 轮着播就是一直在抖。
    # 所以待机只用一张: 眼睛跟着鼠标时用看向那 16 帧(同一张画, 只有眼睛和头在转), 不跟时用 idle 第 0 帧。
    steady_idle = True
    # atlas.json 里的状态名 -> 程序里的动作名
    NAME_MAP = {"idle": "idle", "running-right": "run", "running-left": "run_left", "waving": "wave",
                "jumping": "jump", "failed": "fail", "waiting": "wait", "running": "work", "review": "review"}

    def __init__(self, path):
        im = Image.open(path).convert("RGBA")
        if im.getchannel("A").getextrema()[0] == 255:
            im = chroma_key(im.convert("RGB"))
        cols, rows = 8, len(CODEX_ROWS)
        self.MS = dict(self.MS)
        meta_path = os.path.splitext(path)[0] + ".json"
        if os.path.exists(meta_path):           # 同名 .json: 帧时长、行列数
            try:
                with open(meta_path, encoding="utf-8") as f:
                    meta = json.load(f)
                cols = int(meta.get("columns", cols))
                for s in meta.get("states", []):
                    name = self.NAME_MAP.get(s.get("state"))
                    if name and s.get("frame_duration_ms"):
                        self.MS[name] = int(s["frame_duration_ms"])
            except Exception as e:
                log_error(f"atlas json: {e!r}")
        cw, chh = im.width // cols, im.height // rows
        self.cells = {}
        for r, (name, n) in enumerate(CODEX_ROWS):
            self.cells[name] = [im.crop((c * cw, r * chh, (c + 1) * cw, (r + 1) * chh)) for c in range(n)]
        self.look = self.cells.pop("look_a") + self.cells.pop("look_b")
        box = self.cells["idle"][0].getchannel("A").getbbox() or (0, 0, cw, chh)
        self.box, self.cell = box, (cw, chh)
        self.actions = {k: (len(v), self.MS.get(k, 150)) for k, v in self.cells.items()}
        for k, (src, idx) in self.ALIAS.items():
            self.actions[k] = (len(idx) if idx else len(self.cells[src]), self.MS.get(src, 150))

    def _f(self, char_px):
        return char_px / max(1, self.box[3] - self.box[1])

    def canvas(self, char_px):
        f = self._f(char_px)
        return max(1, round(self.cell[0] * f)), max(1, round(self.cell[1] * f))

    def head_top(self, char_px):
        return round(self.box[1] * self._f(char_px))

    def feet_margin(self, char_px):
        return round((self.cell[1] - self.box[3]) * self._f(char_px))

    def frame(self, action, i, look, blink, mirror, char_px):
        if look is not None and action == "idle":
            src = self.look[look % 16]
        else:
            name, idx = action, None
            if action == "run" and mirror:
                name = "run_left"
            if name in self.ALIAS:
                name, idx = self.ALIAS[name]
            frames = self.cells[name]
            src = frames[idx[i % len(idx)]] if idx else frames[i % len(frames)]
        img = src.convert("RGBa").resize(self.canvas(char_px), Image.LANCZOS).convert("RGBA")
        return img


def load_provider():
    if os.path.exists(ATLAS_FILE):
        try:
            return AtlasArt(ATLAS_FILE)
        except Exception as e:
            log_error(f"atlas load failed: {e!r}")
    return VectorArt()


# ======================= 对话气泡(Pillow 绘制, 平滑边缘 + 柔和阴影) =======================
_FONTS = {}


def _default_font(px):
    try:
        return ImageFont.load_default(px)              # Pillow 10.1 起能指定大小
    except TypeError:
        return ImageFont.load_default()


def mac_font_file(bold):
    """Mac 上找中英文都有的字体: 苹方(新系统放在 AssetsV2 下面) → 冬青黑体 → 华文黑体 → Arial Unicode。
    .ttc 里有好几种字重, 按名字挑。返回 (路径, 编号), 找不到返回 None。"""
    key = ("mac", bold)
    if key not in _FONTS:
        pingfang = ["/System/Library/Fonts/PingFang.ttc"] + sorted(
            glob.glob("/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc"))
        weights = ["Semibold", "Medium", "Bold"] if bold else ["Regular"]
        cands = [(p, [("PingFang SC", w) for w in weights]) for p in pingfang]
        cands += [("/System/Library/Fonts/Hiragino Sans GB.ttc", [("Hiragino Sans GB", "W6" if bold else "W3")]),
                  ("/System/Library/Fonts/STHeiti Medium.ttc" if bold else "/System/Library/Fonts/STHeiti Light.ttc", None),
                  ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None),
                  ("/Library/Fonts/Arial Unicode.ttf", None)]
        found = None
        for path, wanted in cands:
            if not os.path.exists(path):
                continue
            if wanted is None:
                found = (path, 0)
                break
            faces = []
            for i in range(64):
                try:
                    faces.append(ImageFont.truetype(path, 12, index=i).getname())
                except (OSError, ValueError):
                    break
            hit = next((faces.index(w) for w in wanted if w in faces), None)
            if hit is not None:
                found = (path, hit)
                break
        _FONTS[key] = found
    return _FONTS[key]


def _mac_font(px, bold):
    ff = mac_font_file(bold) or (mac_font_file(False) if bold else None)
    if ff:
        try:
            return ImageFont.truetype(ff[0], px, index=ff[1])
        except OSError:
            pass
    return None


def get_font(px):
    if px not in _FONTS:
        f = None
        if MACOS:
            f = _mac_font(px, False)
        else:
            for name in ("msyh.ttc", "msyhl.ttc", "simhei.ttf", "arial.ttf"):
                try:
                    f = ImageFont.truetype(name, px)
                    break
                except OSError:
                    continue
        _FONTS[px] = f or _default_font(px)
    return _FONTS[px]


_TOKEN = re.compile(r"[^\s⺀-鿿　-〿＀-￯]+\s*|\s+|.")   # 英文按词, 中文按字


def wrap_text(text, font, max_w):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for tok in _TOKEN.findall(para):
            if cur and font.getlength((cur + tok).rstrip()) > max_w:
                lines.append(cur.rstrip())
                cur = tok.lstrip()
            else:
                cur += tok
            while len(cur) > 1 and font.getlength(cur.rstrip()) > max_w:   # 一个词就超宽: 硬断开
                i = len(cur) - 1
                while i > 1 and font.getlength(cur[:i]) > max_w:
                    i -= 1
                lines.append(cur[:i])
                cur = cur[i:]
        if cur.strip() or not lines:
            lines.append(cur.rstrip())
    return lines or [""]


def render_bubble(text, k):
    f = get_font(max(10, round(13.5 * k)))
    lines = wrap_text(text, f, int(196 * k))
    lh = round(f.size * 1.45)
    tw = max(1, max(round(f.getlength(l)) for l in lines))
    th = lh * len(lines)
    px, py, tail, m, rad = round(13 * k), round(8 * k), round(6.5 * k), round(9 * k), round(12 * k)
    bw, bh = tw + 2 * px, th + 2 * py
    W, H = bw + 2 * m, bh + tail + 2 * m
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m, m + 2 * k, m + bw, m + bh + 2 * k), radius=rad, fill=(70, 45, 25, 55))
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4 * k)))
    ss = 3
    big = Image.new("RGBA", (W * ss, H * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    lw = max(1, round(k * ss))
    d.rounded_rectangle((m * ss, m * ss, (m + bw) * ss, (m + bh) * ss), radius=rad * ss,
                        fill=rgb(C_BG), outline=rgb(C_LINE), width=lw)
    cx, ty = (m + bw / 2) * ss, (m + bh) * ss
    t = tail * ss
    d.polygon([(cx - t, ty - lw * 2), (cx + t, ty - lw * 2), (cx, ty + t)], fill=rgb(C_BG))
    d.line([(cx - t, ty - lw / 2), (cx, ty + t), (cx + t, ty - lw / 2)], fill=rgb(C_LINE), width=lw, joint="curve")
    out.alpha_composite(big.convert("RGBa").resize((W, H), Image.LANCZOS).convert("RGBA"))
    dt = ImageDraw.Draw(out)
    for i, line in enumerate(lines):
        x = m + px + (tw - f.getlength(line)) / 2
        y = m + py + i * lh + (lh - f.size) / 2 - 1
        dt.text((x, y), line, font=f, fill=rgb(C_TEXT))
    return out


# ======================= 悬浮界面: 任务卡片 / 工具条 / 详细面板(都用 Pillow 画) =======================
C_OK, C_WARN, C_ERR = "#3BA55C", "#E0A030", "#D9534F"


def get_bold(px):
    key = ("bold", px)
    if key not in _FONTS:
        f = None
        if MACOS:
            f = _mac_font(px, True)
        else:
            for name in ("msyhbd.ttc", "msyh.ttc", "arialbd.ttf"):
                try:
                    f = ImageFont.truetype(name, px)
                    break
                except OSError:
                    continue
        _FONTS[key] = f or get_font(px)
    return _FONTS[key]


def ellipsize(text, font, max_w):
    if font.getlength(text) <= max_w:
        return text
    while text and font.getlength(text + "…") > max_w:
        text = text[:-1]
    return text + "…"


def _smooth(im, size):
    return im.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def card_frame(w, h, k, radius=None):
    """米白圆角卡片 + 柔和阴影。w, h 是卡片本体大小; 返回 (图, 本体相对图片左上角的偏移)。"""
    m = round(9 * k)
    W, H = w + 2 * m, h + 2 * m
    rad = round(14 * k) if radius is None else radius
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m, m + 2 * k, m + w, m + h + 2 * k), radius=rad, fill=(70, 45, 25, 48))
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4 * k)))
    ss = 3
    big = Image.new("RGBA", (W * ss, H * ss), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((m * ss, m * ss, (m + w) * ss, (m + h) * ss), radius=rad * ss,
                                          fill=rgb(C_BG), outline=rgb(C_LINE), width=max(1, round(k * ss)))
    out.alpha_composite(_smooth(big, (W, H)))
    return out, m


def status_icon(kind, size):
    """圆形状态图标: done 绿勾 / work 橙色三点 / wait 黄色感叹号 / fail 红叉 / todo 空心圈。"""
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    white, w = (255, 255, 255), max(2, round(s * 0.12))
    if kind == "todo":
        d.ellipse((s * 0.12, s * 0.12, s * 0.88, s * 0.88), outline=rgb(C_OFF), width=max(2, round(s * 0.09)))
        return _smooth(im, (size, size))
    col = {"done": C_OK, "work": C_ACCENT, "wait": C_WARN, "fail": C_ERR, "now": C_ACCENT}.get(kind, C_MUTED)
    d.ellipse((0, 0, s - 1, s - 1), fill=rgb(col))
    if kind == "done":
        d.line([(s * 0.27, s * 0.52), (s * 0.44, s * 0.68), (s * 0.74, s * 0.34)], fill=white, width=w, joint="curve")
    elif kind == "wait":
        d.line([(s * 0.5, s * 0.22), (s * 0.5, s * 0.58)], fill=white, width=w)
        d.ellipse((s * 0.43, s * 0.68, s * 0.57, s * 0.82), fill=white)
    elif kind == "fail":
        d.line([(s * 0.32, s * 0.32), (s * 0.68, s * 0.68)], fill=white, width=w)
        d.line([(s * 0.68, s * 0.32), (s * 0.32, s * 0.68)], fill=white, width=w)
    elif kind == "work":
        for j in range(3):
            cx = s * (0.3 + 0.2 * j)
            d.ellipse((cx - s * 0.075, s * 0.425, cx + s * 0.075, s * 0.575), fill=white)
    return _smooth(im, (size, size))


def tool_icon(name, expanded, size):
    """工具条图标: new 新建(方框+笔) / expand 展开收起箭头。"""
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col, w = rgb(C_TEXT), max(2, round(s * 0.09))
    if name == "new":
        d.rounded_rectangle((s * 0.08, s * 0.2, s * 0.76, s * 0.88), radius=round(s * 0.14), outline=col, width=w)
        d.line([(s * 0.40, s * 0.62), (s * 0.92, s * 0.10)], fill=rgb(C_BG), width=w * 3)   # 给笔让出缺口
        d.line([(s * 0.44, s * 0.58), (s * 0.88, s * 0.14)], fill=col, width=w)
        d.polygon([(s * 0.36, s * 0.66), (s * 0.40, s * 0.52), (s * 0.50, s * 0.62)], fill=col)
    else:
        pts = ([(s * 0.22, s * 0.38), (s * 0.5, s * 0.64), (s * 0.78, s * 0.38)] if expanded
               else [(s * 0.22, s * 0.62), (s * 0.5, s * 0.36), (s * 0.78, s * 0.62)])
        d.line(pts, fill=col, width=w, joint="curve")
    return _smooth(im, (size, size))


def render_card(kind, title, text, k):
    """头顶的任务卡片(像 Codex 的通知): 状态图标 + 粗体标题 + 两行以内的说明。"""
    fb, f = get_bold(round(13 * k)), get_font(round(12 * k))
    w, pad, icon = round(236 * k), round(12 * k), round(16 * k)
    tx = pad + icon + round(8 * k)
    avail = w - tx - pad
    lines = wrap_text(text, f, avail)
    if len(lines) > 2:
        lines = [lines[0], ellipsize((" " if " " in text else "").join(lines[1:]), f, avail)]
    lh = round(19 * k)
    h = pad * 2 + lh * (1 + len(lines)) - round(3 * k)
    img, m = card_frame(w, h, k)
    d = ImageDraw.Draw(img)
    img.alpha_composite(status_icon(kind, icon), (m + pad, m + pad + round(1 * k)))
    d.text((m + tx, m + pad - round(1 * k)), ellipsize(title, fb, avail), font=fb, fill=rgb(C_TEXT))
    for i, line in enumerate(lines):
        d.text((m + tx, m + pad + lh * (i + 1) - round(1 * k)), line, font=f, fill=rgb(C_MUTED))
    return img


def render_toolbar(expanded, hover, badge, k):
    """脚下的悬浮工具条: [新建会话] [额度百分比] [展开/收起]。返回 (图, [(名字, 矩形)])。"""
    bw, bh, n = round(42 * k), round(34 * k), 3
    w = bw * n + round(8 * k)
    img, m = card_frame(w, bh, k, radius=bh // 2)
    d = ImageDraw.Draw(img)
    rects = []
    for i, name in enumerate(("new", "usage", "expand")):
        x0 = m + round(4 * k) + i * bw
        rects.append((name, (x0, m, x0 + bw, m + bh)))
        if hover == name:
            hl = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(hl).rounded_rectangle((x0 + round(5 * k), m + round(5 * k), x0 + bw - round(5 * k),
                                                  m + bh - round(5 * k)), radius=round(9 * k), fill=rgb(C_HOVER))
            img.alpha_composite(hl)
        if name == "usage":
            if badge:
                text, hot = badge
                fb = get_bold(round(11.5 * k))
                tw = fb.getlength(text)
                d.text((x0 + (bw - tw) / 2, m + (bh - fb.size) / 2 - round(1.5 * k)), text, font=fb,
                       fill=rgb(C_ACCENT_DARK if hot else C_TEXT))
            else:
                for j, hgt in enumerate((0.4, 0.7, 0.55)):          # 没有估算时画个柱状图标
                    bx = x0 + bw / 2 - round(8 * k) + j * round(6 * k)
                    d.rectangle((bx, m + bh / 2 + round(7 * k) - hgt * round(16 * k), bx + round(4 * k),
                                 m + bh / 2 + round(7 * k)), fill=rgb(C_TEXT))
        else:
            sz = round(18 * k)
            img.alpha_composite(tool_icon(name, expanded, sz), (x0 + (bw - sz) // 2, m + (bh - sz) // 2))
        if i < n - 1:
            d.line([(x0 + bw, m + bh * 0.3), (x0 + bw, m + bh * 0.7)], fill=rgb(C_LINE), width=max(1, round(k)))
    return img, rects


def render_panel(task, est, today, k):
    """展开后的详细面板: 任务每一步(没有任务就整块不显示) + 额度估算 + 快捷按钮。返回 (图, [(名字, 矩形)])。"""
    w, pad = round(250 * k), round(14 * k)
    f, fs, fb = get_font(round(12 * k)), get_font(round(11 * k)), get_bold(round(13 * k))
    lh, step_h, bar_gap, sep_h, btn_h = round(20 * k), round(19 * k), round(12 * k), round(15 * k), round(28 * k)
    steps = []
    if task and task.get("items"):
        items = task["items"]
        cur = next((i for i, it in enumerate(items) if it.get("status") == "in_progress"), None)
        lo = 0 if len(items) <= 6 else max(0, min(len(items) - 6, (cur if cur is not None else len(items)) - 2))
        steps = list(enumerate(items))[lo:lo + 6]
    h = pad + ((lh + bar_gap + len(steps) * step_h + sep_h) if task else 0)
    h += (2 * (lh + bar_gap) if est else lh) + sep_h + btn_h + pad
    img, m = card_frame(w, h, k)
    d = ImageDraw.Draw(img)
    x0, x1, y = m + pad, m + w - pad, m + pad

    def bar(yb, frac, hot=False):
        d.rounded_rectangle((x0, yb, x1, yb + round(5 * k)), radius=round(2.5 * k), fill=rgb(C_HOVER))
        if frac > 0:
            d.rounded_rectangle((x0, yb, x0 + max(round(5 * k), (x1 - x0) * min(frac, 1.0)), yb + round(5 * k)),
                                radius=round(2.5 * k), fill=rgb(C_ACCENT_DARK if hot else C_ACCENT))

    if task:
        d.text((x0, y), ellipsize(task["title"] or tr("task_default"), fb, (x1 - x0) * 0.7), font=fb,
               fill=rgb(C_TEXT))
        right = f"{task['done']}/{task['total']}"
        d.text((x1 - f.getlength(right), y + round(1 * k)), right, font=f, fill=rgb(C_MUTED))
        bar(y + lh, task["done"] / task["total"] if task["total"] else 0)
        y += lh + bar_gap
        icon = round(11 * k)
        for _, it in steps:
            st = it.get("status")
            kind = "done" if st == "completed" else "now" if st == "in_progress" else "todo"
            img.alpha_composite(status_icon(kind, icon), (x0, y + round(4 * k)))
            font = fb if kind == "now" else f
            col = C_TEXT if kind == "now" else C_MUTED
            d.text((x0 + icon + round(7 * k), y), ellipsize(str(it.get("content", "")), font, x1 - x0 - icon - round(7 * k)),
                   font=font, fill=rgb(col))
            y += step_h
        d.line([(x0, y + sep_h / 2), (x1, y + sep_h / 2)], fill=rgb(C_LINE), width=max(1, round(k)))
        y += sep_h
    if est:                                       # 额度: 显示还剩多少(100% - 已用), 进度条像电池一样越用越短
        labels = (("five_hour", tr("win_5h")), ("seven_day", tr("win_week")))
        sub_x = x0 + max(f.getlength(lb) for _, lb in labels) + round(8 * k)
        for key, label in labels:
            e = est.get(key)
            d.text((x0, y), label, font=f, fill=rgb(C_TEXT))
            if e:
                left, rt = max(0.0, 100.0 - e["percent"]), e.get("resets_at")
                hot = left <= 20
                val = tr("left_pct", p=f"{left:.0f}")
                vx = x1 - f.getlength(val)
                sub = fmt_reset(rt, key == "seven_day") if rt else tr("starts_on_use")
                d.text((sub_x, y + round(1.5 * k)), ellipsize(sub, fs, vx - sub_x - round(6 * k)), font=fs,
                       fill=rgb(C_MUTED))
                d.text((vx, y), val, font=f, fill=rgb(C_ACCENT_DARK if hot else C_TEXT))
                bar(y + lh, left / 100, hot)
            y += lh + bar_gap
    else:
        d.text((x0, y), tr("today_tokens", n=fmt_tokens(today["tokens"])) if today else tr("counting"),
               font=f, fill=rgb(C_TEXT))
        y += lh
    d.line([(x0, y + sep_h / 2), (x1, y + sep_h / 2)], fill=rgb(C_LINE), width=max(1, round(k)))
    y += sep_h
    rects, gap = [], round(6 * k)
    btns = [(name, tr(key)) for name, key in (("chat", "btn_chat"), ("open", "btn_open"), ("usage_page", "btn_usage"))]
    tws = [fs.getlength(label) for _, label in btns]
    pad_each = (x1 - x0 - 2 * gap - sum(tws)) / 3          # 按钮按文字长短分宽度, 左右留白一样
    bx = x0
    for (name, label), tw in zip(btns, tws):
        if pad_each < round(8 * k):                          # 实在放不下: 平分宽度, 文字截断
            bw = (x1 - x0 - 2 * gap) / 3
            label = ellipsize(label, fs, bw - round(6 * k))
            tw = fs.getlength(label)
        else:
            bw = tw + pad_each
        d.rounded_rectangle((bx, y, bx + bw, y + btn_h), radius=round(9 * k), fill=rgb(C_HOVER))
        d.text((bx + (bw - tw) / 2, y + (btn_h - fs.size) / 2 - round(1.5 * k)), label, font=fs, fill=rgb(C_TEXT))
        rects.append((name, (round(bx), y, round(bx + bw), y + btn_h)))
        bx += bw + gap
    return img, rects


# ======================= 本地 token 用量(读 Claude Code 对话记录) =======================
def parse_ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def fmt_tokens(n):
    for unit, v in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if n >= v:
            x = n / v
            return f"{x:.0f}{unit}" if x >= 100 else f"{x:.1f}{unit}"
    return str(int(n))


READ_WEIGHT = 0.04   # 缓存读取的权重: 按 API 价格是 0.1, 但 11/28 两个窗口 5 个官方读数拟合出来约 0.04


def weighted_units(u, model=""):
    """按相对成本给一次请求的 token 加权: 输入 1, 缓存写入 1.25/2, 缓存读取 READ_WEIGHT, 输出 5;
    Haiku / Sonnet 比 Opus 便宜, 按价格打折。"""
    cc = u.get("cache_creation") or {}
    w5, w1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
    cw = (1.25 * w5 + 2 * w1) if (w5 is not None and w1 is not None) \
        else 1.25 * (u.get("cache_creation_input_tokens") or 0)
    units = ((u.get("input_tokens") or 0) + cw + READ_WEIGHT * (u.get("cache_read_input_tokens") or 0)
             + 5 * (u.get("output_tokens") or 0))
    model = str(model or "").lower()
    return units * (0.2 if "haiku" in model else 0.6 if "sonnet" in model else 1.0)


def load_calibration():
    try:
        with open(CALIB_FILE, encoding="utf-8") as f:
            raw = json.load(f).get("samples", [])
    except Exception:
        return []
    out = []
    for s in raw:
        w, p = s.get("window"), s.get("percent")
        E, T = parse_ts(s.get("resets_at")), parse_ts(s.get("measured_at"))
        if w in WINDOW_LEN and isinstance(p, (int, float)) and E and T:
            out.append((w, float(p), round(E / 60) * 60, T))   # 官方给的是 21:09:59.897 这种, 取整到分钟
    return out


WINDOW_STEP = 600   # 官方 5 小时窗口: 上个窗口重置后第一次请求所在的 10 分钟整点开始(16:16 发消息 → 16:10–21:10)


def estimate_quota(recs, samples, now, activity=None):
    """用真实读数推算额度: 同一窗口里的读数拟合 “百分比 = 看不到的用量 + 本地加权用量 / 额度”。
    recs: 按时间排序的 (时间, 加权用量)。activity: 按时间排序的请求发出时间(没有就用回复时间)。
    返回 {窗口: {percent, resets_at, calibrated_at}}。"""
    acts = activity if activity else [t for t, _ in recs]

    def used(a, b):
        return sum(w for t, w in recs if a <= t <= b)

    out = {}
    for win, length in WINDOW_LEN.items():
        ss = [s for s in samples if s[0] == win]
        if not ss:
            continue
        groups = {}                                   # 重置时间 → [(百分比, 当时的本地用量)]
        for _, p, E, T in ss:
            groups.setdefault(E, []).append((p, used(E - length, T)))
        # 各窗口共用一个额度, 但“看不到的用量”各不相同: 斜率合起来拟合, 读数跨度大的窗口说了算
        num = den = 0.0
        for pts in groups.values():
            if len(pts) >= 2:
                mp = sum(p for p, _ in pts) / len(pts)
                mn = sum(n for _, n in pts) / len(pts)
                num += sum((n - mn) * (p - mp) for p, n in pts)
                den += sum((n - mn) ** 2 for _, n in pts)
        if num > 0 and den > 0:
            Q = 100 * den / num
        else:
            singles = [(E, n / (p / 100)) for E, pts in groups.items() for p, n in pts if p > 0 and n > 0]
            if not singles:
                continue
            Q = max(singles)[1]
        E = max(groups)
        start, end = E - length, E
        while now >= end:                             # 过了重置时间: 往后推出当前窗口
            if win == "five_hour":                    # 5 小时窗口从重置后第一次请求所在的 10 分钟整点开始
                i = bisect.bisect_left(acts, end)
                if i >= len(acts):
                    start = end = None                # 重置后还没用过: 下次发消息才开始计时
                    break
                start = max(end, acts[i] - acts[i] % WINDOW_STEP)
                end = start + length
            else:                                     # 每周窗口固定 7 天一轮
                start, end = end, end + length
        offset = 0.0
        if end == E:                                  # 还在校准过的窗口里: 加上本地看不到的用量
            pts = groups[E]
            offset = max(0.0, sum(p - n / Q * 100 for p, n in pts) / len(pts))
        pct = 0.0 if start is None else offset + used(start, now) / Q * 100
        out[win] = {"percent": pct, "resets_at": end, "calibrated_at": max(s[3] for s in ss)}
    return out


class LocalUsage:
    """在后台线程里统计 ~/.claude/projects 下对话记录的 token 用量。
    只读、增量(每个文件记住读到哪), 同一条回复的重复记录按 消息编号+请求编号 去重。
    token = 输入 + 缓存写入 + 输出(不含缓存读取)。"""

    def __init__(self):
        self.offsets = {}
        self.records = {}
        self.requests = {}          # 请求编号 → 发出时间(对话记录里的 api-request 行), 用来定 5 小时窗口的起点
        self.summary = None
        self.busy = False
        self.last_scan = 0.0

    def refresh_async(self):
        if self.busy:
            return
        self.busy = True
        threading.Thread(target=self._scan_safe, daemon=True).start()

    def _scan_safe(self):
        try:
            self._scan()
        except Exception as e:
            log_error(f"usage scan: {e!r}")
        finally:
            self.busy = False
            self.last_scan = time.time()

    def _scan_file(self, path, size, cutoff):
        off = self.offsets.get(path, 0)
        if size < off:
            off = 0
        if size == off:
            return
        parsed = 0
        with open(path, "rb") as f:
            f.seek(off)
            for line in f:
                if not line.endswith(b"\n"):
                    break                                 # 最后一行还没写完, 下次再读
                off += len(line)
                if line.startswith(b'{"type":"api-request",'):    # 一次真正发给服务器的请求
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    ts = parse_ts(d.get("timestamp"))
                    if ts is not None and ts >= cutoff:
                        self.requests[d.get("id") or f"{path}:{off}"] = ts
                    continue
                if b'"usage"' not in line or b'"assistant"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                m = d.get("message") or {}
                u = m.get("usage") or {}
                ts = parse_ts(d.get("timestamp"))
                if not u or ts is None or ts < cutoff:
                    continue
                out = int(u.get("output_tokens") or 0)
                tok = int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0) + out
                self.records[(m.get("id"), d.get("requestId"))] = (
                    ts, tok, int(u.get("cache_read_input_tokens") or 0), weighted_units(u, m.get("model")))
                parsed += 1
                if parsed % 200 == 0:
                    time.sleep(0.001)                     # 让出 CPU, 不卡动画
        self.offsets[path] = off

    def _scan(self):
        now = time.time()
        cutoff = now - USAGE_WINDOW
        for dp, _, names in os.walk(PROJECTS_DIR):
            for name in names:
                if name.endswith(".jsonl"):
                    p = os.path.join(dp, name)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    if st.st_mtime >= cutoff:
                        self._scan_file(p, st.st_size, cutoff)
        recs = [r for r in self.records.values() if r[0] >= cutoff]
        self.records = {k: r for k, r in self.records.items() if r[0] >= cutoff}
        self.requests = {k: t for k, t in self.requests.items() if t >= cutoff}
        activity = sorted(set(self.requests.values()) | {r[0] for r in recs})
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

        def agg(t0):
            sel = [r for r in recs if r[0] >= t0]
            return {"tokens": sum(r[1] for r in sel), "requests": len(sel), "cache": sum(r[2] for r in sel)}

        weighted = sorted((r[0], r[3]) for r in recs)
        try:
            est = estimate_quota(weighted, load_calibration(), now, activity)
        except Exception as e:
            log_error(f"quota estimate: {e!r}")
            est = {}
        self.summary = {"today": agg(midnight), "h5": agg(now - 5 * 3600), "week": agg(cutoff),
                        "est": est, "time": now}


# ======================= 右键菜单(Claude 风格卡片) =======================
MENU_TITLE = "Claude Pet menu"         # 右键菜单窗口的名字(看不见; Mac 自检靠它找到菜单窗口)


class PopupMenu:
    def __init__(self, pet):
        self.pet = pet
        self.win = None
        self.pos = (0, 0)
        self.size = (0, 0)
        self.leave_job = None
        self.away_since = None

    def poll(self, now):
        """Mac: 每帧看鼠标在不在菜单上, 离开 1.6 秒后收起(程序不在前台时收不到进出事件, 不能只靠 <Leave>)。"""
        if self.win is None:
            return
        mx, my = self.pet.root.winfo_pointerxy()
        x0, y0 = self.pos
        if x0 <= mx <= x0 + self.size[0] and y0 <= my <= y0 + self.size[1]:
            self.away_since = None
        elif self.away_since is None:
            self.away_since = now
        elif now - self.away_since > 1.6:
            self.close()

    def close(self, only=None):
        if only is not None and only is not self.win:
            return
        self._cancel_leave()
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None

    def _cancel_leave(self):
        if self.leave_job:
            self.pet.root.after_cancel(self.leave_job)
            self.leave_job = None

    def _schedule_leave(self):
        self._cancel_leave()
        self.leave_job = self.pet.root.after(1600, self.close)

    def _focus_check(self, w):
        try:
            if self.win is w and w.focus_get() is None:
                self.close(w)
        except (tk.TclError, KeyError):
            pass

    def run(self, fn):
        self.close()
        fn()

    def refresh(self, fn):
        fn()
        self.show(*self.pos, keep_pos=True)

    @staticmethod
    def _rr(c, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return c.create_polygon(pts, smooth=True, **kw)

    @staticmethod
    def _hover(c, tag, item, normal, hot):
        c.tag_bind(tag, "<Enter>", lambda e: c.itemconfig(item, fill=hot))
        c.tag_bind(tag, "<Leave>", lambda e: c.itemconfig(item, fill=normal))

    def show(self, x, y, keep_pos=False):
        """x, y 是窗口坐标(Mac 上是点, 不是 Retina 像素), 菜单本身也按窗口坐标画。"""
        self.close()
        p = self.pet
        k = p.k / p.ps

        def u(v):
            return int(round(v * k))

        rows = p.menu_rows()
        W, pad, ih, sh, hh, foot = u(244), u(6), u(32), u(9), u(40), u(26)

        def row_h(r):
            return {"sep": sh, "note": u(30)}.get(r[0], ih)

        small = tkfont.Font(root=p.root, font=FONT_SMALL)

        H = pad * 2 + hh + sh + foot + sum(row_h(r) for r in rows)
        left, top, right, bottom = (v / p.ps for v in (p.left, p.top, p.right, p.bottom))
        win = tk.Toplevel(p.root)
        win.title(MENU_TITLE)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        bg = C_BG
        if MACOS:                                   # Mac: 窗口透明, 自己画圆角卡片
            win.attributes("-transparent", True)
            bg = "systemTransparent"
        win.config(bg=bg)
        c = tk.Canvas(win, width=W, height=H, bg=bg, highlightthickness=0)
        c.pack()
        if not keep_pos:
            x = min(max(x, left), right - W)
            if y + H > bottom:
                y -= H
            self.pos = (x, max(y, top))
        self.size, self.away_since = (W, H), None
        win.geometry(f"{W}x{H}+{int(self.pos[0])}+{int(self.pos[1])}")
        win.update_idletasks()
        if MACOS:
            self._rr(c, 1, 1, W - 1, H - 1, u(12), fill=C_BG, outline=C_LINE)
        elif not round_corners(win):
            c.create_rectangle(0, 0, W - 1, H - 1, outline=C_LINE)

        mid = pad + hh / 2
        c.create_oval(pad + u(12), mid - u(4), pad + u(20), mid + u(4), fill=C_ACCENT, outline="")
        c.create_text(pad + u(28), mid, text=tr("pet_name"), font=FONT_BOLD, fill=C_TEXT, anchor="w")
        c.create_text(W - pad - u(12), mid, text=p.status_text(), font=FONT_SMALL, fill=C_MUTED, anchor="e")
        yy = pad + hh
        c.create_line(pad + u(10), yy + sh / 2, W - pad - u(10), yy + sh / 2, fill=C_LINE)
        yy += sh

        for i, row in enumerate(rows):
            kind, tag = row[0], f"r{i}"
            if kind == "sep":
                c.create_line(pad + u(10), yy + sh / 2, W - pad - u(10), yy + sh / 2, fill=C_LINE)
                yy += sh
                continue
            mid = yy + ih / 2
            if kind == "note":
                c.create_text(pad + u(14), yy + u(15), text=row[1], font=FONT_SMALL, fill=C_MUTED, anchor="w")
            elif kind == "item":
                _, label, fn, *rest = row
                danger = bool(rest and rest[0])
                hv = self._rr(c, pad, yy + 1, W - pad, yy + ih - 1, u(8), fill=C_BG, outline="", tags=tag)
                c.create_text(pad + u(14), mid, text=label, font=FONT,
                              fill=C_ACCENT_DARK if danger else C_TEXT, anchor="w", tags=tag)
                self._hover(c, tag, hv, C_BG, C_HOVER)
                c.tag_bind(tag, "<ButtonRelease-1>", lambda e, f=fn: self.run(f))
            elif kind == "pills":
                _, label, pills, keep_open = row
                c.create_text(pad + u(14), mid, text=label, font=FONT, fill=C_TEXT, anchor="w")
                gap = u(4)
                widths = [max(u(38), small.measure(name) + u(16)) for name, _, _ in pills]   # 按文字长短定宽
                px = W - pad - u(10) - sum(widths) - (len(pills) - 1) * gap
                for j, ((name, fn, sel), pw) in enumerate(zip(pills, widths)):
                    t2 = f"{tag}_{j}"
                    pill = self._rr(c, px, mid - u(11), px + pw, mid + u(11), u(9),
                                    fill=C_ACCENT if sel else C_HOVER, outline="", tags=t2)
                    c.create_text(px + pw / 2, mid, text=name, font=FONT_SMALL,
                                  fill="white" if sel else C_TEXT, tags=t2)
                    if not sel:
                        self._hover(c, t2, pill, C_HOVER, C_LINE)
                    act = (lambda e, f=fn: self.refresh(f)) if keep_open else (lambda e, f=fn: self.run(f))
                    c.tag_bind(t2, "<ButtonRelease-1>", act)
                    px += pw + gap
            elif kind == "toggle":
                _, label, get, fn = row
                on = get()
                hv = self._rr(c, pad, yy + 1, W - pad, yy + ih - 1, u(8), fill=C_BG, outline="", tags=tag)
                c.create_text(pad + u(14), mid, text=label, font=FONT, fill=C_TEXT, anchor="w", tags=tag)
                sw, sth = u(30), u(16)
                sx = W - pad - u(12) - sw
                self._rr(c, sx, mid - sth / 2, sx + sw, mid + sth / 2, sth // 2,
                         fill=C_ACCENT if on else C_OFF, outline="", tags=tag)
                kx = sx + sw - sth / 2 if on else sx + sth / 2
                r = sth / 2 - u(2)
                c.create_oval(kx - r, mid - r, kx + r, mid + r, fill="white", outline="", tags=tag)
                self._hover(c, tag, hv, C_BG, C_HOVER)
                c.tag_bind(tag, "<ButtonRelease-1>", lambda e, f=fn: self.refresh(f))
            yy += row_h(row)

        c.create_text(W / 2, H - pad - foot / 2, text=tr("m_footer"),
                      font=FONT_SMALL, fill=C_MUTED)
        self.win = win
        c.bind("<Enter>", lambda e: self._cancel_leave())
        c.bind("<Leave>", lambda e: self._schedule_leave())
        win.bind("<Escape>", lambda e: self.close())
        if not MACOS:            # Mac 上无边框窗口拿不稳焦点, 失焦就关会一打开就关; 改由 poll 看鼠标位置
            win.bind("<FocusOut>", lambda e, w=win: p.root.after(80, lambda: self._focus_check(w)))
        win.focus_force()


# ======================= 连接 Claude Code(写钩子) / 开机自启: 右键菜单里的两个开关 =======================
CLAUDE_SETTINGS = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
HOOK_EVENTS = [("UserPromptSubmit", "running"), ("PostToolUse", "running"), ("Notification", "notify"),
               ("Stop", "done"), ("StopFailure", "failed"), ("SessionEnd", "idle")]   # 和 hooks/settings.example.json 一致
HOOK_MARKERS = ("claude_pet_status", "claude_pet_hook")        # 命令或参数里有这些, 就是桌宠自己的钩子
# 打包版的钩子程序: Windows 和 ClaudePet.exe 放在一起; Mac 在 Claude Pet.app/Contents/MacOS 里
HOOK_EXE = os.path.join(APP_DIR, "claude_pet_hook.exe" if WINDOWS else "claude_pet_hook")
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "Claude Pet"
STARTUP_LNK = "Claude Pet.lnk"                                 # README 里手动建的“启动”文件夹快捷方式
LAUNCH_AGENT = BUNDLE_ID + ".plist"                            # Mac: ~/Library/LaunchAgents 里的登录启动项


def app_needs_move():
    """Mac 下载版还没挪出“下载”文件夹时, 系统会把它放到一个临时的只读位置运行(App Translocation):
    这时写进钩子和登录项的路径下次就失效了, 先请用户把她拖进“应用程序”。"""
    return MACOS and FROZEN and "/AppTranslocation/" in APP_DIR


def _hook_words(h):
    args = h.get("args")
    return [str(h.get("command", ""))] + ([str(a) for a in args] if isinstance(args, list) else [])


def _is_pet_hook(h):
    return isinstance(h, dict) and any(m in w for w in _hook_words(h) for m in HOOK_MARKERS)


def read_claude_settings():
    """读 ~/.claude/settings.json。没有这个文件返回 {}; 读不懂返回 None(那就别动它)。"""
    try:
        with open(CLAUDE_SETTINGS, encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def hooks_connected():
    """每个事件都有桌宠的钩子, 而且钩子指向的程序 / 脚本都还在, 才算连着(exe 挪了地方就显示没连)。"""
    data = read_claude_settings()
    hooks = data.get("hooks") if data else None
    if not isinstance(hooks, dict):
        return False
    for ev, _ in HOOK_EVENTS:
        groups = hooks.get(ev)
        if not isinstance(groups, list):
            return False
        ours = [h for g in groups if isinstance(g, dict) and isinstance(g.get("hooks"), list)
                for h in g["hooks"] if _is_pet_hook(h)]
        if not ours or not all(os.path.exists(w) for h in ours for w in _hook_words(h)[:-1] if os.path.isabs(w)):
            return False
    return True


def hook_command():
    """钩子要运行的程序和前面几个参数(最后再加状态)。打包版用 claude_pet_hook(.exe);
    源码版把 hooks/claude_pet_status.py 复制到 ~/.claude/hooks/, 用 py.exe(没有就用 python.exe)运行;
    Mac 源码版用正在跑桌宠的这个 Python。"""
    if FROZEN:
        if not os.path.exists(HOOK_EXE):
            raise FileNotFoundError(HOOK_EXE)
        return HOOK_EXE, []
    dst = os.path.join(os.path.expanduser("~"), ".claude", "hooks")
    os.makedirs(dst, exist_ok=True)
    script = shutil.copy2(os.path.join(HERE, "hooks", "claude_pet_status.py"), dst)
    if not WINDOWS:
        return os.path.abspath(sys.executable), [os.path.abspath(script)]
    near = os.path.join(os.path.dirname(sys.executable), "python.exe")      # pythonw.exe 旁边的 python.exe
    py = shutil.which("py") or (near if os.path.exists(near) else None) or shutil.which("python")
    if not py:
        raise FileNotFoundError("py / python")
    return os.path.abspath(py), [os.path.abspath(script)]


def set_hooks(on):
    """把桌宠的钩子写进(on=True)或移出 ~/.claude/settings.json。别的设置和别的钩子原样保留,
    改之前备份成 settings.json.claude-pet.bak。成功返回 None, 失败返回出错提示的文字键。"""
    data = read_claude_settings()
    if data is None:
        return "hooks_err_json"
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    for ev in list(hooks):                                   # 先拿掉所有旧的桌宠钩子, 重连时不会重复
        groups = hooks[ev]
        if not isinstance(groups, list):
            continue
        keep = []
        for g in groups:
            if not (isinstance(g, dict) and isinstance(g.get("hooks"), list)):
                keep.append(g)
                continue
            rest = [h for h in g["hooks"] if not _is_pet_hook(h)]
            if len(rest) == len(g["hooks"]):
                keep.append(g)                               # 没有桌宠的钩子, 原样留着
            elif rest:
                keep.append({**g, "hooks": rest})
        if keep != groups:
            if keep:
                hooks[ev] = keep
            else:
                del hooks[ev]
    if on:
        try:
            cmd, pre = hook_command()
        except Exception as e:
            log_error(f"hook command: {e!r}")
            return "hooks_err_hook"
        for ev, state in HOOK_EVENTS:
            h = {"type": "command", "command": cmd, "args": pre + [state]}
            h.update({"timeout": 5} if ev == "SessionEnd" else {"async": True, "timeout": 10})
            hooks[ev] = (hooks[ev] if isinstance(hooks.get(ev), list) else []) + [{"hooks": [h]}]
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    try:
        os.makedirs(os.path.dirname(CLAUDE_SETTINGS), exist_ok=True)
        if os.path.exists(CLAUDE_SETTINGS):
            shutil.copy2(CLAUDE_SETTINGS, CLAUDE_SETTINGS + ".claude-pet.bak")
        tmp = CLAUDE_SETTINGS + ".claude-pet.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, CLAUDE_SETTINGS)
    except Exception as e:
        log_error(f"write settings.json: {e!r}")
        return "hooks_err_io"
    return None


def startup_dir():
    """Windows 的“启动”文件夹; Mac 是 ~/Library/LaunchAgents(登录时由 launchd 打开里面的程序)。"""
    if MACOS:
        return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, buf) == 0:       # 7 = CSIDL_STARTUP
        return buf.value
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup")


def autostart_command():
    if MACOS:       # Mac 返回参数列表: 下载版用 open 打开 .app(和双击一样), 源码版用这个 Python 跑 desktop_pet.py
        return ["/usr/bin/open", APP_BUNDLE] if FROZEN else [os.path.abspath(sys.executable),
                                                             os.path.join(HERE, "desktop_pet.py")]
    if FROZEN:
        return f'"{sys.executable}"'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")         # 源码版用 pythonw, 不弹命令行窗口
    return f'"{pyw if os.path.exists(pyw) else sys.executable}" "{os.path.join(HERE, "desktop_pet.py")}"'


def autostart_on():
    """开着: “启动”文件夹里有 Claude Pet 快捷方式, 或者注册表 Run 里有她而且那个程序还在。
    Mac: LaunchAgents 里有她的登录启动项, 而且里面写的程序都还在。"""
    if MACOS:
        try:
            with open(os.path.join(startup_dir(), LAUNCH_AGENT), "rb") as f:
                args = plistlib.load(f).get("ProgramArguments") or []
        except Exception:
            return False
        return bool(args) and all(os.path.exists(a) for a in args if os.path.isabs(a))
    if os.path.exists(os.path.join(startup_dir(), STARTUP_LNK)):
        return True
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value = str(winreg.QueryValueEx(k, RUN_NAME)[0])
    except OSError:
        return False
    m = re.match(r'\s*"([^"]+)"', value)
    return bool(m) and os.path.exists(m.group(1))


def set_autostart(on):
    """打开: 在注册表 Run 里写上她(登录 Windows 时启动); 关掉: 删掉 Run 里的和“启动”文件夹里的快捷方式。
    Mac: 在 ~/Library/LaunchAgents 里写 / 删登录启动项(不用马上加载, 下次登录时生效)。"""
    if MACOS:
        path = os.path.join(startup_dir(), LAUNCH_AGENT)
        try:
            if on:
                os.makedirs(startup_dir(), exist_ok=True)
                job = {"Label": BUNDLE_ID, "ProgramArguments": autostart_command(), "RunAtLoad": True,
                       "ProcessType": "Interactive", "LimitLoadToSessionType": "Aqua"}
                if FROZEN:
                    job["AssociatedBundleIdentifiers"] = [BUNDLE_ID]   # 系统设置的“登录项”里显示成她的名字和图标
                with open(path + ".tmp", "wb") as f:
                    plistlib.dump(job, f)
                os.replace(path + ".tmp", path)
            elif os.path.exists(path):
                os.remove(path)
            return True
        except OSError as e:
            log_error(f"autostart: {e!r}")
            return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        lnk = os.path.join(startup_dir(), STARTUP_LNK)
        if not on and os.path.exists(lnk):
            os.remove(lnk)
        return True
    except OSError as e:
        log_error(f"autostart: {e!r}")
        return False


# ======================= 桌宠本体 =======================
class Pet:
    def __init__(self):
        self.root = root = tk.Tk()
        root.title("Claude Pet")                             # Mac 上靠这个名字找到窗口(见 pet_macos)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        if MACOS:
            root.attributes("-transparent", True)
            root.config(bg="systemTransparent")
        root.geometry("1x1+-10000+-10000")
        # 画面、位置、尺寸都按屏幕像素算; ps = 一个窗口坐标单位是几个屏幕像素:
        # Windows 是 1; Mac 的窗口坐标按点算, Retina 屏上是 2(只在和 Tk 打交道时换算, 见 move_window / pointer)。
        # k = 界面缩放: 设计尺寸(100% 缩放下的像素)× k = 屏幕像素。
        self.ps, self.surface, self.layered = 1, None, None
        if MACOS:
            self.ps = self.mac_window()
            self.k = float(self.ps)
        else:
            self.k = root.winfo_fpixels("1i") / 96.0

        st = load_settings()
        set_lang(st.get("lang") or system_lang())
        self.scale = min(SCALE_MAX, max(SCALE_MIN, float(st.get("scale", 1.0))))
        self.scale_target = self.scale
        self.follow = bool(st.get("follow", True))
        self.wander = bool(st.get("wander", False))         # 到处走动: 默认关, 只在原地待着
        self.saved_cx = st.get("cx")                         # 上次站的位置(人物中心的横坐标)
        self.remind_on = bool(st.get("remind", True))
        self.scale_job = None

        self.provider = load_provider()
        self.canvas = tk.Canvas(root, width=1, height=1, highlightthickness=0,
                                bg="systemTransparent" if MACOS else "#010101")
        self.canvas.pack()
        self.left, self.top, self.right, self.bottom = self.screen_area()
        self.wheel_at = 0.0

        self.cache = OrderedDict()
        self.cache_bytes = 0
        self.action, self.action_start, self.action_until = "idle", time.time(), time.time() + 3
        self.dir = random.choice((-1, 1))
        self.look_dir = None
        self.blink_until = 0.0
        self.next_blink = time.time() + random.uniform(2, 5)
        self.dragging = self.falling = self.mouse_down = self.drag_moved = False
        self.ignore_release = False
        self.click_job = None
        self.vy = 0.0
        self.fall_from = 0.0
        self.bubble_img, self.bubble_text, self.bubble_until = None, None, 0.0
        self.status_action, self.status_mtime, self.next_status_poll = None, None, 0.0
        self.status_until, self.status_session = None, ""     # status_session: 状态是哪个会话发的
        self.task_info, self.task_mtime, self.task_seen, self.task_sessions = None, None, {}, {}
        self.usage = LocalUsage()
        self.usage.refresh_async()
        self.next_usage_scan = time.time() + 60
        self.last_water = self.last_stand = time.time()
        self.last_content = None
        self.last_pos = None
        self.anim_tick = 0
        self.W = self.H = 0
        self.char_px = None
        self.show_card = bool(st.get("card", True))          # 头顶任务卡片(可在右键菜单关掉)
        self.expanded = bool(st.get("panel", False))         # 详细面板是否展开(记住, 重启后照旧)
        self.panel_img, self.panel_rects, self.panel_sig = None, [], None
        self.card_img, self.card_sig = None, None
        self.toolbar_img, self.toolbar_rects, self.toolbar_sig = None, [], None
        self.ui_hover_until, self.ui_hover_name, self.ui_pressed = 0.0, None, None
        self.autohide = bool(st.get("autohide", True))      # 面板 / 卡片 / 工具条只在鼠标放到她身上时出来
        self.hover_box, self.hover_since, self.ui_on = None, None, False   # 见 poll_hover / set_hover_box
        self.hit_regions = []

        if self.expanded:
            self.render_panel_now()                          # 先画好面板, 窗口高度才算得对
        self.layout(first=True)
        root.update()
        if WINDOWS:
            try:
                self.layered = LayeredWindow(root)
            except Exception as e:
                log_error(f"layered window unavailable: {e!r}")
        self.photo = None                                    # 退回 Tk 自己画时, 画布上的图片(一层或两层)

        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_motion)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Double-Button-1>", self.on_double)
        if MACOS:           # Mac 上 Tk 把右键算成 2 号键; 只有一个键的触控板用 Control + 单击
            for seq in ("<Button-2>", "<Button-3>", "<Control-Button-1>"):
                c.bind(seq, self.on_right)
        else:
            c.bind("<Button-3>", self.on_right)
        c.bind("<MouseWheel>", self.on_wheel)
        c.bind("<Motion>", self.on_hover)
        c.bind("<Leave>", lambda e: setattr(self, "ui_hover_name", None))
        self.menu = PopupMenu(self)

        self.hidden = self.quitting = False                  # hidden: 藏到托盘里了
        try:
            icon = make_tray_icon(self.provider)
        except Exception as e:
            log_error(f"tray icon: {e!r}")
            icon = None
        # Windows: 右下角的托盘图标; Mac: 菜单栏右上角的图标(用法一样)
        tray_class = TrayIcon if WINDOWS else (pet_macos.MenuBarIcon if pet_macos else NoTray)
        try:
            self.tray = tray_class(icon, self.tray_menu)
        except Exception as e:
            log_error(f"tray: {e!r}")
            self.tray = NoTray()
        root.protocol("WM_DELETE_WINDOW", self.quit)        # 被别的程序要求关闭时也正常退出(会记住位置)
        if MACOS:
            self.mac_events()

        self.say(greeting(), 4)
        self.set_action("wave")
        self.tick()

    # ---------- Mac ----------
    def mac_window(self):
        """Mac: 先把窗口建出来, 去掉阴影、每个桌面都在, 再叠一层 CALayer 按 Retina 像素显示(见 pet_macos)。
        返回每个点对应几个像素; 叠不上就用 Tk 自己的图片显示(按 1 倍, Retina 屏上会糊一点)。
        环境变量 CLAUDE_PET_NO_LAYER=1 强制用 Tk 的图片, CLAUDE_PET_PIXEL_SCALE=2 强制按两倍画(排查问题用)。"""
        if MAC_IMPORT_ERROR:
            log_error(f"pet_macos: {MAC_IMPORT_ERROR}")
        if not pet_macos:
            return 1
        self.root.update()
        try:
            pet_macos.setup_window("Claude Pet")
        except Exception as e:
            log_error(f"mac window: {e!r}")
        if os.environ.get("CLAUDE_PET_NO_LAYER"):
            return 1
        try:
            info = pet_macos.screen_info()
            scale = max(1, min(3, int(os.environ.get("CLAUDE_PET_PIXEL_SCALE") or round(info[1] if info else 1))))
            self.surface = pet_macos.LayerSurface("Claude Pet", scale)
            return scale
        except Exception as e:
            log_error(f"mac layer: {e!r}")
            self.surface = None
            return 1

    def mac_events(self):
        """Mac: 再打开一次程序(双击图标、登录项、源码版再跑一次)= 叫她出来; Cmd+Q、注销、kill = 正常退出(记住位置)。"""
        ev = self.tray.events
        if self.tray.hwnd and pet_macos:
            try:
                pet_macos.hide_dock_icon()                   # 有菜单栏图标了, 程序坞里就不放图标
            except Exception as e:
                log_error(f"dock icon: {e!r}")
        self.root.createcommand("::tk::mac::ReopenApplication", lambda *a: ev.put("show"))
        self.root.createcommand("::tk::mac::Quit", lambda *a: ev.put("quit"))
        signal.signal(signal.SIGUSR1, lambda *a: ev.put("show"))
        signal.signal(signal.SIGTERM, lambda *a: ev.put("quit"))

    # ---------- 坐标: 屏幕像素 ↔ 窗口坐标 ----------
    def screen_area(self):
        """能站的范围(屏幕像素)。"""
        return tuple(int(round(v * self.ps)) for v in work_area(self.root))

    def pointer(self):
        """鼠标位置(屏幕像素)。"""
        mx, my = self.root.winfo_pointerxy()
        return mx * self.ps, my * self.ps

    def move_window(self, pos=None):
        x, y = pos if pos is not None else (int(self.x), int(self.y))
        self.root.geometry(f"+{int(x / self.ps)}+{int(y / self.ps)}")

    # ---------- 尺寸 ----------
    def layout(self, first=False):
        """窗口从上到下: 卡片/气泡/面板区 + 人物 + 工具条区。改大小或展开面板时脚的位置不动。"""
        k = self.k
        char_px = max(60, int(CHAR_HEIGHT * k * self.scale))
        if char_px != self.char_px:
            self.char_px = char_px
            self.cw, self.ch = self.provider.canvas(char_px)
            self.cache.clear()
            self.cache_bytes = 0
        top_area = int(84 * k)
        if self.expanded and self.panel_img is not None:
            top_area = max(top_area, self.panel_img.height - self.provider.head_top(self.char_px) + int(4 * k))
        tb = int(50 * k)
        ps = self.ps
        W = max(self.cw, int(272 * k))
        H = top_area + self.ch + tb
        W, H = -(-W // ps) * ps, -(-H // ps) * ps          # Mac: 窗口大小按点算, 凑成 ps 的整数倍
        self.ground = self.bottom - H
        if first:                                           # 站回上次的位置; 第一次运行才随便找个地方
            cx = self.saved_cx
            self.x = (cx - W / 2) if isinstance(cx, (int, float)) else \
                random.randint(self.left, max(self.left, self.right - W))
            self.y = self.ground
        else:
            feet, cx = self.y + self.pet_y + self.ch, self.x + self.W / 2
            self.x, self.y = cx - W / 2, min(feet - top_area - self.ch, self.ground)
        self.x = min(max(self.x, self.left), self.right - W)
        self.W, self.H = W, H
        self.pet_x, self.pet_y = (W - self.cw) // 2, top_area
        self.canvas.config(width=W // ps, height=H // ps)
        self.last_content = None
        self.root.geometry(f"{W // ps}x{H // ps}+{int(self.x / ps)}+{int(self.y / ps)}")

    def set_scale(self, s, announce=False):
        s = round(min(SCALE_MAX, max(SCALE_MIN, s)), 2)
        self.scale_target = s
        if abs(s - self.scale) < 0.01:
            return
        self.scale = s
        self.layout()
        self.save()
        if announce:
            self.say(f"{round(s * 100)}%", 1.2)

    def save(self):
        save_settings({"scale": self.scale, "follow": self.follow, "remind": self.remind_on,
                       "card": self.show_card, "lang": LANG, "wander": self.wander, "panel": self.expanded,
                       "autohide": self.autohide, "cx": round(self.x + self.W / 2)})

    # ---------- 动作 ----------
    def set_action(self, a, secs=None):
        self.action = a
        self.action_start = time.time()
        n, ms = self.provider.actions[a]
        if a in ONE_SHOT:
            self.action_until = self.action_start + n * ms * ONE_SHOT[a] / 1000
        else:
            self.action_until = self.action_start + (secs if secs is not None else 5)

    def next_action(self):
        if self.status_action and self.status_until and time.time() > self.status_until:
            self.status_action, self.status_until = None, None      # 状态演完了, 回到平时
        if self.status_action:
            a = self.status_action
            remain = (self.status_until - time.time()) if self.status_until else 30
            if a == "celebrate":
                self.status_action = "review"
                self.set_action("jump")
            elif a in CALM_STATUS:
                self.set_action("idle", max(1.0, min(30.0, remain)))
            else:
                self.set_action(a, max(1.0, min(30.0, remain)))
            return
        if self.action == "sleep":
            self.say(tr("slept"), 2.5)
        # 平时(Claude 没在忙)大多安安静静站着, 偶尔打个盹、挥挥手。
        # 不随机播工作 / 等待 / 看书 / 跳: 那几行图集帧会抖, 而且看着像 Claude 在忙或者在等你。
        table = [("idle", 86), ("run", 30 if self.wander else 0), ("sleep", 8), ("wave", 6)]   # 关了“到处走动”就不跑
        r = random.uniform(0, sum(w for _, w in table))
        for name, w in table:
            r -= w
            if r <= 0:
                break
        if name == "run":
            self.dir = random.choice((-1, 1))
            self.set_action("run", random.uniform(2, 6))
        elif name == "idle":
            self.set_action("idle", random.uniform(15, 40))
            if random.random() < 0.12:
                self.say(random.choice(tr("idle_lines")), 3)
        elif name == "sleep":
            self.set_action("sleep", random.uniform(20, 60))
        else:
            self.set_action(name)

    def status_text(self):
        if self.status_action:
            key = {"work": "hdr_work", "wait": "hdr_wait", "review": "hdr_review", "fail": "hdr_fail",
                   "celebrate": "hdr_done", "input": "hdr_input"}.get(self.status_action)
            return tr(key) if key else ""
        return f"{round(self.scale * 100)}%"

    # ---------- Claude Code 状态联动 ----------
    def poll_status(self, now):
        try:
            mt = os.path.getmtime(STATUS_FILE)
        except OSError:
            self.status_action = None
            return
        if now - mt > 900:
            self.status_action = None
            return
        if mt == self.status_mtime:
            return
        self.status_mtime = mt
        try:
            with open(STATUS_FILE, encoding="utf-8") as f:
                data = json.load(f)
            state = str(data.get("state", "")).lower()
            self.status_session = str(data.get("session", ""))
        except Exception:
            return
        act, text, dur = STATUS_MAP.get(state, (None, None, None))
        if act == self.status_action:
            return
        self.status_action = act
        self.status_until = now + dur if (act and dur) else None
        if act and not (self.dragging or self.falling):
            if text:
                self.say(tr(text), 4)
            self.next_action()

    # ---------- 任务进度 ----------
    def task_visible(self, sid, s, now):
        """要不要显示这个会话的任务: 做完的只亮 1 分钟; 没做完的 20 分钟没动静就收起(Claude 还在忙它除外)。"""
        items = s.get("items") if isinstance(s, dict) else None
        if not isinstance(items, list) or not items:
            return False
        age = now - s.get("updated", 0)
        if all(it.get("status") == "completed" for it in items):
            return age <= TASK_DONE_SECS
        busy = sid == self.status_session and self.status_action in ("work", "wait")
        return age <= TASK_IDLE_SECS or (busy and age <= TASK_FRESH_SECS)

    def poll_tasks(self, now):
        try:
            mt = os.path.getmtime(TASK_FILE)
        except OSError:
            self.task_sessions, self.task_info = {}, None
            return
        changed = mt != self.task_mtime
        if changed:
            try:
                with open(TASK_FILE, encoding="utf-8") as f:
                    sessions = json.load(f).get("sessions", {})
                self.task_sessions = sessions if isinstance(sessions, dict) else {}
                self.task_mtime = mt
            except Exception:
                changed = False                                 # 正在被写, 下一秒再读
        best = None                                             # 每秒都重新挑: 做完的过 1 分钟就要收起
        for sid, s in self.task_sessions.items():
            if self.task_visible(sid, s, now) and (best is None or s.get("updated", 0) > best[1].get("updated", 0)):
                best = (sid, s)
        if not best:
            self.task_info = None
            return
        sid, s = best
        items = s["items"]
        done = sum(1 for it in items if it.get("status") == "completed")
        cwd = str(s.get("cwd", ""))
        self.task_info = {
            "title": os.path.basename(cwd.rstrip("\\/"))[:16],     # 空的话显示时用“当前任务”
            "done": done, "total": len(items), "cwd": cwd, "updated": s.get("updated", 0), "items": items,
            "current": next((str(it.get("content", "")) for it in items if it.get("status") == "in_progress"), ""),
        }
        if not changed:
            return
        prev = self.task_seen.get(sid)
        self.task_seen[sid] = done
        if prev is not None and done > prev and not (self.dragging or self.falling):
            if done == len(items):
                self.say(tr("task_all_done", d=done, t=len(items)), 3.5)
            else:
                self.say(tr("task_step", d=done, t=len(items)), 2.5)

    def quota_estimate(self):
        s = self.usage.summary
        return (s or {}).get("est", {}).get("five_hour")

    def check_quota(self):
        """5 小时额度只剩 20% / 5% 时提醒一次(每个窗口每档只提醒一次)。"""
        e = self.quota_estimate()
        if not e or not e.get("resets_at"):
            return
        level = 95 if e["percent"] >= 95 else 80 if e["percent"] >= 80 else 0
        warned = getattr(self, "quota_warned", {})
        key = round(e["resets_at"] / 60)
        if level and warned.get(key, 0) < level:
            warned[key] = level
            self.quota_warned = warned
            left = f"{max(0.0, 100.0 - e['percent']):.0f}"
            self.say(tr("quota_almost", p=left) if level == 95 else tr("quota_low", p=left), 5)
            self.set_action("wait", 3)

    # ---------- 打开 Claude ----------
    def open_link(self, target, ok_text=None):
        try:
            open_target(target)
            if ok_text:
                self.say(ok_text, 2)
            return True
        except Exception as e:
            log_error(f"open {target!r}: {e!r}")
            self.say(tr("open_fail"), 3)
            return False

    def new_code_session(self, folder=None):
        url = "claude://code/new" + (f"?folder={quote(folder, safe='')}" if folder else "")
        self.open_link(url, tr("open_session"))
        self.set_action("wave")

    def new_chat(self):
        self.open_link("claude://claude.ai/new", tr("open_chat"))
        self.set_action("wave")

    def open_claude(self):
        if MACOS:                                           # 先按 bundle id 找 Claude 桌面版, 再按名字, 都不行就用链接
            for args in (["-b", MAC_CLAUDE_BUNDLE], ["-a", "Claude"]):
                try:
                    open_target(*args)
                    return
                except Exception:
                    pass
            self.open_link("claude://claude.ai/new")
            return
        try:
            os.startfile("shell:AppsFolder\\" + CLAUDE_APP_ID)
        except Exception:
            self.open_link("claude://claude.ai/new")

    def open_usage(self):
        self.open_link(USAGE_URL, tr("open_usage"))

    # ---------- 气泡 ----------
    def say(self, text, secs=3.5):
        if not text:
            return
        self.bubble_text = text
        self.bubble_img = render_bubble(text, self.k)
        self.bubble_until = time.time() + secs

    # ---------- 画面 ----------
    def frame_key(self, now):
        a = self.action
        n, ms = self.provider.actions[a]
        i = int((now - self.action_start) * 1000 // ms)
        if a == "jump":
            i = min(i, n - 1)
        look = self.look_dir if a == "idle" else None
        if a == "idle" and getattr(self.provider, "steady_idle", False):
            i = 0                                 # 图集: 待机站定不轮播(见 AtlasArt.steady_idle)
        elif look is not None:
            i = (i // 3) * 3                      # 看鼠标时少做几帧, 省内存
        blink = now < self.blink_until and a in ("idle", "wait", "review", "work")
        return (a, i % n, look, blink, a == "run" and self.dir < 0)

    def get_frame(self, key):
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        a, i, look, blink, mirror = key
        img = self.provider.frame(a, i, look, blink, mirror, self.char_px)
        self.cache[key] = img
        self.cache_bytes += img.width * img.height * 4
        while self.cache_bytes > CACHE_BYTES and len(self.cache) > 1:
            _, old = self.cache.popitem(last=False)
            self.cache_bytes -= old.width * old.height * 4
        return img

    def draw_zzz(self, img, n):
        """图集里没有睡觉的 Zzz, 这里补画。"""
        d = ImageDraw.Draw(img)
        x0 = self.pet_x + self.cw * 0.80
        y0 = self.pet_y + self.provider.head_top(self.char_px) + self.char_px * 0.01
        for j in range(n):
            f = get_font(max(9, round((11 + 4 * j) * self.k)))
            d.text((x0 + j * 11 * self.k, y0 - j * 14 * self.k), "z" if j < 2 else "Z", font=f, fill=rgb(C_MUTED))

    # ---------- 悬浮界面 ----------
    def ui_hovered(self, now):
        """鼠标在她(或已经出来的界面)上, 或者右键菜单开着 / 正按着按钮。"""
        return now < self.ui_hover_until or self.menu.win is not None or self.ui_pressed is not None

    def ui_shown(self, now):
        """面板 / 卡片现在出不出来: 自动隐藏时只在鼠标放到她身上时出来。"""
        return not self.autohide or self.ui_hovered(now)

    def toolbar_visible(self, now):
        return self.ui_hovered(now) or (self.expanded and not self.autohide)

    def card_content(self, now):
        """头顶任务卡片的内容: (图标, 标题, 说明); 没有要显示的返回 None。"""
        if not self.show_card or self.expanded or not self.ui_shown(now):
            return None
        t, st = self.task_info, self.status_action
        title = (t["title"] or tr("task_default")) if t else "Claude"
        if st == "wait":
            return ("wait", title, tr("card_wait"))
        if st == "fail":
            return ("fail", title, tr("card_fail"))
        if not t:                                           # 做完 1 分钟 / 20 分钟没动静的任务已经收起了(见 task_visible)
            return ("work", title, tr("card_working")) if st == "work" else None
        if t["total"] and t["done"] >= t["total"]:
            return ("done", title, tr("card_all_done", n=t["total"]))
        return ("work", title, f"{t['done']}/{t['total']} · {t['current'] or tr('card_in_progress')}")

    def panel_signature(self):
        t, s = self.task_info, self.usage.summary or {}
        tsig = (t["title"], t["done"], t["total"],
                tuple((it.get("content"), it.get("status")) for it in t.get("items", []))) if t else None
        est = s.get("est") or {}
        esig = tuple((name, round(v["percent"]), v.get("resets_at") and round(v["resets_at"] / 60))
                     for name, v in sorted(est.items()))
        return (LANG, tsig, esig, None if est else s.get("today", {}).get("tokens"))

    def render_panel_now(self):
        s = self.usage.summary or {}
        self.panel_img, self.panel_rects = render_panel(self.task_info, s.get("est"), s.get("today"), self.k)
        self.panel_sig = self.panel_signature()

    def overlay_state(self, now):
        """按需重画卡片 / 工具条 / 面板(内容没变就用缓存), 返回它们的签名。"""
        cc = self.card_content(now)
        if cc != self.card_sig:
            self.card_sig = cc
            self.card_img = render_card(*cc, self.k) if cc else None
        visible = self.toolbar_visible(now)
        e = self.quota_estimate()
        left = max(0.0, 100.0 - e["percent"]) if e else None      # 工具条上显示还剩多少
        badge = (f"{left:.0f}%", left <= 20) if e else None
        tsig = (self.expanded, self.ui_hover_name if visible else None, badge)
        if tsig != self.toolbar_sig:
            self.toolbar_sig = tsig
            self.toolbar_img, self.toolbar_rects = render_toolbar(self.expanded, tsig[1], badge, self.k)
        if self.expanded and self.panel_signature() != self.panel_sig:
            old_h = self.panel_img.height if self.panel_img is not None else None
            self.render_panel_now()
            if self.panel_img.height != old_h:
                self.layout()
        panel_on = self.expanded and self.ui_shown(now)              # 收着时窗口照样留着面板的位置, 只是不画
        return (cc, tsig if visible else None, self.panel_sig if panel_on else None)

    def toggle_panel(self):
        self.expanded = not self.expanded
        if self.expanded:
            self.render_panel_now()
            if time.time() - self.usage.last_scan > 15:
                self.usage.refresh_async()
        else:
            self.panel_img, self.panel_rects, self.panel_sig = None, [], None
        self.layout()
        self.save()                                          # 记住展开/收起, 重启后照旧

    def hit_test(self, x, y):
        for name, (x0, y0, x1, y1) in reversed(self.hit_regions):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name
        return None

    def ui_action(self, name):
        actions = {"new": self.new_code_session, "usage": self.open_usage, "expand": self.toggle_panel,
                   "card": self.open_claude, "chat": self.new_chat, "open": self.open_claude,
                   "usage_page": self.open_usage}
        if name in actions:
            actions[name]()

    def on_hover(self, e):
        self.ui_hover_name = self.hit_test(e.x * self.ps, e.y * self.ps)   # 只管按钮高亮; 界面出不出来看 poll_hover

    def poll_hover(self, now):
        """每一帧看鼠标在不在她身上(不靠鼠标事件, 鼠标停着不动也算): 停 HOVER_SHOW_SECS 后叫出界面;
        界面出来以后在界面上也算, 离开 HOVER_HIDE_SECS 后收起。"""
        box = self.hover_box
        mx, my = self.pointer()
        x, y = mx - self.x, my - self.y
        if MACOS and not self.ui_pressed:                     # Mac: 程序不在前台时收不到移动事件, 按钮高亮也靠这里
            self.ui_hover_name = self.hit_test(x, y)
        if box is None or not (box[0] <= x <= box[2] and box[1] <= y <= box[3]):
            self.hover_since = None
            return
        if self.hover_since is None:
            self.hover_since = now
        if self.ui_on or now - self.hover_since >= HOVER_SHOW_SECS:
            self.ui_hover_until = now + HOVER_HIDE_SECS

    def set_hover_box(self, img, frame):
        """算“鼠标在她身上”的范围(窗口坐标): 界面收着时只算人物本身;
        界面出来后算整块(面板 + 人物 + 工具条), 鼠标从她身上移到按钮的路上不会收起。"""
        if img is not None:
            bb, pad = img.getbbox(), 10 * self.k
        else:
            fb, pad = frame.getbbox(), 4 * self.k
            bb = (fb[0] + self.pet_x, fb[1] + self.pet_y, fb[2] + self.pet_x, fb[3] + self.pet_y) if fb else None
        self.hover_box = (bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad) if bb else None
        self.ui_on = img is not None

    def present(self, now):
        ui = self.overlay_state(now)
        key = self.frame_key(now)
        bub = self.bubble_img if now < self.bubble_until else None
        zz = int(now * 2) % 4 if self.action == "sleep" and isinstance(self.provider, AtlasArt) else None
        content = (key, id(bub) if bub is not None else None, zz, ui)
        pos = (int(self.x), int(self.y))
        if content != self.last_content:
            img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
            frame = self.get_frame(key)
            img.alpha_composite(frame, (self.pet_x, self.pet_y))
            if zz:
                self.draw_zzz(img, zz)
            regions = []
            top, top_rects, top_name = None, [], None
            if ui[2] is not None and self.panel_img is not None:
                top, top_rects = self.panel_img, self.panel_rects
            elif bub is not None:
                top = bub
            elif self.card_img is not None:
                top, top_name = self.card_img, "card"
            if top is not None:
                tx = (self.W - top.width) // 2
                ty = max(0, self.pet_y + self.provider.head_top(self.char_px) - top.height + int(6 * self.k))
                img.alpha_composite(top, (tx, ty))
                regions += [(n, (tx + a, ty + b, tx + c, ty + d)) for n, (a, b, c, d) in top_rects]
                if top_name:
                    m = round(9 * self.k)
                    regions.append((top_name, (tx + m, ty + m, tx + top.width - m, ty + top.height - m)))
            if ui[1] is not None and self.toolbar_img is not None:
                tx, ty = (self.W - self.toolbar_img.width) // 2, self.H - self.toolbar_img.height
                img.alpha_composite(self.toolbar_img, (tx, ty))
                regions += [(n, (tx + a, ty + b, tx + c, ty + d)) for n, (a, b, c, d) in self.toolbar_rects]
            self.hit_regions = regions
            self.set_hover_box(img if any(v is not None for v in ui) else None, frame)
            self.show(img, pos)
            self.last_content = content
        elif pos != self.last_pos:
            self.move_window(pos)
        self.last_pos = pos

    def show(self, img, pos):
        moved = pos != self.last_pos
        if self.surface is not None:                        # Mac: 叠在窗口上的 CALayer, 按 Retina 像素显示
            try:
                ok = self.surface.show(img)
            except Exception as e:
                ok = False
                log_error(f"layer show: {e!r}")
            if ok:
                if moved:
                    self.move_window(pos)
                return
            log_error("CALayer failed, falling back to Tk image")
            self.surface = None
        if self.layered is not None:
            if self.layered.show(img, *pos):
                if moved:
                    self.move_window(pos)
                return
            log_error("UpdateLayeredWindow failed, falling back to color-key window")
            self.layered = None
            self.root.attributes("-transparentcolor", "#ff00ff")
            self.canvas.config(bg="#ff00ff")
        # Tk 自己画: 边缘按一半透明度切齐
        if MACOS and self.ps > 1:                           # Tk 在 Mac 上按点画图, Retina 屏上先缩到一倍(会糊一点)
            img = img.resize((img.width // self.ps, img.height // self.ps), Image.LANCZOS)
        mask = img.getchannel("A").point(lambda v: 255 if v >= 128 else 0, "1")
        hard = img.copy()
        hard.putalpha(mask)
        if MACOS:
            # Tk 在 Mac 上把图片按 SourceAtop 画进窗口: 只画在已经不透明的地方, 透明窗口上直接画什么都看不见。
            # 所以先垫一张同样形状的黑白位图(位图照常画), 图片再画在上面
            buf = io.BytesIO()
            mask.save(buf, "XBM")
            base = tk.BitmapImage(master=self.root, data=buf.getvalue().decode("ascii"), foreground=C_TEXT)
            buf = io.BytesIO()
            hard.save(buf, "PNG", compress_level=1)
            self.photo = [base, tk.PhotoImage(master=self.root, data=base64.b64encode(buf.getvalue()).decode("ascii"))]
        else:
            from PIL import ImageTk
            self.photo = [ImageTk.PhotoImage(hard)]
        self.canvas.delete("all")
        for im in self.photo:                               # 按顺序叠: 先画的在下面
            self.canvas.create_image(0, 0, anchor="nw", image=im)
        self.move_window(pos)

    # ---------- 主循环 ----------
    def tick(self):
        try:
            self.tray_events()
            self.update(time.time())
            if not self.hidden:
                self.present(time.time())
            self.tray.set_tip(self.tray_tip())
        except Exception as e:
            log_error(f"tick: {e!r}")
        self.root.after(200 if self.hidden else TICK_MS, self.tick)     # 藏着时不用画, 慢点转

    def update(self, now):
        if now >= self.next_status_poll:
            self.next_status_poll = now + 1.0
            self.poll_status(now)
            self.poll_tasks(now)
        if now >= self.next_usage_scan:
            self.next_usage_scan = now + 60
            self.usage.refresh_async()
            if not self.hidden:
                self.check_quota()                           # 藏着时先不提醒, 出来以后再说
        if self.hidden:
            return                                           # 藏着时只跟着状态和用量走, 不动也不画
        self.anim_tick += 1
        if now >= self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + random.uniform(2.5, 6.0)
        self.update_look(now)
        self.poll_hover(now)
        if MACOS:
            self.menu.poll(now)

        u = self.char_px / 190.0
        if self.dragging:
            pass
        elif self.falling:
            self.vy += 2.2 * u
            self.y += self.vy
            if self.y >= self.ground:
                self.y, self.vy, self.falling = self.ground, 0.0, False
                if self.ground - self.fall_from > 260 * self.k:
                    self.set_action("dizzy")
                    self.say(tr("dizzy"), 2.5)
                else:
                    self.set_action("idle", 3)
                    self.say(tr("landed"), 2)
        else:
            if self.action == "run":
                self.x += self.dir * 2.4 * u
                if self.x <= self.left:
                    self.x, self.dir = self.left, 1
                elif self.x >= self.right - self.W:
                    self.x, self.dir = self.right - self.W, -1
            if now >= self.action_until:
                self.next_action()

        if self.bubble_until and now > self.bubble_until:
            self.bubble_until, self.bubble_text = 0.0, None

        if self.remind_on and not self.status_action:
            if now - self.last_water > WATER_EVERY:
                self.last_water = now
                self.set_action("wave")
                self.say(tr("water"), 8)
            elif now - self.last_stand > STAND_EVERY:
                self.last_stand = now
                self.set_action("wave")
                self.say(tr("stand"), 8)

        if self.anim_tick % 75 == 0:
            self.root.attributes("-topmost", True)

    def update_look(self, now):
        """待机时眼睛一直跟着鼠标(鼠标停下也接着看那儿)。图集里 16 个方向是同一张画, 只有眼睛和头在转, 换方向不会抖;
        鼠标在她脸上、或者正好在两个方向中间时不换, 免得来回跳。关了“眼睛跟着鼠标”就正脸站着不动。"""
        if not self.follow or self.action != "idle":
            self.look_dir = None
            return
        mx, my = self.pointer()
        hx = self.x + self.W / 2
        hy = self.y + self.pet_y + self.provider.head_top(self.char_px) + self.char_px * 0.22
        dx, dy = mx - hx, my - hy
        cur = self.look_dir
        if cur is not None and math.hypot(dx, dy) < 40 * self.k:
            return
        ang = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
        if cur is not None and abs((ang - cur * 22.5 + 180) % 360 - 180) <= 11.25 + 4:
            return
        self.look_dir = int(round(ang / 22.5)) % 16

    # ---------- 交互 ----------
    # 事件里的坐标是窗口坐标(Mac 上是点), 乘 ps 换成屏幕像素
    def on_press(self, e):
        self.menu.close()
        ps = self.ps
        hit = self.hit_test(e.x * ps, e.y * ps)
        if hit:                                   # 点在卡片 / 工具条 / 面板按钮上
            self.ui_pressed = hit
            return
        self.mouse_down, self.drag_moved = True, False
        self.press = (e.x_root * ps, e.y_root * ps)
        self.off = (e.x_root * ps - self.x, e.y_root * ps - self.y)

    def on_motion(self, e):
        if not self.mouse_down:
            return
        ps = self.ps
        rx, ry = e.x_root * ps, e.y_root * ps
        if not self.drag_moved and (abs(rx - self.press[0]) > 5 * ps or abs(ry - self.press[1]) > 5 * ps):
            self.drag_moved = self.dragging = True
            self.falling = False
            self.set_action("drag", 10 ** 6)
        if self.dragging:
            self.x = min(max(rx - self.off[0], self.left), self.right - self.W)
            self.y = min(ry - self.off[1], self.ground)
            self.move_window()
            self.last_pos = (int(self.x), int(self.y))

    def on_release(self, e):
        self.mouse_down = False
        if self.ui_pressed:
            name, self.ui_pressed = self.ui_pressed, None
            if self.hit_test(e.x * self.ps, e.y * self.ps) == name:
                self.ui_action(name)
            return
        if self.ignore_release:
            self.ignore_release = False
            return
        if self.dragging:
            self.dragging = False
            if self.y < self.ground - 4:
                self.falling, self.vy, self.fall_from = True, 0.0, self.y
                self.set_action("fall", 10 ** 6)
                self.say(tr("whoa"), 1.5)
            else:
                self.set_action("idle", 3)
            self.save()                                     # 记住拖到的位置, 下次开机还站这儿
            return
        if self.click_job:
            self.root.after_cancel(self.click_job)
        self.click_job = self.root.after(230, self.on_single_click)

    def on_single_click(self):
        self.click_job = None
        if self.action == "sleep":
            self.say(random.choice(tr("wake_lines")), 3)
        else:
            self.say(random.choice(tr("click_lines")), 3)
        self.set_action("wave")

    def on_double(self, e):
        if self.hit_test(e.x * self.ps, e.y * self.ps):     # 双击按钮只算一次点击
            self.ignore_release = True
            return
        if self.click_job:
            self.root.after_cancel(self.click_job)
            self.click_job = None
        self.ignore_release = True
        self.set_action("jump")
        self.say(tr("hup"), 1.5)

    def on_right(self, e):
        if e.num == 1:                            # Mac 的 Control + 单击: 松手时别再算一次单击
            self.ignore_release = True
            self.mouse_down = False
        if time.time() - self.usage.last_scan > 15:
            self.usage.refresh_async()
        self.menu.show(e.x_root, e.y_root)                  # 菜单按窗口坐标摆, 不用换算

    def on_wheel(self, e):
        if not e.delta:
            return
        if MACOS:                                 # 触控板一划会来一长串滚动事件: 0.3 秒里只算一下
            now = time.time()
            if now - self.wheel_at < 0.3:
                return
            self.wheel_at = now
        step = 0.1 if e.delta > 0 else -0.1
        self.scale_target = min(SCALE_MAX, max(SCALE_MIN, self.scale_target + step))
        if self.scale_job:
            self.root.after_cancel(self.scale_job)
        self.scale_job = self.root.after(150, lambda: self.set_scale(self.scale_target, True))

    def menu_rows(self):
        """右键菜单只放设置; 任务、额度、新建会话都在悬浮工具条和详细面板里。"""
        sleeping = self.action == "sleep"
        return [
            ("pills", tr("m_play"), [(tr("m_talk"), self.chat, False),
                                     (tr("m_wave"), lambda: self.set_action("wave"), False),
                                     (tr("m_jump"), lambda: (self.set_action("jump"), self.say(tr("hup"), 1.5)),
                                      False)], False),
            ("item", tr("m_wake") if sleeping else tr("m_sleep"), self.toggle_sleep),
            ("sep",),
            ("pills", tr("m_size"), [(tr(n), (lambda s=s: self.set_scale(s)), abs(self.scale - s) < 0.05)
                                     for n, s in SIZE_PRESETS], True),
            ("pills", tr("m_lang"), [(name, (lambda c=code: self.set_language(c)), LANG == code)
                                     for code, name in LANGS], True),
            ("toggle", tr("m_autohide"), lambda: self.autohide, self.toggle_autohide),
            ("toggle", tr("m_card"), lambda: self.show_card, self.toggle_card),
            ("toggle", tr("m_follow"), lambda: self.follow, self.toggle_follow),
            ("toggle", tr("m_wander"), lambda: self.wander, self.toggle_wander),
            ("toggle", tr("m_remind"), lambda: self.remind_on, self.toggle_remind),
            ("sep",),
            ("toggle", tr("m_connect"), hooks_connected, self.toggle_hooks),
            ("toggle", tr("m_autostart"), autostart_on, self.toggle_autostart),
            ("sep",),
            *([("item", tr("m_hide"), self.hide)] if self.tray.hwnd else []),   # 没有托盘就别藏, 免得叫不回来
            ("item", tr("m_quit"), self.quit, True),
        ]

    def set_language(self, code):
        """切换界面语言: 菜单马上换(菜单会重画), 卡片和面板下一帧按新语言重画。"""
        if code == LANG:
            return
        set_lang(code)
        self.save()
        self.say(tr("lang_set"), 2.5)

    def toggle_card(self):
        self.show_card = not self.show_card
        self.save()

    def toggle_hooks(self):
        on = not hooks_connected()
        if on and app_needs_move():                         # 写进去的路径下次就没了, 先请用户把她挪进“应用程序”
            self.say(tr("move_first"), 5)
            return
        err = set_hooks(on)
        self.say(tr(err) if err else tr("hooks_on" if on else "hooks_off"), 4)

    def toggle_autostart(self):
        on = not autostart_on()
        if on and app_needs_move():
            self.say(tr("move_first"), 5)
            return
        ok = set_autostart(on)
        self.say(tr("autostart_on" if on else "autostart_off") if ok else tr("autostart_fail"), 3)

    def toggle_autohide(self):
        self.autohide = not self.autohide
        self.save()

    def chat(self):
        r, s, e = random.random(), self.usage.summary, self.quota_estimate()
        if e and r < 0.25:
            self.say(tr("chat_quota", p=f"{max(0.0, 100.0 - e['percent']):.0f}"), 3)
        elif s and r < 0.25:
            self.say(tr("chat_today", n=fmt_tokens(s["today"]["tokens"])), 3)
        elif r < 0.45:
            self.say(tr("chat_time", t=f"{datetime.now():%H:%M}"), 3)
        else:
            self.say(random.choice(tr("click_lines") + tr("idle_lines")), 3)
        self.set_action("eat" if random.random() < 0.3 else "wave")

    def toggle_sleep(self):
        if self.action == "sleep":
            self.say(random.choice(tr("wake_lines")), 3)
            self.set_action("idle", 3)
        else:
            self.say(tr("night"), 2)
            self.set_action("sleep", 60)

    def toggle_follow(self):
        self.follow = not self.follow
        self.save()

    def toggle_wander(self):
        self.wander = not self.wander
        if not self.wander and self.action == "run":
            self.set_action("idle", 3)                       # 正在跑就停下
        self.save()

    def toggle_remind(self):
        self.remind_on = not self.remind_on
        self.last_water = self.last_stand = time.time()
        self.save()

    # ---------- 藏到托盘 ----------
    def hide(self):
        """窗口收起来, 只留右下角的托盘图标; 单击图标(或再打开一次程序)她就回来。"""
        if self.hidden or self.quitting:
            return
        self.menu.close()
        self.hidden = True
        self.dragging = self.mouse_down = False
        self.ui_pressed, self.ui_hover_until, self.hover_since = None, 0.0, None
        self.root.withdraw()

    def show_pet(self):
        if not self.hidden or self.quitting:
            return
        self.hidden = False
        self.left, self.top, self.right, self.bottom = self.screen_area()   # 藏着时任务栏 / 分辨率可能变了
        self.layout()
        self.last_water = self.last_stand = time.time()      # 回来后提醒重新计时
        self.set_action("wave")
        self.say(tr("back"), 2.5)
        self.present(time.time())                            # 先画好这一帧再露面, 不会闪一下旧画面
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def tray_events(self):
        while True:
            try:
                ev = self.tray.events.get_nowait()
            except queue.Empty:
                return
            if ev == "toggle":
                self.show_pet() if self.hidden else self.hide()
            elif ev == "show":
                self.show_pet()
            elif ev == "hide":
                self.hide()
            elif ev == "quit":
                self.quit()

    def tray_menu(self):
        """托盘图标的右键菜单(在托盘线程里调用, 只读状态)。"""
        first = ("show", tr("tray_show")) if self.hidden else ("hide", tr("tray_hide"))
        return [first, None, ("quit", tr("m_quit"))]

    def tray_tip(self):
        """鼠标停在托盘图标上时的提示: 名字 · 状态 / 任务进度 / 额度 / 单击做什么。"""
        head = tr("tray_name")
        st = self.status_text() if self.status_action else ""
        lines = [f"{head} · {st}" if st else head]
        t = self.task_info
        if t and t["total"]:
            lines.append(f"{t['title'] or tr('task_default')} · {t['done']}/{t['total']}")
        e = self.quota_estimate()
        if e:
            lines.append(tr("tray_left", p=f"{max(0.0, 100.0 - e['percent']):.0f}"))
        if not MACOS:                                        # Mac 的菜单栏图标一点就出菜单, 没有“单击显示”
            lines.append(tr("tray_click_show") if self.hidden else tr("tray_click_hide"))
        return "\n".join(lines)

    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        self.menu.close()
        self.save()
        self.say(tr("bye"), 1)
        self.set_action("wave")
        self.root.after(0 if self.hidden else 800, self.root.destroy)

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self.tray.stop()                                 # 拿掉托盘图标, 不留空壳


def already_running():
    """同一时间只开一只: 开机自启的和手动打开的不会重复。
    Windows 用命名互斥锁; Mac 锁住 ~/Library/Caches 里的一个文件(里面写着 pid, 第二只靠它叫第一只出来)。"""
    if not WINDOWS:
        import fcntl
        try:
            os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
            fd = os.open(LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o644)
        except OSError:
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return True
        except OSError:
            os.close(fd)
            return False
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        globals()["_LOCK_FD"] = fd                           # 一直开着, 进程退出时系统自动解锁
        return False
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = wt.HANDLE
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
        globals()["_MUTEX"] = k32.CreateMutexW(None, False, "Local\\ClaudeDesktopPet")
        return k32.GetLastError() == 183                     # ERROR_ALREADY_EXISTS
    except Exception:
        return False


if __name__ == "__main__":
    if already_running():
        show_running_pet()                                   # 再打开一次 = 叫藏起来的她出来
        raise SystemExit(0)
    try:
        Pet().run()
    except Exception as e:
        log_error(f"fatal: {e!r}")
        raise
