"""macOS 底层(只在 Mac 上导入): 用 ctypes 直接调 Objective-C 运行时, 不用装 PyObjC。

- screen_info(): 主屏幕(有菜单栏的那块)去掉菜单栏和程序坞以后的范围, 以及 Retina 倍数
- setup_window(): 桌宠窗口不要阴影, 每个桌面(空间)都在
- LayerSurface: 在 Tk 窗口里叠一层 CALayer, 按屏幕真实像素显示带透明通道的整帧画面
  (Tk 自己的图片在 Retina 屏上是按 1 倍画再放大的, 会糊)
- MenuBarIcon: 菜单栏右上角的图标(相当于 Windows 的托盘图标), 点开是“显示/隐藏、退出”
- preferred_language(): 系统的首选语言, 比如 "zh-Hans-CN"
- hide_dock_icon(): 不在程序坞里显示(源码版跑起来是 Python 的火箭图标)

坐标: AppKit 的原点在主屏幕左下角、y 朝上; Tk 的原点在左上角、y 朝下。这里返回的都换成 Tk 的, 单位是点。
"""
import ctypes
import platform
import queue

from PIL import Image

LOG = None          # desktop_pet 会设成 log_error: 回调里出错时记下来(回调里的异常不会自己冒出来)

_vp, _cp = ctypes.c_void_p, ctypes.c_char_p
_objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
for _fw in ("Foundation", "AppKit", "QuartzCore"):
    ctypes.cdll.LoadLibrary(f"/System/Library/Frameworks/{_fw}.framework/{_fw}")
_cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
_cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")


def _proto(fn, restype, argtypes):
    fn.restype, fn.argtypes = restype, argtypes


_proto(_objc.objc_getClass, _vp, [_cp])
_proto(_objc.sel_registerName, _vp, [_cp])
_proto(_objc.objc_allocateClassPair, _vp, [_vp, _cp, ctypes.c_size_t])
_proto(_objc.objc_registerClassPair, None, [_vp])
_proto(_objc.class_addMethod, ctypes.c_bool, [_vp, _vp, _vp, _cp])
_proto(_cf.CFDataCreate, _vp, [_vp, _cp, ctypes.c_long])
_proto(_cf.CFRelease, None, [_vp])
_proto(_cg.CGDataProviderCreateWithCFData, _vp, [_vp])
_proto(_cg.CGDataProviderRelease, None, [_vp])
_proto(_cg.CGColorSpaceCreateWithName, _vp, [_vp])
_proto(_cg.CGColorSpaceCreateDeviceRGB, _vp, [])
_proto(_cg.CGImageCreate, _vp, [ctypes.c_size_t] * 5 + [_vp, ctypes.c_uint32, _vp, _vp, ctypes.c_bool, ctypes.c_int32])
_proto(_cg.CGImageRelease, None, [_vp])

_MSG = ctypes.cast(_objc.objc_msgSend, _vp).value
# Intel 上返回大结构体(比如 NSRect)要用 objc_msgSend_stret; Apple 芯片上没有这个函数, 一律用 objc_msgSend
_MSG_STRET = ctypes.cast(_objc.objc_msgSend_stret, _vp).value if platform.machine() == "x86_64" else None


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("origin", CGPoint), ("size", CGSize)]


_SELS, _CLASSES, _FUNCS = {}, {}, {}


def sel(name):
    s = _SELS.get(name)
    if s is None:
        s = _SELS[name] = _objc.sel_registerName(name.encode())
    return s


def cls(name):
    c = _CLASSES.get(name)
    if c is None:
        c = _objc.objc_getClass(name.encode())
        if not c:
            raise RuntimeError(f"Objective-C class {name} not found")
        _CLASSES[name] = c
    return c


def send(obj, name, *args, restype=_vp, argtypes=None):
    """[obj name:args...]。参数默认都按指针传; BOOL、整数、CGFloat、结构体要在 argtypes 里写明类型。"""
    argtypes = tuple(argtypes) if argtypes is not None else (_vp,) * len(args)
    fn = _FUNCS.get((restype, argtypes))
    if fn is None:
        big = bool(_MSG_STRET and isinstance(restype, type) and issubclass(restype, ctypes.Structure)
                   and ctypes.sizeof(restype) > 16)
        fn = _FUNCS[(restype, argtypes)] = ctypes.CFUNCTYPE(restype, _vp, _vp, *argtypes)(_MSG_STRET if big else _MSG)
    return fn(obj, sel(name), *args)


def nsstr(text):
    return send(cls("NSString"), "stringWithUTF8String:", str(text).encode("utf-8"), argtypes=(_cp,))


def pystr(ns):
    raw = send(ns, "UTF8String", restype=_cp) if ns else None
    return raw.decode("utf-8", "replace") if raw else ""


class _Pool:
    """自动释放池: 里面生成的临时对象(字符串、数组)出了 with 就回收。"""

    def __enter__(self):
        self.pool = send(send(cls("NSAutoreleasePool"), "alloc"), "init")
        return self

    def __exit__(self, *exc):
        send(self.pool, "drain")
        return False


def _array(ns):
    """NSArray → Python 列表(元素是指针, 只在当前的自动释放池里有效)。"""
    n = send(ns, "count", restype=ctypes.c_ulong) if ns else 0
    return [send(ns, "objectAtIndex:", i, argtypes=(ctypes.c_ulong,)) for i in range(n)]


def screen_info():
    """主屏幕去掉菜单栏和程序坞以后的范围 (左, 上, 右, 下)(Tk 坐标, 单位是点), 以及 Retina 倍数。"""
    with _Pool():
        screens = _array(send(cls("NSScreen"), "screens"))
        if not screens:
            return None
        main = screens[0]                       # 第一块是有菜单栏的主屏幕, AppKit 的坐标原点在它左下角
        full = send(main, "frame", restype=CGRect)
        vis = send(main, "visibleFrame", restype=CGRect)
        scale = send(main, "backingScaleFactor", restype=ctypes.c_double)
    h = full.size.height
    area = (vis.origin.x, h - vis.origin.y - vis.size.height, vis.origin.x + vis.size.width, h - vis.origin.y)
    return tuple(int(round(v)) for v in area), (scale or 1.0)


def preferred_language():
    with _Pool():
        langs = _array(send(cls("NSLocale"), "preferredLanguages"))
        return pystr(langs[0]) if langs else ""


def hide_dock_icon():
    """变成“附属程序”: 不在程序坞和 Cmd+Tab 里出现(打包版在 Info.plist 里用 LSUIElement 做到)。"""
    app = send(cls("NSApplication"), "sharedApplication")
    return bool(send(app, "setActivationPolicy:", 1, restype=ctypes.c_bool, argtypes=(ctypes.c_long,)))


def _find_window(title):
    wins = _array(send(send(cls("NSApplication"), "sharedApplication"), "windows"))
    for w in wins:
        if pystr(send(w, "title")) == title:
            return w
    return wins[0] if len(wins) == 1 else None


def setup_window(title):
    """桌宠窗口: 不要阴影(她每一帧轮廓都在变, 阴影跟不上会留残影), 每个桌面(空间)都在, 不参与 Cmd+` 切换窗口。"""
    with _Pool():
        win = _find_window(title)
        if not win:
            raise RuntimeError(f"window {title!r} not found")
        send(win, "setHasShadow:", False, argtypes=(ctypes.c_bool,))
        send(win, "setCollectionBehavior:", (1 << 0) | (1 << 6), argtypes=(ctypes.c_ulong,))  # canJoinAllSpaces | ignoresCycle


class LayerSurface:
    """在 Tk 窗口的内容上面叠一层 CALayer 显示整帧画面。画面按屏幕像素画(Retina 是两倍大),
    这一层按 scale 缩回窗口大小, 所以在 Retina 屏上也清楚。透明的地方点击会穿透到下面的窗口。"""

    def __init__(self, title, scale):
        self.scale, self.size = scale, None
        with _Pool():
            win = _find_window(title)
            if not win:
                raise RuntimeError(f"window {title!r} not found")
            view = send(win, "contentView")
            send(view, "setWantsLayer:", True, argtypes=(ctypes.c_bool,))
            host = send(view, "layer")
            if not host:
                raise RuntimeError("content view has no layer")
            self.layer = send(send(cls("CALayer"), "alloc"), "init")       # 自己持有, 不会被自动释放
            send(self.layer, "setContentsScale:", float(scale), argtypes=(ctypes.c_double,))
            send(self.layer, "setZPosition:", 1000.0, argtypes=(ctypes.c_double,))
            send(host, "addSublayer:", self.layer)
            self.flipped = bool(send(self.layer, "contentsAreFlipped", restype=ctypes.c_bool))   # 只记下来, 自检时看
        srgb = _vp.in_dll(_cg, "kCGColorSpaceSRGB").value
        self.space = (_cg.CGColorSpaceCreateWithName(srgb) if srgb else None) or _cg.CGColorSpaceCreateDeviceRGB()

    def show(self, img):
        """显示一帧(RGBA, 屏幕像素)。成功返回 True。"""
        w, h = img.size
        r, g, b, a = img.convert("RGBa").split()              # 预乘透明度, 字节顺序 BGRA: Mac 原生格式, 不用再转换
        data = Image.merge("RGBA", (b, g, r, a)).tobytes()
        cfdata = _cf.CFDataCreate(None, data, len(data))
        provider = _cg.CGDataProviderCreateWithCFData(cfdata) if cfdata else None
        # 2 | (2 << 12) = kCGImageAlphaPremultipliedFirst | kCGBitmapByteOrder32Little
        image = _cg.CGImageCreate(w, h, 8, 32, w * 4, self.space, 2 | (2 << 12), provider, None, False, 0) \
            if provider else None
        try:
            if not image:
                return False
            with _Pool():
                ca = cls("CATransaction")
                send(ca, "begin")
                send(ca, "setDisableActions:", True, argtypes=(ctypes.c_bool,))      # 换图时不要淡入淡出
                if (w, h) != self.size:
                    self.size = (w, h)
                    send(self.layer, "setFrame:", CGRect(CGPoint(0, 0), CGSize(w / self.scale, h / self.scale)),
                         argtypes=(CGRect,))
                send(self.layer, "setContents:", image)
                send(ca, "commit")
            return True
        finally:
            for ref, free in ((image, _cg.CGImageRelease), (provider, _cg.CGDataProviderRelease),
                              (cfdata, _cf.CFRelease)):
                if ref:
                    free(ref)


# ---- 菜单栏图标: 菜单项的点击要交给一个 Objective-C 对象, 这里在运行时造一个类, 方法用 Python 函数实现 ----
_IMP = ctypes.CFUNCTYPE(None, _vp, _vp, _vp)          # - (void)方法:(id)参数
_MENUS = []                                            # 正在用的 MenuBarIcon(回调里靠它找到 Python 这边的对象)


def _guard(fn):
    def wrapper(this, cmd, arg):
        try:
            fn(arg)
        except Exception as e:
            if LOG:
                LOG(f"menu bar: {e!r}")
    return wrapper


@_guard
def _menu_action(sender):
    if _MENUS:
        _MENUS[-1]._clicked(send(sender, "tag", restype=ctypes.c_long))


@_guard
def _menu_update(menu):
    if _MENUS:
        _MENUS[-1]._fill()


_IMPS = (_IMP(_menu_action), _IMP(_menu_update))      # 一直留着引用, 不然回调会被回收


def _target_class():
    name = b"ClaudePetMenuTarget"
    c = _objc.objc_getClass(name)
    if not c:
        c = _objc.objc_allocateClassPair(cls("NSObject"), name, 0)
        if not c:
            raise RuntimeError("objc_allocateClassPair failed")
        _objc.class_addMethod(c, sel("petMenuAction:"), ctypes.cast(_IMPS[0], _vp), b"v@:@")
        _objc.class_addMethod(c, sel("menuNeedsUpdate:"), ctypes.cast(_IMPS[1], _vp), b"v@:@")
        _objc.objc_registerClassPair(c)
    return c


class MenuBarIcon:
    """菜单栏右上角的图标(相当于 Windows 的托盘图标): 点一下弹出小菜单, 鼠标停上去显示提示。
    用法和 Windows 的 TrayIcon 一样: 选了菜单项就把事件放进 self.events, 由桌宠主循环取出来处理;
    hwnd 在图标建好后才有值(没有图标时右键菜单里不放“隐藏”, 免得叫不回来)。都在主线程里, 不另开线程。"""

    def __init__(self, icon_path, menu_items):
        self.events = queue.SimpleQueue()
        self.menu_items = menu_items          # menu_items() -> [(事件, 文字) 或 None(分隔线)]
        self.items, self.tip, self.hwnd = [], None, None
        self.item = self.button = self.menu = self.target = None
        with _Pool():
            item = send(send(cls("NSStatusBar"), "systemStatusBar"), "statusItemWithLength:", -1.0,
                        argtypes=(ctypes.c_double,))                  # -1 = 宽度跟着内容走
            if not item:
                return
            self.item = send(item, "retain")
            self.button = send(item, "button")
            image = send(send(cls("NSImage"), "alloc"), "initWithContentsOfFile:", nsstr(icon_path)) \
                if icon_path else None
            if image:
                send(image, "setSize:", CGSize(18, 18), argtypes=(CGSize,))    # 菜单栏图标 18 点(图片是 36 像素)
                send(self.button, "setImage:", image)
                send(image, "release")
            else:
                send(self.button, "setTitle:", nsstr("Claude"))
            self.target = send(send(_target_class(), "alloc"), "init")
            self.menu = send(send(cls("NSMenu"), "alloc"), "init")
            send(self.menu, "setAutoenablesItems:", False, argtypes=(ctypes.c_bool,))
            send(self.menu, "setDelegate:", self.target)           # 每次打开前会调 menuNeedsUpdate:, 重新填菜单
            _MENUS.append(self)
            self._fill()
            send(self.item, "setMenu:", self.menu)
        self.hwnd = self.item

    def _fill(self):
        with _Pool():
            send(self.menu, "removeAllItems")
            self.items = list(self.menu_items())
            for i, it in enumerate(self.items):
                if it is None:
                    send(self.menu, "addItem:", send(cls("NSMenuItem"), "separatorItem"))
                    continue
                mi = send(send(cls("NSMenuItem"), "alloc"), "initWithTitle:action:keyEquivalent:",
                          nsstr(it[1]), sel("petMenuAction:"), nsstr(""))
                send(mi, "setTarget:", self.target)
                send(mi, "setTag:", i, argtypes=(ctypes.c_long,))
                send(self.menu, "addItem:", mi)
                send(mi, "release")

    def _clicked(self, tag):
        if 0 <= tag < len(self.items) and self.items[tag]:
            self.events.put(self.items[tag][0])

    def choose(self, index):
        """像点了第 index 项一样(自检用)。"""
        self._fill()
        send(self.menu, "performActionForItemAtIndex:", index, argtypes=(ctypes.c_long,))

    def set_tip(self, text):
        if text != self.tip and self.hwnd:
            self.tip = text
            with _Pool():
                send(self.button, "setToolTip:", nsstr(text))

    def stop(self):
        if self.hwnd:
            with _Pool():
                send(send(cls("NSStatusBar"), "systemStatusBar"), "removeStatusItem:", self.item)
            self.hwnd = None
        if self in _MENUS:
            _MENUS.remove(self)
