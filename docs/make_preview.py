"""重新生成 README 里的预览图: 左边是平时(只有她 + 一个气泡), 右边是鼠标放上去以后(详细面板 + 工具条)。
任务和额度都是假的演示数据。在屏幕外开桌宠: 不显示窗口, 不加托盘, 不改设置, 不读对话记录。
用法(在仓库文件夹里):
    py docs/make_preview.py       英文界面 → docs/preview.png (README.md 用)
    py docs/make_preview.py zh    中文界面 → docs/preview.zh-CN.png (README.zh-CN.md 用)"""
import os
import queue
import sys
import time

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import desktop_pet as dp  # noqa: E402

LANG = sys.argv[1] if len(sys.argv) > 1 else "en"
if LANG not in ("en", "zh"):
    sys.exit("用法: py docs/make_preview.py [en|zh]")
OUT = os.path.join(HERE, "preview.png" if LANG == "en" else "preview.zh-CN.png")
DEMO = {  # 假任务: 标题和四个步骤
    "en": ("Travel photos", ["Sort by date", "Delete blurry shots", "Pick 3 per place", "Make a photo album"]),
    "zh": ("旅行照片", ["按日期分好文件夹", "删掉重复和拍糊的", "每个地方挑三张", "做成相册网页"]),
}


class DummyTray:
    def __init__(self, *a, **k):
        self.hwnd, self.events = None, queue.SimpleQueue()

    def set_tip(self, t):
        pass

    def stop(self):
        pass


dp.set_lang(LANG)
dp.work_area = lambda root: (-7000, -3000, -4000, -1200)          # 窗口放在屏幕外
dp.save_settings = lambda d: None
dp.TrayIcon = DummyTray
dp.make_tray_icon = lambda prov: None
dp.load_settings = lambda: {"scale": 1.0, "follow": False, "remind": False, "card": True, "lang": LANG,
                            "wander": False, "panel": True, "autohide": True}
dp.LocalUsage.refresh_async = lambda self: None          # 不读真的对话记录, 额度用下面的假数据
orig_say = dp.Pet.say
dp.Pet.say = lambda self, text, secs=3.5: None          # 先不让她自己冒气泡

p = dp.Pet()
now = time.time()
p.poll_tasks = lambda now: None
p.poll_status = lambda now: None
p.status_action = None
title, names = DEMO[LANG]
steps = list(zip(names, ["completed", "completed", "in_progress", "pending"]))
p.task_info = {"title": title, "done": 2, "total": 4, "cwd": "", "updated": now, "current": steps[2][0],
               "items": [{"content": c, "status": s} for c, s in steps]}
p.usage.summary = {"today": {"tokens": 2_350_000, "requests": 120, "cache": 0},
                   "h5": {"tokens": 900_000, "requests": 40, "cache": 0},
                   "week": {"tokens": 9_800_000, "requests": 600, "cache": 0},
                   "est": {"five_hour": {"percent": 38.0, "resets_at": now + 2 * 3600 + 25 * 60, "calibrated_at": now},
                           "seven_day": {"percent": 15.0, "resets_at": now + 4 * 86400 + 5 * 3600,
                                         "calibrated_at": now}},
                   "time": now}
shots = []
real_show = p.show
p.show = lambda img, pos: (shots.append(img.copy()), real_show(img, pos))
POINTER = [(0, 0)]
p.root.winfo_pointerxy = lambda: POINTER[0]                # 假的鼠标位置, 不动真鼠标


def pump(secs):
    end = time.time() + secs
    while time.time() < end:
        p.root.update()
        time.sleep(0.01)


POINTER[0] = (int(p.x) - 600, int(p.y) - 600)          # 鼠标不在她身上
pump(0.8)
dp.Pet.say = orig_say
p.say(dp.TEXT[LANG]["click_lines"][0], 10)
pump(0.4)
plain = shots[-1]
p.bubble_until = 0
pump(0.3)
cur = (round(p.W / 2 + p.ch * 0.08), round(p.pet_y + p.ch * 0.62))   # 鼠标放到她身上(窗口里的坐标)
POINTER[0] = (int(p.x + cur[0]), int(p.y + cur[1]))
pump(1.0)
hover = shots[-1]
p.root.destroy()

# ---- 拼图: 两张截图裁成一样大, 放在暖色渐变背景上, 中间一个箭头, 右边画个鼠标指针 ----
b1, b2 = plain.getbbox(), hover.getbbox()
pad = 26
crop = (min(b1[0], b2[0]) - pad, min(b1[1], b2[1]) - pad, max(b1[2], b2[2]) + pad, max(b1[3], b2[3]) + pad)
a, b = plain.crop(crop), hover.crop(crop)
gap, margin = 90, 30
W, H = margin * 2 + a.width * 2 + gap, margin * 2 + a.height
top, bottom = (251, 247, 241), (239, 229, 215)
grad = Image.new("RGBA", (1, H))
for y in range(H):
    t = y / (H - 1)
    grad.putpixel((0, y), tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))
bg = grad.resize((W, H))
bg.alpha_composite(a, (margin, margin))
bx = margin + a.width + gap
bg.alpha_composite(b, (bx, margin))

d = ImageDraw.Draw(bg)
col = (190, 160, 138, 255)
ym = margin + a.height * 0.55
x0, x1 = margin + a.width + 18, bx - 18
d.line([(x0, ym), (x1 - 12, ym)], fill=col, width=5)
d.polygon([(x1, ym), (x1 - 16, ym - 11), (x1 - 16, ym + 11)], fill=col)

cx, cy = bx + cur[0] - crop[0], margin + cur[1] - crop[1]   # 经典箭头指针
s = 1.3
arrow = [(0, 0), (0, 17), (4.2, 13.2), (7.2, 20), (10.2, 18.7), (7.3, 12.2), (12.5, 12.2)]
d.polygon([(cx + x * s, cy + y * s) for x, y in arrow], fill=(255, 255, 255, 255), outline=(30, 30, 30, 255), width=2)

bg.convert("RGB").save(OUT, optimize=True)
print("saved", OUT, bg.size)
