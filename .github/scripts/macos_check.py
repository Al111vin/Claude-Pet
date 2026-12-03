"""macOS 自检: 在 GitHub Actions 的 Mac 上跑(见 .github/workflows/macos.yml)。

结果用注释(annotation)报告: 公开仓库的注释不用登录就能从 GitHub API 读到(任务日志要登录才能看)。
- 每一步最后有 "summary <检查名>" 的 notice 列出所有结果(步骤里的注释一条最多 4096 个字符,
  长了分成 "summary <检查名> 1/2" 几条)。
- 截图太大, 放不进步骤的注释: 每个任务另建一个 check run("screenshots (macos-15)"), JPEG 的 base64
  分段放在它的注释里(一条最多 64 KB), 标题是 "img <检查名> <图名> 1/2"。建不了时退回到步骤的 notice 里。

    python .github/scripts/macos_check.py lint                     pyflakes(有未定义的名字算失败)
    python .github/scripts/macos_check.py source                   源码版: 字体、两个开关、真的开一只桌宠
    python .github/scripts/macos_check.py app "dist/Claude Pet.app"  打包版: 包结构、签名、钩子程序、启动 / 第二只 / 退出
    python .github/scripts/macos_check.py version                  打印版本号(压缩包的名字用)

CLAUDE_PET_PIXEL_SCALE / CLAUDE_PET_NO_LAYER 环境变量原样交给桌宠(见 desktop_pet.Pet.mac_window)。
GH_TOKEN / HEAD_SHA / CHECK_LABEL 由工作流给(建放截图的 check run 用)。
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
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(REPO, "check-output")
NOTE_CHUNK = 3500                   # 步骤里的注释最多 4096 个字符(多的被截掉), 换行转义后还要变长, 留点余量
API_CHUNK = 60000                   # check run 的注释最多 64 KB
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


def gh_api(method, path, body=None):
    """用这个任务的令牌调 GitHub API(工作流里给了 checks: write)。"""
    token, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (token and repo and os.environ.get("HEAD_SHA")):
        raise RuntimeError("no GH_TOKEN / GITHUB_REPOSITORY / HEAD_SHA")
    import ssl
    try:
        import certifi                                  # python.org 的 Python 自己不带根证书
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/{path}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "claude-pet-macos-check",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}") from None


SCREENS = {"title": "Screenshots from the macOS check",
           "summary": "Each annotation holds part of a JPEG in base64. Its title says which check, which picture and "
                      "which part: `img <check> <picture> <part>/<parts>`. See .github/scripts/macos_check.py."}


def screens_run():
    """这个任务放截图的 check run: 第一次用时建出来, id 记在 check-output/ 里给后面的步骤用。"""
    path = os.path.join(OUT, "screens-check-run.txt")
    if os.path.exists(path):
        return int(read_text(path).strip())
    label = os.environ.get("CHECK_LABEL") or f"macOS {platform.mac_ver()[0]}"
    created = gh_api("POST", "check-runs", {"name": f"screenshots ({label})", "head_sha": os.environ["HEAD_SHA"],
                                            "status": "completed", "conclusion": "neutral", "output": SCREENS})
    with open(path, "w") as f:
        f.write(str(created["id"]))
    return created["id"]


class Report:
    def __init__(self, name):
        self.name, self.lines, self.failed, self.images = name, [], [], []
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

    def image(self, label, img, max_side=1600, quality=80):
        """截图先存成 PNG(在 check-output 里, 随任务上传), 再压成 JPEG 攒着, 最后(finish)一起发出去。"""
        img = img.convert("RGB")
        img.save(os.path.join(OUT, f"{self.name}-{label}.png"))
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality, optimize=True)
        data = base64.b64encode(buf.getvalue()).decode()
        self.images.append((label, data))
        self.info(f"image {label}: {img.size[0]}x{img.size[1]}, {len(data)} chars, "
                  f"md5 {hashlib.md5(data.encode()).hexdigest()}")

    def send_images(self):
        if not self.images:
            return
        try:
            run_id = screens_run()
            notes = []
            for label, data in self.images:
                parts = [data[i:i + API_CHUNK] for i in range(0, len(data), API_CHUNK)]
                notes += [{"path": ".github/scripts/macos_check.py", "start_line": 1, "end_line": 1,
                           "annotation_level": "notice", "title": f"img {self.name} {label} {i + 1}/{len(parts)}",
                           "message": part} for i, part in enumerate(parts)]
            for i in range(0, len(notes), 10):             # 一次最多 50 条; 10 条一次, 请求不会太大
                gh_api("PATCH", f"check-runs/{run_id}", {"output": {**SCREENS, "annotations": notes[i:i + 10]}})
            self.info(f"images sent to check run {run_id} ({len(notes)} annotations)")
            return
        except Exception as e:
            self.info(f"images not sent to a check run ({e!r}), sending what fits as notices")
        left = 6                                           # 一步最多 10 条 notice, 剩下的给 summary
        for label, data in self.images:
            parts = [data[i:i + NOTE_CHUNK] for i in range(0, len(data), NOTE_CHUNK)]
            if len(parts) > left:
                self.info(f"image {label} not sent ({len(parts)} parts)")
                continue
            for i, part in enumerate(parts):
                annotate("notice", f"img {self.name} {label} {i + 1}/{len(parts)}", part)
            left -= len(parts)

    def finish(self):
        self.send_images()
        head = f"{self.name}: " + (f"{len(self.failed)} FAILED" if self.failed else "all passed")
        text = head + "\n" + "\n".join(self.lines)
        with open(os.path.join(OUT, f"{self.name}.txt"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        parts, cur = [], ""
        for line in text.split("\n"):
            line = line[:NOTE_CHUNK]
            if cur and len(cur) + 1 + len(line) > NOTE_CHUNK:
                parts.append(cur)
                cur = line
            else:
                cur = f"{cur}\n{line}" if cur else line
        parts.append(cur)
        for i, part in enumerate(parts):
            annotate("notice", f"summary {self.name}" + (f" {i + 1}/{len(parts)}" if len(parts) > 1 else ""), part)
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


# ---- 信号: 现在由谁处理(C 层面登记的函数, 看是不是被别的库换掉了), 主线程有没有屏蔽 ----
class _Sigaction(ctypes.Structure):                    # macOS 的 struct sigaction
    _fields_ = [("handler", ctypes.c_void_p), ("mask", ctypes.c_uint32), ("flags", ctypes.c_int)]


class _DlInfo(ctypes.Structure):
    _fields_ = [("fname", ctypes.c_char_p), ("fbase", ctypes.c_void_p), ("sname", ctypes.c_char_p),
                ("saddr", ctypes.c_void_p)]


def signal_state(sig):
    try:
        libc = ctypes.CDLL(None)
        libc.sigaction.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(_Sigaction)]
        libc.dladdr.argtypes = [ctypes.c_void_p, ctypes.POINTER(_DlInfo)]
        libc.pthread_sigmask.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        old = _Sigaction()
        if libc.sigaction(sig, None, ctypes.byref(old)) != 0:
            return "sigaction failed"
        h = old.handler or 0
        if h in (0, 1):
            who = ("SIG_DFL", "SIG_IGN")[h]
        else:
            info = _DlInfo()
            who = (f"{os.path.basename((info.fname or b'?').decode())}:{(info.sname or b'?').decode()}"
                   if libc.dladdr(h, ctypes.byref(info)) else hex(h))
        mask = ctypes.c_uint32()
        libc.pthread_sigmask(1, None, ctypes.byref(mask))       # SIG_BLOCK, 不改, 只读出现在的屏蔽字
        return (f"C handler {who}, flags {old.flags:#x}, blocked in this thread: "
                f"{bool(mask.value & (1 << (sig - 1)))}, Python handler {signal.getsignal(sig)!r}")
    except Exception as e:
        return repr(e)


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


def all_windows(pm):
    """这个程序的所有 NSWindow: 标题、位置大小(Tk 坐标, 点)、看不看得见、透明、阴影、层级。"""
    out = []
    with pm._Pool():
        app = pm.send(pm.cls("NSApplication"), "sharedApplication")
        screen_h = pm.send(pm._array(pm.send(pm.cls("NSScreen"), "screens"))[0], "frame", restype=pm.CGRect).size.height
        for w in pm._array(pm.send(app, "windows")):
            f = pm.send(w, "frame", restype=pm.CGRect)
            b = lambda name: bool(pm.send(w, name, restype=ctypes.c_bool))     # noqa: E731
            out.append({"title": pm.pystr(pm.send(w, "title")), "class": pm.pystr(pm.send(w, "className")),
                        "frame": (round(f.origin.x, 1), round(screen_h - f.origin.y - f.size.height, 1),
                                  round(f.size.width, 1), round(f.size.height, 1)),
                        "visible": b("isVisible"), "opaque": b("isOpaque"), "shadow": b("hasShadow"),
                        "ignores_mouse": b("ignoresMouseEvents"),
                        "level": pm.send(w, "level", restype=ctypes.c_long),
                        "alpha": round(pm.send(w, "alphaValue", restype=ctypes.c_double), 2),
                        "behavior": pm.send(w, "collectionBehavior", restype=ctypes.c_ulong)})
    return out


def tk_image_test(rep, p, pm):
    """Tk 自己显示图片的几种办法(没有 CALayer 时桌宠用 Tk 的图片): 每种开一个小窗口画一个色块, 截图看哪种显示得出来。"""
    import tkinter as tk

    from PIL import Image, ImageStat, ImageTk
    size, gap, x0, y0 = 100, 20, 40, 60

    def square(color):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        im.paste(color + (255,), (10, 10, size - 10, size - 10))
        return im

    def png(im):
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode())

    def on_bitmap(im):
        """和桌宠退回 Tk 时一样: 先垫一张同样形状的黑色位图, 再画 PNG(Tk 按 SourceAtop 画图片)。"""
        buf = io.BytesIO()
        im.getchannel("A").point(lambda v: 255 if v >= 128 else 0, "1").save(buf, "XBM")
        return [tk.BitmapImage(data=buf.getvalue().decode("ascii"), foreground="black"), png(im)]

    red, blue, green = (230, 40, 40), (40, 80, 230), (40, 170, 60)
    # (名字, 透明窗口?, 怎么做图片(None = 画布上的方块; 一串 = 按顺序叠), 颜色, 像桌宠的窗口那样: 先在屏幕外 1x1、再 setup_window)
    cases = [("ImageTk", True, ImageTk.PhotoImage, red, False),
             ("PNG PhotoImage", True, png, blue, False),
             ("canvas rectangle", True, None, green, False),
             ("ImageTk in an opaque window", False, ImageTk.PhotoImage, red, False),
             ("ImageTk set up like the pet window", True, ImageTk.PhotoImage, red, True),
             ("PNG set up like the pet window", True, png, blue, True),
             ("PNG on a bitmap, set up like the pet window", True, on_bitmap, blue, True)]
    wins, keep = [], []
    for i, (name, clear, make, color, like_pet) in enumerate(cases):
        w = tk.Toplevel(p.root)
        title = f"tk test {i}"
        w.title(title)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        bg = "white"
        if clear:
            w.attributes("-transparent", True)
            bg = "systemTransparent"
        w.config(bg=bg)
        if like_pet:
            w.geometry("1x1+-10000+-10000")
            w.update()
            try:
                pm.setup_window(title)
            except Exception as e:
                rep.info(f"Tk test {name}: setup_window {e!r}")
        c = tk.Canvas(w, width=size, height=size, bg=bg, highlightthickness=0)
        c.pack()
        if make:
            made = make(square(color))
            for ph in made if isinstance(made, list) else [made]:
                keep.append(ph)
                c.create_image(0, 0, anchor="nw", image=ph)
        else:
            c.create_rectangle(10, 10, size - 10, size - 10, fill="#%02x%02x%02x" % color, outline="")
        x = x0 + i * (size + gap)
        w.geometry(f"{size}x{size}+{x}+{y0}")
        wins.append((name, w, x - x0, color))
    pump(p, 1.5)
    shot = screenshot((x0, y0, len(cases) * (size + gap), size))
    sc = shot.height / size
    for name, w, dx, color in wins:
        cx = (dx + size / 2) * sc
        box = shot.crop((int(cx - 20 * sc), int(30 * sc), int(cx + 20 * sc), int(70 * sc)))
        mean = [round(v) for v in ImageStat.Stat(box).mean]
        seen = all(abs(m - c) < 45 for m, c in zip(mean, color))
        rep.info(f"Tk test {name}: {'SHOWS' if seen else 'blank'} {mean}")
    rep.image("tk-test", shot)
    for _, w, _, _ in wins:
        w.destroy()
    pump(p, 0.3)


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
    # Tk 回调里的异常本来只打到 stderr(注释里看不到): 收起来, 最后写进结果
    tk_errors = []
    p.root.report_callback_exception = lambda et, ev, tb: tk_errors.append(
        "".join(traceback.format_exception(et, ev, tb))[-1500:])
    rep.info(f"SIGTERM after start: {signal_state(signal.SIGTERM)}")
    shown = {}
    real_show = p.show

    def spy(img, pos):
        shown["img"] = img
        return real_show(img, pos)
    p.show = spy
    try:
        pump(p, 1.0)
        p.x = (p.left + p.right) / 2 - p.W / 2                 # 站到屏幕中间
        p.layout()
        pump(p, 2.5)
        ps = p.ps
        rep.info(f"ps={ps} k={p.k} area={p.left},{p.top},{p.right},{p.bottom} pos={p.x:.0f},{p.y:.0f} "
                 f"size={p.W}x{p.H} surface={'CALayer' if p.surface else 'Tk image'} "
                 f"contentsAreFlipped={getattr(p.surface, 'flipped', None)}")
        for w in all_windows(pm):
            rep.info(f"window {w}")
        if no_layer:
            rep.check("Tk image fallback in use", p.surface is None)
        else:
            rep.check("CALayer in use", p.surface is not None)
        if p.surface is None:
            photo = [(type(im).__name__, im.width(), im.height()) for im in p.photo or []]
            rep.info(f"Tk canvas: items {p.canvas.find_all()}, bbox {p.canvas.bbox('all')}, images {photo}, "
                     f"canvas {p.canvas.winfo_width()}x{p.canvas.winfo_height()}, attributes {p.root.attributes()}")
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
        rep.image("pet", shot)
        rep.check("she shows on screen", m["visible"] > 12, m)
        rep.check("drawn right side up, as rendered", m["upright"] < 30 and m["upright"] + 5 < m["flipped"], m)
        rep.check("transparent around her", m["clear"] < 6, m)
    except Exception:
        rep.crash("drawing")

    try:
        ps = p.ps
        bx, by = p.pet_x + p.cw / 2, p.pet_y + p.ch * 0.6       # 她身上(窗口里的屏幕像素)
        ex, ey, rx, ry = bx / ps, by / ps, (p.x + bx) / ps, (p.y + by) / ps
        # 右键(Tk 在 Mac 上是 2 号键)打开菜单; 截菜单(连同四周一圈), 再截背景
        gen(p, "<Button-2>", ex, ey, rx, ry)
        pump(p, 0.5)
        if rep.check("right-click opens the menu", p.menu.win is not None):
            # 截图要花时间(macOS 26 上更慢): 截的时候先别让菜单自己收起(鼠标“不在菜单上”, 1.6 秒就收)
            p.menu.poll = p.menu._schedule_leave = lambda *a: None
            p.menu._cancel_leave()
            try:
                mw, mh = p.menu.size
                frame = next((w["frame"] for w in all_windows(pm) if w["title"] == dp.MENU_TITLE), None)
                mwin = p.menu.win
                tkgeo = (mwin.winfo_rootx(), mwin.winfo_rooty(), mwin.winfo_width(), mwin.winfo_height())
                rep.info(f"menu: asked for {p.menu.pos} {p.menu.size}, Tk says {tkgeo}, window frame {frame}")
                rep.check("menu window is where it was asked to be", frame is not None and all(
                    abs(a - b) <= 1 for a, b in zip(frame, (*p.menu.pos, mw, mh))), frame)
                rep.image("screen-menu", screenshot())
                fx, fy, fw, fh = frame or (*p.menu.pos, mw, mh)
                pad = 24
                region = (fx - pad, fy - pad, fw + 2 * pad, fh + 2 * pad)
                mshot = screenshot(region)
                mwin.withdraw()
                pump(p, 0.4)
                mbg = screenshot(region)
                mwin.deiconify()
                pump(p, 0.2)
            finally:
                del p.menu.poll, p.menu._schedule_leave
            sc = mshot.width / region[2]
            L, T = int(round(pad * sc)), int(round(pad * sc))
            R, B = int(round((pad + fw) * sc)), int(round((pad + fh) * sc))
            c = max(2, int(round(2 * sc)))                       # 窗口四个角上 2x2 个点: 透明的话和背景一样
            corners = [mean_diff(mshot.crop(b), mbg.crop(b)) for b in
                       ((L, T, L + c, T + c), (R - c, T, R, T + c), (L, B - c, L + c, B), (R - c, B - c, R, B))]
            vis = mean_diff(mshot.crop((L, T, R, B)), mbg.crop((L, T, R, B)))
            rep.image("menu", mshot)
            rep.check("menu shows", vis > 20, vis)
            rep.check("menu corners are transparent", max(corners) < 10, corners)
            p.menu.away_since = None                             # 从现在起算: 鼠标不在菜单上, 1.6 秒后自己收起
            pump(p, 2.2)
            rep.check("menu closes when the mouse stays away", p.menu.win is None)
        p.menu.close()
        # Control + 单击 = 右键; 松手不能再算一次单击
        gen(p, "<Control-Button-1>", ex, ey, rx, ry)
        gen(p, "<ButtonRelease-1>", ex, ey, rx, ry)
        pump(p, 0.4)
        rep.check("Control-click opens the menu (and isn't a click)",
                  p.menu.win is not None and p.click_job is None and not p.ignore_release)
        p.menu.close()
        # 拖动: 往左挪 80 点。按下的地方离刚才那下远一点、隔久一点, 不然 Tk 会当成双击(5 像素、0.5 秒以内)
        pump(p, 0.7)
        ey, ry = ey + 24, ry + 24
        x0 = p.x
        gen(p, "<ButtonPress-1>", ex, ey, rx, ry)
        down = p.mouse_down
        gen(p, "<B1-Motion>", ex - 80, ey, rx - 80, ry)
        gen(p, "<ButtonRelease-1>", ex - 80, ey, rx - 80, ry)
        pump(p, 0.5)
        moved = (p.x - x0) / ps
        rep.check("drag moves her", abs(moved + 80) <= 1 and abs(p.root.winfo_x() - int(p.x / ps)) <= 1,
                  f"moved {moved:.1f} pt, window x {p.root.winfo_x()} vs {p.x / ps:.1f}, pressed={down}")
        # 滚轮: 放大一档
        rx = rx - 80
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
        rep.image("menubar", screenshot((sw - 420, 0, 420, bar_h)))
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
        tk_image_test(rep, p, pm)
    except Exception:
        rep.crash("Tk image test")

    # 退出: SIGTERM(注销、在终端里 kill)= 正常退出, 记住位置。信号从另一个进程发来, 和注销时一样。
    # 和真的程序一样跑 mainloop: 她 destroy 以后 mainloop 自己返回; 8 秒还没退, 看门狗停下 mainloop
    rep.info(f"SIGTERM before quitting: {signal_state(signal.SIGTERM)}")
    calls, timed_out = {}, []
    real_quit, real_destroy = p.quit, p.root.destroy

    def spy_on(name, fn):
        def wrapped(*a):
            calls[name] = round(time.time() - t0, 2)
            return fn(*a)
        return wrapped
    p.quit, p.root.destroy = spy_on("quit", real_quit), spy_on("destroy", real_destroy)
    p.root.after(8000, lambda: (timed_out.append(True), p.root.quit()))
    t0 = time.time()
    run(["kill", "-TERM", str(os.getpid())])
    try:
        p.root.mainloop()
    except Exception:
        rep.crash("mainloop")
    alive = True
    try:
        p.root.winfo_exists()
    except tk.TclError:                                     # 程序已经 destroy 了
        alive = False
    if alive:
        rep.info(f"still running: after {p.root.tk.call('after', 'info')}, children {list(p.root.children)}")
        try:
            real_destroy()
        except Exception as e:
            rep.info(f"destroy by hand: {e!r}")
    p.tray.stop()
    st = read_json(dp.SETTINGS_FILE)
    rep.check("SIGTERM quits and saves her place", not alive and "cx" in st and st.get("panel") is True,
              f"called after (s): {calls}, still running={alive}, watchdog={bool(timed_out)}, settings={st}")
    rep.check("no errors in Tk callbacks", not tk_errors, "\n".join(tk_errors)[-3000:])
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
        rep.check("Tcl/Tk license text is there",                # 原文在 “University of” 后面换行
                  "Regents of the University of California" in " ".join(third.split()), f"{len(third)} chars")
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
    for key in ("CLAUDE_PET_PIXEL_SCALE", "CLAUDE_PET_NO_LAYER", "GH_TOKEN"):
        env.pop(key, None)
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
        rep.image("screen", after)
        rep.image("menubar", after.crop((after.width - int(after.width * 0.4), 0, after.width, max(top, 30))))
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
