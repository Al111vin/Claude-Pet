"""macOS 自检: 在 GitHub Actions 的 Mac 上跑(见 .github/workflows/macos.yml)。

结果用注释(annotation)报告: 公开仓库的注释不用登录就能从 GitHub API 读到(任务日志要登录才能看)。
每一步最后有一条 "summary <检查名>" 的 notice 列出所有结果; 截图压成 JPEG、base64 分段放在
"img <检查名> <图名> 1/2" 这样的 notice 里(同一步里的 notice 别超过 10 条)。

    python .github/scripts/macos_check.py lint                     pyflakes(有未定义的名字算失败)
    python .github/scripts/macos_check.py source                   源码版: 字体、两个开关、真的开一只桌宠
    python .github/scripts/macos_check.py app "dist/Claude Pet.app"  打包版: 包结构、签名、钩子程序、启动 / 第二只 / 退出
    python .github/scripts/macos_check.py version                  打印版本号(压缩包的名字用)

CLAUDE_PET_PIXEL_SCALE / CLAUDE_PET_NO_LAYER 环境变量原样交给桌宠(见 desktop_pet.Pet.mac_window)。
都在临时的 HOME 里跑, 不碰真的 ~/.claude、设置和登录启动项。
"""
import base64
import ctypes
import hashlib
import io
import json
import os
import platform
import plistlib
import re
import signal
import subprocess
import sys
import tempfile
import time
import traceback

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(REPO, "check-output")
CHUNK = 40000                       # 每条 notice 放多少个 base64 字符
BUNDLE_ID = "io.github.al111vin.claudepet"
# 钩子的测试输入: 一次 TodoWrite(写任务进度), 桌宠的面板里就有任务可看
HOOK_INPUT = {"session_id": "ci-check", "cwd": "/tmp/Travel photos", "tool_name": "TodoWrite",
              "tool_input": {"todos": [{"content": "Sort by date", "status": "completed"},
                                       {"content": "Pick 3 per place", "status": "in_progress"},
                                       {"content": "Make a photo album", "status": "pending"}]}}


# ---------------- 注释 ----------------
def _esc(s):
    return str(s).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotate(kind, title, msg):
    title = _esc(title).replace(":", "%3A").replace(",", "%2C")
    print(f"::{kind} title={title}::{_esc(msg)}", flush=True)


class Report:
    def __init__(self, name):
        self.name, self.lines, self.failed, self.notices = name, [], [], 0
        os.makedirs(OUT, exist_ok=True)

    def info(self, text):
        self.lines.append(f"     {text}")
        print("INFO", text, flush=True)

    def check(self, label, ok, detail=""):
        ok = bool(ok)
        line = f"{'PASS' if ok else 'FAIL'} {label}" + (f" | {detail}" if detail not in ("", None) else "")
        self.lines.append(line)
        print(line, flush=True)
        if not ok:
            self.failed.append(label)
            if len(self.failed) <= 8:
                annotate("error", f"{self.name}: {label}", str(detail)[:3000] or label)
        return ok

    def crash(self, where):
        self.check(f"crashed in {where}", False, traceback.format_exc()[-3000:])

    def image(self, label, img, max_side=900, quality=68):
        img = img.convert("RGB")
        img.save(os.path.join(OUT, f"{self.name}-{label}.png"))
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality, optimize=True)
        data = base64.b64encode(buf.getvalue()).decode()
        parts = [data[i:i + CHUNK] for i in range(0, len(data), CHUNK)]
        if self.notices + len(parts) > 8:                       # 留一条给 summary
            self.info(f"image {label} not sent ({len(parts)} parts, too many notices)")
            return
        for i, part in enumerate(parts):
            annotate("notice", f"img {self.name} {label} {i + 1}/{len(parts)}", part)
        self.notices += len(parts)
        self.info(f"image {label}: {img.size[0]}x{img.size[1]}, {len(data)} chars, "
                  f"md5 {hashlib.md5(data.encode()).hexdigest()}")

    def finish(self):
        head = f"{self.name}: " + (f"{len(self.failed)} FAILED" if self.failed else "all passed")
        text = head + "\n" + "\n".join(self.lines)
        with open(os.path.join(OUT, f"{self.name}.txt"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        annotate("notice", f"summary {self.name}", text[:60000])
        return 1 if self.failed else 0


# ---------------- 工具 ----------------
def run(cmd, **kw):
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    kw.setdefault("timeout", 60)
    return subprocess.run(cmd, **kw)


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def fake_home():
    """临时的 HOME: 要在导入 desktop_pet 之前设好(它导入时就按 ~ 算好了各个路径)。"""
    home = tempfile.mkdtemp(prefix="pet-home-")
    os.environ["HOME"] = home
    return home


def load_pet_module(home):
    sys.path.insert(0, REPO)
    import desktop_pet as dp
    dp.LOG_FILE = os.path.join(home, "pet_error.log")           # 源码版默认写在仓库文件夹里
    dp.SETTINGS_FILE = os.path.join(home, "pet_settings.json")
    return dp


def screenshot(region=None):
    """截屏(region = (x, y, 宽, 高), 单位是点, 原点在主屏幕左上角)。返回 RGB 图片(屏幕像素)。"""
    from PIL import Image
    path = os.path.join(tempfile.gettempdir(), f"pet-shot-{time.time_ns()}.png")
    cmd = ["screencapture", "-x", "-t", "png"]
    if region:
        x, y, w, h = (int(round(v)) for v in region)
        cmd += ["-R", f"{x},{y},{w},{h}"]
    r = run(cmd + [path], timeout=30)
    if r.returncode or not os.path.exists(path):
        raise RuntimeError(f"screencapture failed ({r.returncode}): {r.stderr.strip()}")
    with Image.open(path) as im:
        img = im.convert("RGB")
    os.remove(path)
    return img


def screen_capture_allowed():
    try:
        cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        return bool(cg.CGPreflightScreenCaptureAccess())
    except Exception as e:
        return repr(e)


def mean_diff(a, b, mask=None):
    """两张图平均每个像素差多少(0–255); mask 只算白的地方。"""
    from PIL import ImageChops, ImageStat
    if mask is not None and not mask.getbbox():
        return 0.0
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L")
    return round(ImageStat.Stat(d, mask).mean[0], 1)


def compare_drawn(frame, shot, bg):
    """截图(有她) vs “背景 + 这一帧”, 以及 vs “背景 + 上下颠倒的这一帧”:
    visible = 她不透明的地方和背景差多少(太小 = 没画出来); upright / flipped = 和正着 / 倒着的预期差多少;
    clear = 完全透明的地方和背景差多少(大 = 窗口不透明, 有底色)。"""
    from PIL import Image, ImageChops
    f = frame.resize(shot.size, Image.LANCZOS) if frame.size != shot.size else frame
    ff = f.transpose(Image.FLIP_TOP_BOTTOM)
    bg = bg.resize(shot.size) if bg.size != shot.size else bg
    a, af = f.getchannel("A"), ff.getchannel("A")
    solid = a.point(lambda v: 255 if v > 220 else 0)
    both = ImageChops.lighter(solid, af.point(lambda v: 255 if v > 220 else 0))
    clear = ImageChops.lighter(a, af).point(lambda v: 255 if v == 0 else 0)
    up = Image.alpha_composite(bg.convert("RGBA"), f).convert("RGB")
    down = Image.alpha_composite(bg.convert("RGBA"), ff).convert("RGB")
    return {"visible": mean_diff(shot, bg, solid), "upright": mean_diff(shot, up, both),
            "flipped": mean_diff(shot, down, both), "clear": mean_diff(shot, bg, clear),
            "shot": f"{shot.size[0]}x{shot.size[1]}", "frame": f"{frame.size[0]}x{frame.size[1]}"}


def side_by_side(images, gap=10):
    from PIL import Image
    images = [im.convert("RGB") for im in images if im is not None]
    out = Image.new("RGB", (sum(im.width for im in images) + gap * (len(images) - 1),
                            max(im.height for im in images)), (128, 0, 128))
    x = 0
    for im in images:
        out.paste(im, (x, 0))
        x += im.width + gap
    return out


# ---------------- lint ----------------
def check_lint(rep):
    files = ["desktop_pet.py", "pet_macos.py", "claude_art.py", "hooks/claude_pet_status.py",
             "docs/make_preview.py", ".github/scripts/macos_check.py"]
    r = run([sys.executable, "-m", "pyflakes", *files], cwd=REPO)
    shown = 0
    for line in (r.stdout + r.stderr).splitlines():
        m = re.match(r"(.+?):(\d+):(?:(\d+):)? (.*)", line)
        if not m:
            rep.info(line)
            continue
        path, ln, col, msg = m.groups()
        if "undefined name" in msg or "syntax" in msg.lower() or "invalid" in msg.lower():
            rep.check(f"{path}:{ln} {msg}", False)
            continue
        rep.info(f"{path}:{ln} {msg}")
        if shown < 9:
            shown += 1
            print(f"::warning file={path},line={ln},col={col or 1}::{_esc(msg)}", flush=True)
    rep.check("pyflakes ran", r.returncode in (0, 1), r.stderr[-500:])


# ---------------- 源码版 ----------------
def pump(p, secs):
    end = time.time() + secs
    while time.time() < end:
        p.root.update()
        time.sleep(0.01)


def gen(p, seq, x, y, rx, ry, **kw):
    """在她的画布上造一个鼠标事件(坐标是点: x, y 在窗口里, rx, ry 在屏幕上)。"""
    p.canvas.event_generate(seq, x=int(x), y=int(y), rootx=int(rx), rooty=int(ry), **kw)
    p.root.update()


def window_info(pm):
    with pm._Pool():
        win = pm._find_window("Claude Pet")
        if not win:
            return {"window": None}
        view = pm.send(win, "contentView")
        b = lambda obj, name: bool(pm.send(obj, name, restype=ctypes.c_bool))   # noqa: E731
        return {"opaque": b(win, "isOpaque"), "shadow": b(win, "hasShadow"),
                "ignores_mouse": b(win, "ignoresMouseEvents"), "view_flipped": b(view, "isFlipped"),
                "level": pm.send(win, "level", restype=ctypes.c_long),
                "behavior": pm.send(win, "collectionBehavior", restype=ctypes.c_ulong)}


def check_source(rep):
    home = fake_home()
    dp = load_pet_module(home)
    pm = dp.pet_macos
    import tkinter as tk

    import PIL
    from PIL import Image, ImageDraw
    rep.info(f"macOS {platform.mac_ver()[0]} {platform.machine()} | Python {platform.python_version()} | "
             f"Tk {tk.Tcl().eval('info patchlevel')} | Pillow {PIL.__version__} | "
             f"screen capture allowed: {screen_capture_allowed()}")
    want_ps = int(os.environ.get("CLAUDE_PET_PIXEL_SCALE") or 0)
    no_layer = bool(os.environ.get("CLAUDE_PET_NO_LAYER"))
    if not rep.check("pet_macos imports", pm is not None, dp.MAC_IMPORT_ERROR):
        return

    try:
        info = pm.screen_info()
        rep.check("screen info", info and info[0][2] > info[0][0] and info[0][3] > info[0][1], info)
        rep.info(f"preferred language {pm.preferred_language()!r} -> UI {dp.system_lang()}")
        for bold in (False, True):
            ff = dp.mac_font_file(bold)
            rep.check(f"font ({'bold' if bold else 'regular'})", ff, ff)
        font = dp.get_font(30)

        def glyph(ch):
            im = Image.new("L", (44, 44), 0)
            ImageDraw.Draw(im).text((4, 2), ch, font=font, fill=255)
            return im
        g1, g2 = glyph("克"), glyph("劳")
        rep.check("Chinese text renders (no empty boxes)", g1.getbbox() and g1.tobytes() != g2.tobytes(),
                  getattr(font, "path", font))
    except Exception:
        rep.crash("screen / fonts")

    # ---- 连接 Claude Code: 写钩子、真的跑一次钩子、再拿掉 ----
    try:
        rep.check("hooks off at start", not dp.hooks_connected())
        err = dp.set_hooks(True)
        rep.check("Connect to Claude Code: on", err is None and dp.hooks_connected(), err)
        hooks = read_json(dp.CLAUDE_SETTINGS).get("hooks", {})
        rep.check("hook events match HOOK_EVENTS", sorted(hooks) == sorted(ev for ev, _ in dp.HOOK_EVENTS),
                  sorted(hooks))
        h = hooks["PostToolUse"][-1]["hooks"][0]
        rep.info(f"hook entry: {h}")
        t0 = time.time()
        r = run([h["command"], *h["args"]], input=json.dumps(HOOK_INPUT), timeout=30)
        status, tasks = read_json(dp.STATUS_FILE), read_json(dp.TASK_FILE)
        rep.check("hook writes status and tasks",
                  r.returncode == 0 and status.get("state") == "running" and "ci-check" in tasks.get("sessions", {}),
                  f"{time.time() - t0:.2f}s rc={r.returncode} status={status} {r.stderr[-300:]}")
        rep.check("Connect to Claude Code: off", dp.set_hooks(False) is None and not dp.hooks_connected())
    except Exception:
        rep.crash("hooks")

    # ---- 登录时打开: LaunchAgents 里的 plist ----
    try:
        plist = os.path.join(dp.startup_dir(), dp.LAUNCH_AGENT)
        rep.check("login item off at start", not dp.autostart_on())
        ok = dp.set_autostart(True)
        with open(plist, "rb") as f:
            job = plistlib.load(f)
        lint = run(["plutil", "-lint", plist])
        rep.check("Open at Login: on", ok and dp.autostart_on() and job.get("Label") == BUNDLE_ID
                  and job.get("ProgramArguments") == dp.autostart_command() and lint.returncode == 0, job)
        rep.check("Open at Login: off", dp.set_autostart(False) and not dp.autostart_on() and not os.path.exists(plist))
    except Exception:
        rep.crash("login item")

    # ---- 真的开一只: 面板展开、不自动隐藏, 这样截图里什么都有 ----
    os.makedirs(os.path.dirname(dp.STATUS_FILE), exist_ok=True)
    with open(dp.SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({"lang": "zh", "panel": True, "autohide": False, "remind": False}, f)
    rep.check("single-instance lock", dp.already_running() is False)
    p = dp.Pet()
    p.root.winfo_pointerxy = lambda: (1, 1)       # 鼠标“在左上角”: 不管 Mac 上真鼠标停在哪, 结果都一样
    shown = {}
    real_show = p.show

    def spy(img, pos):
        shown["img"] = img
        return real_show(img, pos)
    p.show = spy
    shots = {}
    try:
        pump(p, 1.0)
        p.x = (p.left + p.right) / 2 - p.W / 2                 # 站到屏幕中间
        p.layout()
        pump(p, 2.5)
        ps = p.ps
        rep.info(f"ps={ps} k={p.k} area={p.left},{p.top},{p.right},{p.bottom} pos={p.x:.0f},{p.y:.0f} "
                 f"size={p.W}x{p.H} surface={'CALayer' if p.surface else 'Tk image'} "
                 f"contentsAreFlipped={getattr(p.surface, 'flipped', None)} window={window_info(pm)}")
        if no_layer:
            rep.check("Tk image fallback in use", p.surface is None)
        else:
            rep.check("CALayer in use", p.surface is not None)
        if want_ps:
            rep.check(f"pixel scale is {want_ps}", ps == want_ps, ps)
        rep.check("window size is whole points", p.W % ps == 0 and p.H % ps == 0, (p.W, p.H, ps))
        geo = (p.root.winfo_width(), p.root.winfo_height(), p.root.winfo_x(), p.root.winfo_y())
        rep.check("Tk window matches", geo[:2] == (p.W // ps, p.H // ps) and abs(geo[2] - int(p.x / ps)) <= 1
                  and abs(geo[3] - int(p.y / ps)) <= 1, geo)
        rep.check("menu bar icon", p.tray.hwnd, type(p.tray).__name__)

        # 停在这一帧: 截图(有她)、藏起来再截一张背景, 和这一帧比
        p.present = lambda now: None
        pump(p, 0.6)
        region = (p.x / ps, p.y / ps, p.W / ps, p.H / ps)
        shot = screenshot(region)
        p.root.withdraw()
        pump(p, 0.6)
        bg = screenshot(region)
        p.root.deiconify()
        pump(p, 0.4)
        del p.present
        m = compare_drawn(shown["img"], shot, bg)
        rep.info(f"screen vs frame: {m}")
        shots["pet"] = shot
        rep.check("she shows on screen", m["visible"] > 12, m)
        rep.check("drawn right side up, as rendered", m["upright"] < 30 and m["upright"] + 5 < m["flipped"], m)
        rep.check("transparent around her", m["clear"] < 6, m)
    except Exception:
        rep.crash("drawing")

    try:
        ps = p.ps
        bx, by = p.pet_x + p.cw / 2, p.pet_y + p.ch * 0.6       # 她身上(窗口里的屏幕像素)
        ex, ey, rx, ry = bx / ps, by / ps, (p.x + bx) / ps, (p.y + by) / ps
        # 右键(Tk 在 Mac 上是 2 号键)打开菜单; 截菜单, 再截背景
        gen(p, "<Button-2>", ex, ey, rx, ry)
        pump(p, 0.5)
        if rep.check("right-click opens the menu", p.menu.win is not None):
            mx, my = p.menu.pos
            mw, mh = p.menu.size
            mshot = screenshot((mx, my, mw, mh))
            p.menu.win.withdraw()
            pump(p, 0.4)
            mbg = screenshot((mx, my, mw, mh))
            p.menu.win.deiconify()
            sc = mshot.width / mw
            c = max(2, int(3 * sc))
            corners = [mean_diff(mshot.crop(b), mbg.crop(b)) for b in
                       ((0, 0, c, c), (mshot.width - c, 0, mshot.width, c), (0, mshot.height - c, c, mshot.height),
                        (mshot.width - c, mshot.height - c, mshot.width, mshot.height))]
            vis = mean_diff(mshot, mbg)
            shots["menu"] = mshot
            rep.check("menu shows", vis > 20, vis)
            rep.check("menu corners are transparent", max(corners) < 10, corners)
            pump(p, 2.2)                                         # 鼠标不在菜单上: 1.6 秒后自己收起
            rep.check("menu closes when the mouse stays away", p.menu.win is None)
        p.menu.close()
        # Control + 单击 = 右键; 松手不能再算一次单击
        gen(p, "<Control-Button-1>", ex, ey, rx, ry)
        gen(p, "<ButtonRelease-1>", ex, ey, rx, ry)
        pump(p, 0.4)
        rep.check("Control-click opens the menu (and isn't a click)",
                  p.menu.win is not None and p.click_job is None and not p.ignore_release)
        p.menu.close()
        # 拖动: 往左挪 80 点
        x0 = p.x
        gen(p, "<ButtonPress-1>", ex, ey, rx, ry)
        gen(p, "<B1-Motion>", ex - 80, ey, rx - 80, ry)
        gen(p, "<ButtonRelease-1>", ex - 80, ey, rx - 80, ry)
        pump(p, 0.5)
        moved = (p.x - x0) / ps
        rep.check("drag moves her", abs(moved + 80) <= 1 and abs(p.root.winfo_x() - int(p.x / ps)) <= 1,
                  f"moved {moved:.1f} pt, window x {p.root.winfo_x()} vs {p.x / ps:.1f}")
        # 滚轮: 放大一档
        rx, ry = rx - 80, ry
        gen(p, "<MouseWheel>", ex, ey, rx, ry, delta=120)
        pump(p, 0.6)
        rep.check("mouse wheel resizes", abs(p.scale - 1.1) < 0.01 and p.W % ps == 0 and p.H % ps == 0,
                  (p.scale, p.W, p.H))
        p.set_scale(1.0)
        pump(p, 0.4)
    except Exception:
        rep.crash("mouse")

    try:
        # 菜单栏图标: 截一条菜单栏右边; 选菜单第一项(隐藏)
        sw = p.root.winfo_screenwidth()
        bar_h = max(24, p.top / p.ps)
        shots["menubar"] = screenshot((sw - 420, 0, 420, bar_h))
        if p.tray.hwnd:
            p.tray.choose(0)
            pump(p, 0.6)
            rep.check("menu bar icon menu hides her", p.hidden and p.root.state() == "withdrawn", p.root.state())
        else:
            p.hide()
            pump(p, 0.4)
        # 再打开一次程序: 第二个进程发现已经开着, 叫她出来, 自己退出
        t0 = time.time()
        r = run([sys.executable, os.path.join(REPO, "desktop_pet.py")], timeout=90)
        pump(p, 1.2)
        rep.check("opening again shows her and the 2nd copy exits", r.returncode == 0 and not p.hidden,
                  f"rc={r.returncode} {time.time() - t0:.1f}s hidden={p.hidden} {r.stderr[-400:]}")
    except Exception:
        rep.crash("menu bar / second copy")

    try:
        rep.image("screens", side_by_side([shots.get("pet"), shots.get("menu"), shots.get("menubar")]))
    except Exception:
        rep.crash("image")

    # 退出: SIGTERM(注销、kill) = 正常退出, 记住位置
    os.kill(os.getpid(), signal.SIGTERM)
    alive, end = True, time.time() + 6
    while alive and time.time() < end:
        try:
            p.root.update()
            time.sleep(0.01)
        except tk.TclError:
            alive = False
    p.tray.stop()
    st = read_json(dp.SETTINGS_FILE)
    rep.check("SIGTERM quits and saves her place", not alive and "cx" in st and st.get("panel") is True, st)
    log = read_text(dp.LOG_FILE)
    rep.check("nothing in pet_error.log", not log.strip(), log[-3000:])


# ---------------- 打包版 ----------------
def check_app(rep, app):
    app = os.path.abspath(app)
    c = os.path.join(app, "Contents")
    main, hook = os.path.join(c, "MacOS", "Claude Pet"), os.path.join(c, "MacOS", "claude_pet_hook")
    home = fake_home()
    try:
        with open(os.path.join(c, "Info.plist"), "rb") as f:
            info = plistlib.load(f)
        keys = ("CFBundleExecutable", "CFBundleIdentifier", "CFBundleShortVersionString", "LSUIElement",
                "LSBackgroundOnly", "NSHighResolutionCapable", "LSMinimumSystemVersion")
        rep.check("Info.plist", info.get("CFBundleExecutable") == "Claude Pet" and info.get("CFBundleIdentifier") ==
                  BUNDLE_ID and info.get("LSUIElement") is True and not info.get("LSBackgroundOnly"),
                  {k: info.get(k) for k in keys})
        rep.check("both programs are there", all(os.access(x, os.X_OK) for x in (main, hook)))
        lic = os.path.join(c, "Resources", "licenses")
        names = sorted(os.listdir(lic)) if os.path.isdir(lic) else []
        rep.check("licenses inside the app", names == ["LICENSE-artwork.md", "LICENSE.txt", "THIRD-PARTY-LICENSES.txt"],
                  names)
        third = read_text(os.path.join(lic, "THIRD-PARTY-LICENSES.txt"))
        rep.check("Tcl/Tk license text was found", third and "license.terms not found" not in third,
                  f"{len(third)} chars")
        rep.check("atlas inside", os.path.exists(os.path.join(c, "Resources", "pet", "atlas.png")))
        rep.info(f"archs: {run(['lipo', '-archs', main]).stdout.strip()} | "
                 f"size: {run(['du', '-sh', app]).stdout.split()[0]}")
        r = run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", app])
        rep.check("codesign --verify", r.returncode == 0, (r.stderr or r.stdout)[-600:])
    except Exception:
        rep.crash("bundle")

    # 钩子开关(打包版写的是 claude_pet_hook 的路径), 真的跑一次钩子程序; 登录启动项
    try:
        dp = load_pet_module(home)
        dp.FROZEN, dp.HOOK_EXE, dp.APP_BUNDLE = True, hook, app
        err = dp.set_hooks(True)
        rep.check("Connect to Claude Code (app): on", err is None and dp.hooks_connected(), err)
        h = read_json(dp.CLAUDE_SETTINGS)["hooks"]["PostToolUse"][-1]["hooks"][0]
        rep.check("hook runs the app's claude_pet_hook", h.get("command") == hook and h.get("args") == ["running"], h)
        t0 = time.time()
        r = run([h["command"], *h["args"]], input=json.dumps(HOOK_INPUT), timeout=60)
        status, tasks = read_json(dp.STATUS_FILE), read_json(dp.TASK_FILE)
        rep.check("claude_pet_hook writes status and tasks",
                  r.returncode == 0 and status.get("state") == "running" and "ci-check" in tasks.get("sessions", {}),
                  f"{time.time() - t0:.2f}s rc={r.returncode} {r.stderr[-300:]}")
        rep.check("Connect to Claude Code (app): off", dp.set_hooks(False) is None and not dp.hooks_connected())
        ok = dp.set_autostart(True)
        plist = os.path.join(dp.startup_dir(), dp.LAUNCH_AGENT)
        with open(plist, "rb") as f:
            job = plistlib.load(f)
        rep.check("Open at Login (app): on", ok and dp.autostart_on() and job.get("ProgramArguments") ==
                  ["/usr/bin/open", app] and job.get("AssociatedBundleIdentifiers") == [BUNDLE_ID], job)
        rep.check("Open at Login (app): off", dp.set_autostart(False) and not dp.autostart_on())
    except Exception:
        rep.crash("app switches")

    # 真的打开: 用临时 HOME 直接跑 .app 里的程序; 面板展开、不自动隐藏
    data = os.path.join(home, "Library", "Application Support", "Claude Pet")
    os.makedirs(data, exist_ok=True)
    settings = os.path.join(data, "pet_settings.json")
    with open(settings, "w", encoding="utf-8") as f:
        json.dump({"lang": "zh", "panel": True, "autohide": False, "remind": False}, f)
    env = dict(os.environ, HOME=home)
    env.pop("CLAUDE_PET_PIXEL_SCALE", None)
    env.pop("CLAUDE_PET_NO_LAYER", None)
    log_out = os.path.join(OUT, f"{rep.name}-stdout.txt")
    proc = None
    try:
        before = screenshot()
        with open(log_out, "w") as out:
            proc = subprocess.Popen([main], env=env, stdout=out, stderr=subprocess.STDOUT)
        time.sleep(8)
        rep.check("app keeps running after launch", proc.poll() is None, proc.poll())
        after = screenshot()
        top = int(after.height * 0.05)                                    # 不看菜单栏那一条(时钟会变)
        from PIL import ImageChops
        dmask = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > 40 else 0)
        dmask.paste(0, (0, 0, dmask.width, top))
        box = dmask.getbbox()
        area = (box[2] - box[0]) * (box[3] - box[1]) if box else 0
        rep.check("she shows on screen", area > 120 * 120, box)
        pet = after.crop((max(0, box[0] - 20), max(0, box[1] - 20), min(after.width, box[2] + 20),
                          min(after.height, box[3] + 20))) if box else None
        bar = after.crop((after.width - int(after.width * 0.3), 0, after.width, max(top, 30)))
        rep.image("screens", side_by_side([pet, bar]))
        # 第二只: 发现已经开着, 叫第一只出来, 自己马上退出
        t0 = time.time()
        r = run([main], env=env, timeout=60)
        rep.check("second launch exits at once", r.returncode == 0 and time.time() - t0 < 20,
                  f"rc={r.returncode} {time.time() - t0:.1f}s {(r.stdout + r.stderr)[-300:]}")
        rep.check("first one still running", proc.poll() is None)
        proc.send_signal(signal.SIGTERM)
        rc = proc.wait(timeout=15)
        rep.check("SIGTERM quits cleanly", rc == 0, rc)
        st = read_json(settings)
        rep.check("settings saved on quit", "cx" in st and st.get("panel") is True, st)
    except Exception:
        rep.crash("app run")
    finally:
        if proc and proc.poll() is None:
            proc.kill()
    log = read_text(os.path.join(data, "pet_error.log"))
    rep.check("nothing in pet_error.log", not log.strip(), log[-3000:])
    out = read_text(log_out).strip()
    if out:
        rep.info("app output: " + out[-1500:])


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "version":
        with open(os.path.join(REPO, "desktop_pet.py"), encoding="utf-8") as f:
            print(re.search(r'^VERSION = "(.+?)"', f.read(), re.M).group(1))
        return 0
    if mode not in ("lint", "source", "app"):
        sys.exit(__doc__)
    name = mode
    if mode == "source":
        name += "-2x" if os.environ.get("CLAUDE_PET_PIXEL_SCALE") else ""
        name += "-tk" if os.environ.get("CLAUDE_PET_NO_LAYER") else ""
    rep = Report(name)
    try:
        if mode == "lint":
            check_lint(rep)
        elif mode == "source":
            check_source(rep)
        else:
            check_app(rep, sys.argv[2])
    except Exception:
        rep.crash(mode)
    return rep.finish()


if __name__ == "__main__":
    sys.exit(main())
