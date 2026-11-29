"""Claude 桌宠的形象: 用代码画的 Q 版小人(矢量绘制, 任意大小都清晰)。

坐标约定(单位, 非像素):
  设计画布 240 x 360, 脚底中心在 (120, 326), 人物从头顶到脚底约 262 高。
  身体坐标: 原点在脚底中心, y 向下为正(所以往上是负数)。
  头部坐标: 原点在脖子 = 身体坐标 (0, -150), 头中心约在 (0, -46)。
"""
import math
from PIL import Image, ImageDraw

CW, CH = 240, 360
FX, FY = 120, 326
CHAR_H = 270
HEAD_SCALE = 1.08        # Q 版大头

# ---------------- 配色(暖色, 跟 Claude 的米白 + 陶土橙一致) ----------------
LINE = (96, 60, 46)
LINE_SOFT = (160, 118, 98)
LASH = (66, 36, 26)
HAIR = (236, 136, 66)
HAIR_SH = (208, 104, 50)
HAIR_DK = (172, 78, 36)
HAIR_HI = (252, 190, 128)
SKIN = (254, 234, 223)
SKIN_SH = (245, 203, 186)
BLUSH = (246, 136, 124, 85)
EYE_W = (255, 253, 250)
IRIS_DK = (138, 64, 26)
IRIS = (206, 114, 50)
IRIS_HI = (248, 182, 100)
PUPIL = (72, 30, 14)
WHITE = (253, 250, 244)
WHITE_SH = (232, 222, 207)
CAPE = (251, 245, 235)
BLACK = (54, 44, 42)
GOLD = (214, 170, 82)
CORAL = (217, 119, 87)
CORAL_DK = (186, 92, 60)
BOOT = (250, 246, 240)
BOOK = (132, 78, 48)
BOOK_DK = (98, 56, 34)
PAGE = (251, 244, 228)
MUTED = (150, 140, 126)


# ---------------- 几何工具 ----------------
def bez(p0, p1, p2, p3, n=10):
    out = []
    for i in range(1, n + 1):
        t = i / n
        m = 1 - t
        out.append((m * m * m * p0[0] + 3 * m * m * t * p1[0] + 3 * m * t * t * p2[0] + t * t * t * p3[0],
                    m * m * m * p0[1] + 3 * m * m * t * p1[1] + 3 * m * t * t * p2[1] + t * t * t * p3[1]))
    return out


def path(start, *segs, n=10):
    """start, 然后每段是一个点 (x, y) 或一段三次贝塞尔 ((c1), (c2), (end))。"""
    pts = [start]
    for s in segs:
        if isinstance(s[0], tuple):
            pts += bez(pts[-1], s[0], s[1], s[2], n)
        else:
            pts.append(s)
    return pts


def ell(cx, cy, rx, ry, n=32, a0=0.0, a1=None):
    if a1 is None:
        return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n))
                for i in range(n)]
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n), cy + ry * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(n + 1)]


def ell_rot(cx, cy, rx, ry, ang, n=14):
    cs, sn = math.cos(ang), math.sin(ang)
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * cs - y * sn, cy + x * sn + y * cs))
    return out


def rrect(x0, y0, x1, y1, r):
    return (path((x0 + r, y0), (x1 - r, y0), ((x1, y0), (x1, y0), (x1, y0 + r)), n=3)
            + path((x1, y1 - r), ((x1, y1), (x1, y1), (x1 - r, y1)), n=3)
            + path((x0 + r, y1), ((x0, y1), (x0, y1), (x0, y1 - r)), n=3)
            + path((x0, y0 + r), ((x0, y0), (x0, y0), (x0 + r, y0)), n=3))


def mirror(pts):
    return [(-x, y) for x, y in pts]


# ---------------- 画笔: 带变换栈的超采样绘制 ----------------
class Painter:
    def __init__(self, k):
        self.k = k
        self.img = Image.new("RGBA", (max(1, round(CW * k)), max(1, round(CH * k))), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self.m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        self.stack = []

    def push(self):
        self.stack.append(self.m)

    def pop(self):
        self.m = self.stack.pop()

    def tr(self, x, y):
        a, b, c, d, e, f = self.m
        self.m = (a, b, c, d, a * x + c * y + e, b * x + d * y + f)

    def rot(self, deg):
        r = math.radians(deg)
        cs, sn = math.cos(r), math.sin(r)
        a, b, c, d, e, f = self.m
        self.m = (a * cs + c * sn, b * cs + d * sn, -a * sn + c * cs, -b * sn + d * cs, e, f)

    def scl(self, sx, sy=None):
        sy = sx if sy is None else sy
        a, b, c, d, e, f = self.m
        self.m = (a * sx, b * sx, c * sy, d * sy, e, f)

    def P(self, pts):
        a, b, c, d, e, f = self.m
        k = self.k
        return [((a * x + c * y + e) * k, (b * x + d * y + f) * k) for x, y in pts]

    def W(self, w):
        a, b, c, d, _, _ = self.m
        return max(1, int(round(w * self.k * math.sqrt(abs(a * d - b * c)))))

    def fill(self, pts, color):
        self.d.polygon(self.P(pts), fill=color)

    def shape(self, pts, color, line=LINE, w=1.1):
        P = self.P(pts)
        self.d.polygon(P, fill=color)
        if line:
            self.d.line(P + [P[0], P[1]], fill=line, width=self.W(w), joint="curve")

    def stroke(self, pts, color=LINE, w=1.0, cap=True):
        P = self.P(pts)
        lw = self.W(w)
        self.d.line(P, fill=color, width=lw, joint="curve")
        if cap and lw > 2:
            r = lw / 2
            for x, y in (P[0], P[-1]):
                self.d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    def oval(self, cx, cy, rx, ry, color, line=LINE, w=1.0, n=32):
        self.shape(ell(cx, cy, rx, ry, n), color, line, w)

    def tubes(self, segs, color, line=LINE, lw=1.1):
        """带描边的粗线(袖子等): segs = [(点列, 宽度), ...], 先画全部描边再填色, 关节处不露线。"""
        L = self.W(lw)
        for fill_pass in (False, True):
            for pts, w in segs:
                P = self.P(pts)
                W = self.W(w) + (0 if fill_pass else 2 * L)
                col = color if fill_pass else line
                if not col:
                    continue
                self.d.line(P, fill=col, width=W, joint="curve")
                r = W / 2
                for x, y in (P[0], P[-1]):
                    self.d.ellipse((x - r, y - r, x + r, y + r), fill=col)


# ---------------- 小部件 ----------------
def flower(p, x, y, r, color=CORAL, center=CORAL_DK):
    for i in range(10):
        a = i * math.pi / 5
        p.shape(ell_rot(x + math.cos(a) * r * 0.58, y + math.sin(a) * r * 0.58, r * 0.46, r * 0.2, a),
                color, LINE_SOFT, 0.4)
    p.oval(x, y, r * 0.36, r * 0.36, center, LINE_SOFT, 0.4, n=14)
    p.fill(ell(x - r * 0.08, y - r * 0.08, r * 0.13, r * 0.13, n=8), GOLD)


def star_pts(x, y, r, n, inner=0.4, rot=0.0):
    pts = []
    for i in range(2 * n):
        a = rot + math.pi * i / n - math.pi / 2
        rr = r if i % 2 == 0 else r * inner
        pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    return pts


def claude_spark(p, x, y, r):
    p.fill(star_pts(x, y, r, 8, 0.36), CORAL)


def sparkle(p, x, y, r, color=(255, 210, 120)):
    p.fill(star_pts(x, y, r, 4, 0.28), color)


def drop(p, x, y, r):
    d = path((x, y - r * 1.7), ((x + r * 0.9, y - r * 0.4), (x + r, y + r * 0.9), (x, y + r)),
             ((x - r, y + r * 0.9), (x - r * 0.9, y - r * 0.4), (x, y - r * 1.7)))
    p.shape(d, (164, 208, 242), (96, 146, 196), 0.8)
    p.fill(ell(x - r * 0.35, y + r * 0.1, r * 0.22, r * 0.35, n=10), (255, 255, 255))


def heart(p, x, y, r):
    pts = []
    for i in range(36):
        t = 2 * math.pi * i / 36
        hx = 16 * math.sin(t) ** 3
        hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((x + hx * r / 16, y + hy * r / 16))
    p.shape(pts, (240, 112, 122), (180, 70, 80), 0.8)


def cloud(p, x, y, t):
    puffs = [(x - 13, y + 1, 10, 8), (x, y - 5, 13, 11), (x + 13, y + 1, 10, 8), (x, y + 4, 19, 6)]
    for cx, cy, rx, ry in puffs:
        p.fill(ell(cx, cy, rx + 1.1, ry + 1.1), (128, 130, 146))
    for cx, cy, rx, ry in puffs:
        p.fill(ell(cx, cy, rx, ry), (204, 206, 216))
    for j in range(3):
        x0 = x - 11 + j * 11
        y0 = y + 12 + ((t * 5 + j * 4) % 12)
        p.stroke([(x0, y0), (x0 - 1.5, y0 + 4.5)], (120, 170, 220), 1.2)


def dots_bubble(p, x, y, n):
    p.fill(ell(x - 11, y + 11, 2.2, 2.2, n=10), WHITE)
    p.oval(x, y, 14, 9, WHITE, LINE_SOFT, 0.8)
    p.oval(x - 11, y + 11, 2.2, 2.2, WHITE, LINE_SOFT, 0.7, n=10)
    for j in range(n):
        p.fill(ell(x - 6 + j * 6, y, 1.7, 1.7, n=10), LINE)


def zzz(p, x, y, n):
    for j in range(n):
        s = 3.2 + j * 1.4
        x0, y0 = x + j * 9, y - j * 11
        p.stroke([(x0 - s, y0 - s), (x0 + s, y0 - s), (x0 - s, y0 + s), (x0 + s, y0 + s)], MUTED, 1.3)


def check(p, x, y):
    p.oval(x, y, 7.5, 7.5, CORAL, CORAL_DK, 0.8)
    p.stroke([(x - 3.6, y), (x - 0.8, y + 3), (x + 4, y - 3.2)], (255, 255, 255), 1.6)


def question(p, x, y):
    p.stroke(path((x - 4, y - 4), ((x - 4, y - 10), (x + 5, y - 10), (x + 4.5, y - 4)),
                  ((x + 4, y - 1), (x, y), (x, y + 3))), CORAL, 2.0)
    p.fill(ell(x, y + 7.5, 1.6, 1.6, n=10), CORAL)


# ---------------- 身体各部分 ----------------
def back_hair(p, ps):
    hx, hy = ps["hdx"], -196 + ps["hdy"]
    sw = ps["sway"] * 7

    def swy(x, y):
        t = max(0.0, min(1.0, (y + 170) / 150))
        return (x + sw * t, y)

    def side(sg):
        # 长发垂到膝盖, 发梢分成三缕微卷
        pts = path((hx + sg * 34, hy - 46),
                   ((hx + sg * 60, hy - 34), (hx + sg * 64, hy + 10), (sg * 60, -150)),
                   ((sg * 57, -126), (sg * 60, -100), (sg * 63, -78)),
                   ((sg * 66, -66), (sg * 66, -58), (sg * 62, -52)),
                   ((sg * 59, -58), (sg * 56, -62), (sg * 52, -63)),
                   ((sg * 52, -57), (sg * 50, -51), (sg * 46, -47)),
                   ((sg * 44, -54), (sg * 41, -59), (sg * 37, -61)),
                   ((sg * 36, -56), (sg * 34, -52), (sg * 30, -50)),
                   ((sg * 27, -70), (sg * 22, -96), (sg * 12, -122)))
        return [swy(x, y) for x, y in pts]

    L, R = side(-1), side(1)
    p.shape(L + R[::-1], HAIR_SH, LINE, 1.2)
    for sg in (-1, 1):
        s = path((hx + sg * 52, hy - 2), ((sg * 58, -150), (sg * 56, -110), (sg * 57, -72)))
        p.stroke([swy(x, y) for x, y in s], HAIR_DK, 0.7)
        s = path((sg * 45, -128), ((sg * 46, -104), (sg * 44, -80), (sg * 42, -62)))
        p.stroke([swy(x, y) for x, y in s], HAIR_DK, 0.6)


def boots(p, ps):
    f = ps["feet"]
    for i, sg in enumerate((-1, 1)):
        x, y = sg * 9 + f[i * 2], f[i * 2 + 1]
        b = path((x - sg * 5, y - 11), (x + sg * 5, y - 11),
                 ((x + sg * 6.5, y - 5), (x + sg * 8, y - 1), (x + sg * 4, y)),
                 (x - sg * 5, y),
                 ((x - sg * 6.5, y - 2), (x - sg * 6.5, y - 7), (x - sg * 5, y - 11)))
        p.shape(b, BOOT, LINE, 1.0)
        p.fill(ell(x + sg * 0.5, y - 6.5, 1.2, 1.2, n=10), CORAL)


def skirt(p, ps):
    sw = ps["sway"] * 3

    def outer(sg):
        return path((sg * 17, -106), ((sg * 26, -86), (sg * 56, -50), (sg * 70 + sw, -15)))

    p.shape(outer(-1) + outer(1)[::-1], WHITE, LINE, 1.2)
    for x0 in (-11, -4, 4, 11):
        p.stroke([(x0 * 0.9, -100), (x0 * 4.2 + sw * 0.5, -18)], WHITE_SH, 1.0)
    for sg in (-1, 1):
        # 两侧窄窄的黑色外裙片: 橙色内衬 + 金边, 米白色是主色
        o = path((sg * 17, -106), ((sg * 26, -86), (sg * 56, -50), (sg * 71 + sw, -15)))
        front = path((sg * 50 + sw, -17), ((sg * 40, -46), (sg * 24, -82), (sg * 15, -104)))
        p.stroke(front, CORAL, 3.8)
        p.shape(o + front, BLACK, LINE, 1.1)
        p.stroke(front, GOLD, 1.0)
        flower(p, sg * 58 + sw * 0.8, -30, 3.2)
    for i in range(15):
        cx = -70 + i * 10 + sw
        p.shape(ell(cx, -16, 5.6, 6.8, n=14, a0=0, a1=math.pi), WHITE, LINE, 0.9)


def torso(p, ps):
    blouse = path((-13, -150), ((-22, -149), (-25, -141), (-23, -132)), (-17, -104), (17, -104),
                  (23, -132), ((25, -141), (22, -149), (13, -150)))
    p.shape(blouse, WHITE, LINE, 1.1)
    p.shape([(-18.5, -121), (18.5, -121), (17.5, -103), (0, -99), (-17.5, -103)], BLACK, LINE, 1.0)
    for yy in (-116, -109):
        p.fill(ell(0, yy, 1.3, 1.3, n=10), GOLD)
    p.stroke(path((-17, -104), ((-8, -98), (4, -98), (12, -101))), GOLD, 0.8)
    sw = ps["sway"] * 2
    p.shape([(5, -103), (11, -104), (15 + sw, -70), (9 + sw, -68)], CORAL, LINE, 0.9)
    p.oval(12 + sw, -66, 2.2, 2.2, GOLD, LINE_SOFT, 0.5, n=10)
    p.shape([(10.3 + sw, -64.5), (13.7 + sw, -64.5), (15.2 + sw * 1.3, -54), (8.8 + sw * 1.3, -54)],
            CORAL_DK, LINE, 0.7)


def capelet(p, ps):
    c = path((-12, -152), ((-24, -151), (-33, -144), (-35, -133)),
             ((-31, -125), (-21, -124), (-12, -129)),
             ((-5, -124), (5, -124), (12, -129)),
             ((21, -124), (31, -125), (35, -133)),
             ((33, -144), (24, -151), (12, -152)))
    p.shape(c, CAPE, LINE, 1.1)
    trim = path((-33, -134), ((-29, -129), (-21, -128), (-12, -132)),
                ((-5, -128), (5, -128), (12, -132)), ((21, -128), (29, -129), (33, -134)))
    p.stroke(trim, GOLD, 0.8)
    flower(p, 23, -140, 3.8)


def collar(p, ps):
    ruff = [(-11, -151)]
    for i in range(6):
        x = -11 + i * 22 / 6
        ruff += [(x + 11 / 6, -156.5), (x + 22 / 6, -151)]
    ruff += [(11, -146), (0, -143.5), (-11, -146)]
    p.shape(ruff, WHITE, LINE, 0.8)
    p.shape([(-1.5, -145), (-5.5, -129), (-1.6, -131), (0, -144)], BLACK, LINE, 0.7)
    p.shape([(1.5, -145), (5.5, -129), (1.6, -131), (0, -144)], BLACK, LINE, 0.7)
    p.shape([(0, -146), (-9, -151.5), (-10, -141.5)], BLACK, LINE, 0.8)
    p.shape([(0, -146), (9, -151.5), (10, -141.5)], BLACK, LINE, 0.8)
    flower(p, 0, -146, 3.2)


# ---------------- 头 ----------------
def bang_edge(lx):
    """刘海下沿: 从右到左, 发梢尖、发根圆。"""
    tips = [(47, -42), (31, -53), (15, -49), (0, -57), (-15, -51), (-31, -55), (-47, -42)]
    vals = [(40, -66), (24, -69), (8, -70), (-8, -71), (-23, -69), (-39, -64)]
    seq = [tips[0]]
    for i in range(6):
        seq += [vals[i], tips[i + 1]]
    seq = [(x + lx * (3.0 if (x, y) in tips else 1.5), y) for x, y in seq]
    pts = [(57, -40)]
    prev = pts[0]
    is_tip = True                         # 第一段: 侧发 -> 第一个发梢
    for q in seq:
        a, b = prev, q
        if is_tip:                        # 到发梢: 尖
            c1 = (a[0] + (b[0] - a[0]) * 0.4, a[1] + 1)
            c2 = (b[0] - (b[0] - a[0]) * 0.15, b[1] - (b[1] - a[1]) * 0.55)
        else:                             # 到发根: 圆
            c1 = (a[0] + (b[0] - a[0]) * 0.15, a[1] + (b[1] - a[1]) * 0.55)
            c2 = (a[0] + (b[0] - a[0]) * 0.6, b[1] + 2)
        pts += bez(a, c1, c2, b, 8)
        prev = q
        is_tip = not is_tip
    pts += bez(prev, (prev[0] - 4, prev[1] + 1), (-56, -38), (-57, -40), 6)
    return pts


def lash_line(p, ex, ey, sg, ws, lid):
    dy = lid * 13
    c = [(ex - sg * 10.5 * ws, ey - 1 + dy * 0.6)] + bez(
        (ex - sg * 10.5 * ws, ey - 1 + dy * 0.6), (ex - sg * 6 * ws, ey - 12.5 + dy),
        (ex + sg * 5 * ws, ey - 13.5 + dy), (ex + sg * 11.5 * ws, ey - 5 + dy * 0.8), 14)
    up, dn = [], []
    N = len(c)
    for i, (x, y) in enumerate(c):
        t = i / (N - 1)
        w = 0.45 + 1.75 * math.sin(math.pi * 0.5 * t)
        x0, y0 = c[max(0, i - 1)]
        x1, y1 = c[min(N - 1, i + 1)]
        nx, ny = -(y1 - y0), (x1 - x0)
        L = math.hypot(nx, ny) or 1
        up.append((x + nx / L * w, y + ny / L * w))
        dn.append((x - nx / L * w, y - ny / L * w))
    flick = (ex + sg * 14.5 * ws, ey - 9 + dy * 0.8)
    p.fill(up + [flick] + dn[::-1], LASH)


def eye(p, ex, ey, sg, ws, ps):
    mode = ps["eyes"]
    if ps["blink"] and mode in ("open", "half", "focus", "sad", "wide"):
        mode = "closed"
    if mode == "closed":
        p.stroke(path((ex - sg * 10 * ws, ey + 1),
                      ((ex - sg * 4 * ws, ey + 6.5), (ex + sg * 4 * ws, ey + 6.5), (ex + sg * 10.5 * ws, ey + 0.5))),
                 LASH, 2.1)
        p.stroke([(ex + sg * 10.5 * ws, ey + 0.5), (ex + sg * 13.5 * ws, ey - 2)], LASH, 1.2)
        return
    if mode == "happy":
        p.stroke(path((ex - 10 * ws, ey + 3), ((ex - 5 * ws, ey - 7.5), (ex + 5 * ws, ey - 7.5), (ex + 10 * ws, ey + 3))),
                 LASH, 2.3)
        return
    if mode == "dizzy":
        pts = []
        for i in range(40):
            a = i * 0.42
            r = 1 + i * 0.22
            pts.append((ex + r * math.cos(a) * ws, ey + 1 + r * math.sin(a)))
        p.stroke(pts, LASH, 1.2)
        return
    lid = {"half": 0.45, "focus": 0.28, "sad": 0.36}.get(mode, 0.0)
    gx = max(-1.8, min(1.8, ps["lx"] * 2.0)) * ws
    gy = max(-1.6, min(1.8, ps["ly"] * 1.9))
    ir = 0.8 if mode == "wide" else 1.0
    p.fill(ell(ex, ey + 1, 10 * ws, 12.2), EYE_W)
    cx, cy = ex + gx, ey + 2 + gy
    p.fill(ell(cx, cy, 8.2 * ws * ir, 10.4 * ir), IRIS_DK)
    p.fill(ell(cx, cy + 3 * ir, 7 * ws * ir, 7.4 * ir), IRIS)
    p.fill(ell(cx, cy + 6.8 * ir, 4.8 * ws * ir, 3.3 * ir), IRIS_HI)
    p.fill(ell(cx, cy + 0.4, 3.6 * ws * ir, 5 * ir), PUPIL)
    p.fill(ell(cx - 3 * ws, cy - 4.6, 2.9 * ws, 3.5), (255, 255, 255))
    p.fill(ell(cx + 3.3 * ws, cy + 4.6, 1.4 * ws, 1.4, n=10), (255, 255, 255))
    if lid > 0:
        top = ey - 13 + lid * 14
        p.fill([(ex - 12.5 * ws, ey - 17), (ex + 12.5 * ws, ey - 17), (ex + 12.5 * ws, top + 2),
                (ex - 12.5 * ws, top + 2)], SKIN)
    lash_line(p, ex, ey, sg, ws, lid)
    p.stroke(path((ex - sg * 3 * ws, ey + 13.3),
                  ((ex + sg * 1 * ws, ey + 13.9), (ex + sg * 5 * ws, ey + 13.3), (ex + sg * 7.5 * ws, ey + 11.6))),
             LINE_SOFT, 0.9)
    if mode == "sad":
        drop(p, ex + sg * 9 * ws, ey + 15, 2.0)


def brow(p, x, y, sg, mode):
    if mode == "sad":
        pts = [(x - sg * 6, y - 2.5), (x + sg * 6.5, y + 1.8)]
    elif mode == "focus":
        pts = [(x - sg * 6, y + 2.2), (x + sg * 6.5, y - 1.2)]
    elif mode == "up":
        pts = [(x - sg * 6, y - 3), (x, y - 4.5), (x + sg * 6.5, y - 2.5)]
    else:
        pts = path((x - sg * 6, y + 1), ((x - sg * 2, y - 1.5), (x + sg * 3, y - 1.5), (x + sg * 6.5, y + 0.4)), n=6)
    p.stroke(pts, HAIR_DK, 1.15)


def mouth(p, mode, x, y):
    if mode == "open":
        m = path((x - 4.5, y - 1.5), (x + 4.5, y - 1.5), ((x + 4.5, y + 3.2), (x + 2, y + 5.5), (x, y + 5.5)),
                 ((x - 2, y + 5.5), (x - 4.5, y + 3.2), (x - 4.5, y - 1.5)))
        p.shape(m, (198, 86, 76), LINE, 0.8)
        p.fill(ell(x, y + 3.6, 2.4, 1.3, n=12), (242, 146, 136))
    elif mode == "o":
        p.oval(x, y + 1, 2.3, 2.7, (198, 86, 76), LINE, 0.8, n=14)
    elif mode == "flat":
        p.stroke([(x - 3, y + 0.5), (x + 3, y + 0.5)], LINE, 1.0)
    elif mode == "frown":
        p.stroke(path((x - 4, y + 2), ((x - 2, y - 1), (x + 2, y - 1), (x + 4, y + 2)), n=6), LINE, 1.0)
    elif mode == "wavy":
        p.stroke([(x - 5, y + 1), (x - 2.5, y - 0.6), (x, y + 1), (x + 2.5, y - 0.6), (x + 5, y + 1)], LINE, 1.0)
    elif mode == "cat":
        p.stroke(path((x - 5, y - 1), ((x - 4.5, y + 3), (x - 1, y + 3), (x, y)),
                      ((x + 1, y + 3), (x + 4.5, y + 3), (x + 5, y - 1)), n=6), LINE, 1.0)
    else:  # smile
        p.stroke(path((x - 4, y - 1), ((x - 2, y + 2.2), (x + 2, y + 2.2), (x + 4, y - 1)), n=6), LINE, 1.1)


def head(p, ps):
    lx, ly = ps["lx"], ps["ly"]
    sw = ps["sway"] * 3
    p.oval(0, -54, 57, 58, HAIR_SH, LINE, 1.2)
    face = path((-43, -76), (-43, -38), ((-43, -16), (-24, -1), (0, 1)), ((24, -1), (43, -16), (43, -38)), (43, -76))
    p.shape(face, SKIN, LINE, 1.1)
    edge = bang_edge(lx)
    shade = [(x, y + 4.5) for x, y in edge if abs(x) < 41]
    if shade:
        p.fill([(shade[0][0], -84)] + shade + [(shade[-1][0], -84)], SKIN_SH)
    p.push()
    p.tr(lx * 6.5, ly * 4.5)
    for sg in (-1, 1):
        p.fill(ell(sg * 27, -20, 7.5, 3.8), BLUSH)
    for sg in (-1, 1):
        eye(p, sg * 19, -36, sg, 1 - 0.22 * max(0.0, sg * lx), ps)
    mouth(p, ps["mouth"], 0, -15)
    p.pop()
    cap = path((-57, -40), ((-62, -84), (-38, -114), (0, -114)), ((38, -114), (62, -84), (57, -40)))
    p.shape(cap + edge, HAIR, LINE, 1.2)
    # 头顶的光泽(天使环)
    for a, b in ((-34, -20), (-12, 14), (22, 34)):
        p.stroke(path((a, -91 + abs(a) * 0.1), (((a * 2 + b) / 3, -95.5), ((a + 2 * b) / 3, -95.5), (b, -91 + abs(b) * 0.1)), n=6),
                 HAIR_HI, 2.4)
    for x0 in (-18, 20):
        p.stroke(path((x0 * 0.5, -110), ((x0 * 0.75, -102), (x0 * 0.9, -96), (x0, -88))), HAIR_DK, 0.6)
    p.push()
    p.tr(lx * 6.5, ly * 4.5)
    for sg in (-1, 1):
        brow(p, sg * 19, -56, sg, ps["brows"])
    p.pop()
    p.tubes([(path((2, -112), ((3, -124), (15, -132), (19, -124)), ((21, -118), (14, -116), (12, -121)), n=8), 2.2)],
            HAIR, LINE, 0.9)
    for sg in (-1, 1):
        # 脸旁的鬓发: 细一点, 到胸口, 发梢往里卷
        s = sw
        lock = path((sg * 56, -50), ((sg * 59, -24), (sg * 55 + s * 0.4, 2), (sg * 51 + s, 20)),
                    ((sg * 48 + s, 28), (sg * 42 + s, 30), (sg * 41 + s, 24)),
                    ((sg * 45 + s * 0.6, 20), (sg * 47, 4), (sg * 47, -14)),
                    ((sg * 47, -30), (sg * 45, -42), (sg * 42, -52)))
        p.shape(lock, HAIR, LINE, 1.1)
        p.stroke(path((sg * 52, -40), ((sg * 54, -20), (sg * 52, 0), (sg * 48 + s * 0.8, 16))), HAIR_DK, 0.6)
    # 发饰: 橙色小花 + 黑色蝴蝶结 + 流苏
    p.push()
    p.tr(-47, -86)
    p.rot(-15)
    p.shape(path((0, 0), ((-6, -9), (-15, -8), (-14, -1)), ((-13, 5), (-5, 4), (0, 0))), BLACK, LINE, 0.9)
    p.shape(path((0, 0), ((5, -10), (14, -10), (14, -3)), ((14, 3), (6, 4), (0, 0))), BLACK, LINE, 0.9)
    p.shape([(-2, 1), (-7, 20), (-3, 19), (0, 3)], BLACK, LINE, 0.8)
    p.shape([(1, 1), (3, 22), (7, 20), (2, 2)], BLACK, LINE, 0.8)
    flower(p, 0, -1, 7.5)
    p.stroke([(5, 21), (6, 29)], GOLD, 1.0)
    p.oval(6, 30, 1.9, 1.9, GOLD, LINE_SOFT, 0.5, n=10)
    p.shape([(4.5, 31.5), (7.5, 31.5), (8.4, 40), (3.6, 40)], CORAL, LINE, 0.6)
    p.pop()


# ---------------- 手臂与书 ----------------
SHOULDER_X, SHOULDER_Y = 24, -135
ARM1, ARM2 = 15, 14


def solve_arm(S, target, sg):
    dx, dy = target[0] - S[0], target[1] - S[1]
    d0 = math.hypot(dx, dy) or 1e-6
    d = max(abs(ARM1 - ARM2) + 0.5, min(ARM1 + ARM2 - 0.3, d0))
    H = (S[0] + dx / d0 * d, S[1] + dy / d0 * d)
    base = math.atan2(H[1] - S[1], H[0] - S[0])
    a = math.acos(max(-1.0, min(1.0, (ARM1 * ARM1 + d * d - ARM2 * ARM2) / (2 * ARM1 * d))))
    cands = [(S[0] + ARM1 * math.cos(base + s * a), S[1] + ARM1 * math.sin(base + s * a)) for s in (1, -1)]
    E = max(cands, key=lambda e: sg * e[0] + 0.35 * e[1])
    return E, H


def book_closed(p, cx, cy, ang, w, h):
    p.push()
    p.tr(cx, cy)
    p.rot(ang)
    p.shape(rrect(-w / 2, -h / 2, w / 2, h / 2, 2.4), BOOK, LINE, 1.0)
    p.fill([(w / 2 - 3.4, -h / 2 + 1.6), (w / 2 - 0.9, -h / 2 + 1.6), (w / 2 - 0.9, h / 2 - 1.6), (w / 2 - 3.4, h / 2 - 1.6)], PAGE)
    p.fill([(-w / 2 + 0.9, -h / 2 + 1.2), (-w / 2 + 3.6, -h / 2 + 1.2), (-w / 2 + 3.6, h / 2 - 1.2), (-w / 2 + 0.9, h / 2 - 1.2)], BOOK_DK)
    r = rrect(-w / 2 + 5.5, -h / 2 + 3.2, w / 2 - 5.5, h / 2 - 3.2, 1.4)
    p.stroke(r + [r[0]], GOLD, 0.6, cap=False)
    flower(p, 0.4, 0, min(w, h) * 0.18, GOLD, CORAL)
    p.pop()


def book_open(p, cx, cy, ang, w, h):
    p.push()
    p.tr(cx, cy)
    p.rot(ang)
    p.shape(rrect(-w / 2 - 1.8, -h / 2 + 1.5, w / 2 + 1.8, h / 2 + 2.6, 2), BOOK, LINE, 1.0)
    lp = path((0, -h / 2 + 1.5), ((-w * 0.2, -h / 2 - 2), (-w * 0.4, -h / 2 - 1), (-w / 2, -h / 2 + 1)),
              (-w / 2, h / 2), ((-w * 0.4, h / 2 - 1.5), (-w * 0.2, h / 2 - 2), (0, h / 2 + 0.6)), n=6)
    p.shape(lp, PAGE, LINE, 0.8)
    p.shape(mirror(lp), PAGE, LINE, 0.8)
    for j in range(4):
        y = -h / 2 + 6 + j * 4.4
        p.stroke([(-w / 2 + 5, y), (-4.5, y - 0.6)], LINE_SOFT, 0.55)
        p.stroke([(4.5, y - 0.6), (w / 2 - 5 - (7 if j == 3 else 0), y)], LINE_SOFT, 0.55)
    p.pop()


def arms(p, ps):
    hands = ps["hands"]
    joints = []
    for i, sg in enumerate((-1, 1)):
        S = (sg * SHOULDER_X, SHOULDER_Y)
        E, H = solve_arm(S, hands[i], sg)
        joints.append((S, E, H))
    segs = []
    for S, E, H in joints:
        segs += [([S, E], 9.5), ([E, H], 7.0)]
    p.tubes(segs, WHITE)
    for S, E, H in joints:
        p.oval(S[0], S[1] + 1.5, 6.6, 6.2, WHITE, LINE, 1.0)
    bk = ps["book"]
    (_, _, HL), (_, _, HR) = joints
    if bk == "hold":
        book_closed(p, (HL[0] + HR[0]) / 2, (HL[1] + HR[1]) / 2 - 4, -6, 24, 30)
    elif bk == "side":
        book_closed(p, HL[0] - 1, HL[1] - 3, 12, 18, 24)
    elif bk == "drop":
        book_closed(p, HR[0] + 2, HR[1] + 9, 78, 18, 24)
    elif bk in ("read", "write"):
        mx, my = (HL[0] + HR[0]) / 2, (HL[1] + HR[1]) / 2
        if bk == "read":
            book_open(p, mx, my - 5, ps.get("book_ang", 0), 48, 26)
        else:
            book_open(p, -3, -112, -4, 46, 24)
    for (S, E, H), sg in zip(joints, (-1, 1)):
        vx, vy = H[0] - E[0], H[1] - E[1]
        L = math.hypot(vx, vy) or 1
        wx, wy = H[0] - vx / L * 3.4, H[1] - vy / L * 3.4
        p.oval(wx, wy, 4.4, 3.8, WHITE, LINE, 0.8, n=16)
        r = 5.0 if ps.get("open_hand") == sg else 4.3
        p.oval(H[0], H[1], r, r, SKIN, LINE, 0.9, n=18)
    if bk == "write":
        H = HR
        p.tubes([([(H[0] - 2, H[1] + 4), (H[0] + 8, H[1] - 9)], 2.2)], CORAL, LINE, 0.6)
        p.fill([(H[0] - 2.8, H[1] + 3), (H[0] - 0.8, H[1] + 4.6), (H[0] - 3.4, H[1] + 7)], GOLD)


def effects(p, ps):
    hx, hy = ps["hdx"], -196 + ps["hdy"]
    for fx in ps["fx"]:
        kind = fx[0]
        if kind == "spark":
            claude_spark(p, fx[1], fx[2], fx[3])
        elif kind == "star":
            sparkle(p, fx[1], fx[2], fx[3])
        elif kind == "sweat":
            drop(p, hx + 45, hy - 32, 4.2)
        elif kind == "cloud":
            cloud(p, hx, hy - 86, fx[1])
        elif kind == "dots":
            dots_bubble(p, hx + 54, hy - 62, fx[1])
        elif kind == "zzz":
            zzz(p, hx + 42, hy - 58, fx[1])
        elif kind == "heart":
            heart(p, hx + fx[1], hy + fx[2], fx[3])
        elif kind == "check":
            check(p, hx + 52, hy - 64)
        elif kind == "question":
            question(p, hx + 52, hy - 66)
        elif kind == "speed":
            for j in range(3):
                y = -160 + j * 34 + (fx[1] % 2) * 5
                x0 = -84 - (j % 2) * 10
                p.stroke([(x0, y), (x0 - 20, y)], (214, 200, 182), 1.6)
        elif kind == "swirl":
            for j in range(3):
                a = fx[1] + j * 2 * math.pi / 3
                sparkle(p, hx + 42 * math.cos(a), hy - 66 + 9 * math.sin(a), 4.5)


# ---------------- 组装 ----------------
DEFAULT = dict(lean=0.0, sq=1.0, dy=0.0, lift=0.0, hdx=0.0, hdy=0.0, tilt=0.0, lx=0.0, ly=0.0,
               eyes="open", brows="normal", mouth="smile", blink=False,
               hands=((-13, -110), (13, -110)), book="hold", feet=(0, 0, 0, 0), sway=0.0, fx=(),
               open_hand=0, book_ang=0)


def draw_character(p, ps):
    p.push()
    p.tr(FX, FY)
    lift = ps["lift"]
    k = max(0.45, 1 - lift / 70)
    p.fill(ell(0, 1, 46 * k, 5.5 * k), (90, 60, 40, int(46 * k)))
    p.tr(0, -lift + ps["dy"])
    p.rot(ps["lean"])
    sq = ps["sq"]
    p.scl(1 / math.sqrt(sq), sq)
    back_hair(p, ps)
    boots(p, ps)
    skirt(p, ps)
    torso(p, ps)
    capelet(p, ps)
    collar(p, ps)
    p.push()
    p.tr(ps["hdx"], -150 + ps["hdy"])
    p.rot(ps["tilt"])
    p.scl(HEAD_SCALE)
    head(p, ps)
    p.pop()
    arms(p, ps)
    effects(p, ps)
    p.pop()


def render(pose, char_px, mirror_x=False):
    """按姿势画一帧, char_px = 人物高度(像素)。返回 RGBA 图, 尺寸 = 画布 240x360 按比例缩放。"""
    ps = dict(DEFAULT)
    ps.update(pose)
    u = char_px / CHAR_H
    ss = 4 if char_px < 160 else (3 if char_px < 360 else 2)
    p = Painter(u * ss)
    draw_character(p, ps)
    w, h = max(1, round(CW * u)), max(1, round(CH * u))
    img = p.img.convert("RGBa").resize((w, h), Image.LANCZOS).convert("RGBA")
    if mirror_x:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    return img


def canvas_size(char_px):
    u = char_px / CHAR_H
    return max(1, round(CW * u)), max(1, round(CH * u))


# ---------------- 动作(每个动作 = 帧数 + 每帧时长 + 姿势函数) ----------------
def _s(i, n, k=1):
    return math.sin(2 * math.pi * k * i / n)


def _c(i, n, k=1):
    return math.cos(2 * math.pi * k * i / n)


def pose_idle(i, n):
    return dict(dy=_s(i, n) * 0.9, sway=_s(i, n) * 0.3, tilt=_c(i, n) * 1.2)


def pose_look(d):
    a = math.radians(d * 22.5)
    lx, ly = math.sin(a), -math.cos(a)
    return dict(lx=lx, ly=ly, hdx=2.6 * lx, hdy=1.8 * ly, tilt=-2.6 * lx)


def pose_wave(i, n):
    th = math.radians([-28, 0, 28, 0][i % 4])
    ex, ey = 37, -150
    return dict(hands=((-27, -108), (ex + 15 * math.sin(th), ey - 15 * math.cos(th))), book="side",
                mouth="open", eyes="happy" if i % 4 == 2 else "open", tilt=[-2, -4, -2, 0][i % 4],
                open_hand=1, fx=(("star", 58, -176, 4.5),) if i % 4 == 2 else ())


def pose_jump(i, n):
    f = i % 5
    return dict(sq=[0.9, 1.08, 1.04, 1.02, 0.93][f], lift=[0, 20, 32, 16, 0][f],
                hands=[((-21, -110), (21, -110)), ((-31, -168), (31, -168)), ((-34, -170), (34, -170)),
                       ((-36, -146), (36, -146)), ((-22, -113), (22, -113))][f],
                book="none", eyes=["happy", "happy", "open", "open", "happy"][f],
                mouth=["smile", "open", "open", "open", "smile"][f],
                feet=(0, 0, 0, 0) if f in (0, 4) else (-2, -3, 2, -3),
                fx=(("star", -52, -230, 5), ("star", 56, -214, 4)) if f in (1, 2, 3) else ())


def pose_fail(i, n):
    return dict(hdy=4.5, ly=0.6, tilt=1.8 * _s(i, n), eyes="sad", brows="sad", mouth="wavy",
                hands=((-30, -107), (30, -106)), book="drop", dy=2, sq=0.97, sway=0.15 * _s(i, n),
                fx=(("cloud", i), ("sweat",)))


def pose_wait(i, n):
    lx = [-0.55, -0.55, 0.0, 0.55, 0.55, 0.0][i % 6]
    return dict(lx=lx, ly=-0.25, hdx=2 * lx, tilt=[2, 3, 0, -2, -3, 0][i % 6],
                hands=((-11, -122), (11, -122)), book="hold",
                mouth=["flat", "flat", "o", "flat", "flat", "o"][i % 6],
                feet=(0, 0, 0, -2.5) if i % 3 == 1 else (0, 0, 0, 0),
                fx=(("dots", i % 3 + 1),))


def pose_work(i, n):
    sx = _s(i, n)
    fx = []
    for j in range(2):
        t = ((i / n) + j / 2) % 1
        fx.append(("spark", -10 + 24 * j + 6 * math.sin(t * 6), -128 - 30 * t, 4.2 * (1 - t) + 1.2))
    return dict(book="write", hands=((-20, -110), (5 + 7 * sx, -118 + 1.5 * _c(i, n))), eyes="focus",
                brows="focus", mouth="cat", ly=0.4, lx=0.1, tilt=2, dy=0.6 * abs(sx), fx=tuple(fx))


def pose_review(i, n):
    lx = [-0.35, -0.15, 0.05, 0.25, 0.35, 0.0][i % 6]
    f = i % 6
    return dict(book="read", hands=((-21, -116), (21, -116)), lx=lx, ly=0.5,
                hdy=3.2 if f == 5 else 1.4, eyes="half" if f != 5 else "happy",
                mouth="flat" if f != 5 else "smile", tilt=-1.5 * lx,
                fx=(("check",),) if f == 5 else ())


def pose_run(i, n):
    s = _s(i, n)
    return dict(lean=8, lx=0.85, ly=0.05, hdx=2.4, tilt=-2, dy=-2.6 * abs(_s(i, n)),
                hands=((-19 + 10 * s, -121 - 7 * s), (19 + 10 * s, -121 + 7 * s)), book="none",
                feet=(7 * s, -4 * max(0.0, s), -7 * s, -4 * max(0.0, -s)), sway=-0.8 + 0.2 * _c(i, n),
                mouth="open" if i % 4 < 2 else "smile", fx=(("speed", i),) if i % 2 == 0 else ())


def pose_drag(i, n):
    s = _s(i, n)
    return dict(hands=((-25, -170), (25, -170)), book="none", feet=(-1, 4, 1, 4), sway=0.6 * s,
                tilt=4 * s, eyes="wide", brows="up", mouth="o", fx=(("sweat",),))


def pose_fall(i, n):
    return dict(hands=((-34, -164), (34, -164)), book="none", feet=(-2, 2, 2, 2), sway=0.4,
                eyes="wide", brows="up", mouth="open")


def pose_sleep(i, n):
    return dict(eyes="closed", mouth="o", tilt=7, hdy=2.5, dy=_s(i, n) * 1.1, sway=0.1 * _s(i, n),
                fx=(("zzz", i // 2 % 4),))


def pose_eat(i, n):
    return dict(eyes="happy", mouth="cat" if i % 2 else "open", tilt=[3, -3][i % 2],
                fx=(("heart", 44, -70 - 4 * (i % 2), 6.5),))


def pose_dizzy(i, n):
    return dict(eyes="dizzy", mouth="wavy", tilt=6 * _s(i, n), hdx=2 * _s(i, n), sway=0.3 * _s(i, n),
                hands=((-28, -108), (28, -108)), book="none", fx=(("swirl", 2 * math.pi * i / n),))


# 动作名 -> (帧数, 每帧毫秒, 姿势函数)
ACTIONS = {
    "idle": (12, 160, pose_idle),
    "run": (8, 95, pose_run),
    "wave": (4, 150, pose_wave),
    "jump": (5, 110, pose_jump),
    "fail": (8, 170, pose_fail),
    "wait": (6, 260, pose_wait),
    "work": (6, 130, pose_work),
    "review": (6, 300, pose_review),
    "drag": (4, 140, pose_drag),
    "fall": (1, 200, pose_fall),
    "sleep": (8, 320, pose_sleep),
    "eat": (4, 170, pose_eat),
    "dizzy": (6, 120, pose_dizzy),
}


def make_pose(action, i, look=None, blink=False):
    n, _, fn = ACTIONS[action]
    ps = fn(i % n, n)
    if look is not None and action == "idle":
        ps.update(pose_look(look))
    ps["blink"] = blink
    return ps
