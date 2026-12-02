# -*- mode: python ; coding: utf-8 -*-
"""打包成 Windows 程序(PyInstaller)。在仓库文件夹里运行:

    py -m pip install pyinstaller
    py -m PyInstaller ClaudePet.spec --noconfirm

输出 dist/ClaudePet/:
    ClaudePet.exe        桌宠本体(没有命令行窗口)
    claude_pet_hook.exe  Claude Code 的钩子(就是 hooks/claude_pet_status.py; 右键菜单“连接 Claude Code”会把它写进钩子)
    _internal/           Python、Tk、Pillow 和图集
图标从图集里截她的脸(和托盘图标一样), 生成在 build/ 里, 不进仓库。
"""
import os
import sys

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

sys.path.insert(0, SPECPATH)
import desktop_pet as dp  # noqa: E402

os.makedirs(workpath, exist_ok=True)
ICON = dp.make_tray_icon(dp.load_provider(), os.path.join(workpath, "ClaudePet.ico"), (256, 128, 64, 48, 32, 24, 16))


def version_info(description, name):
    """exe 的“属性 → 详细信息”和任务管理器里显示的名字、版本。"""
    v = tuple(int(x) for x in dp.VERSION.split(".")) + (0,)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=v, prodvers=v),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", description), StringStruct("FileVersion", dp.VERSION),
            StringStruct("ProductName", "Claude Pet"), StringStruct("ProductVersion", dp.VERSION),
            StringStruct("OriginalFilename", name + ".exe"),
            StringStruct("LegalCopyright", "Copyright (c) 2026 Al111vin")])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])])])


# Pillow 里有可选的 numpy 引用, 装了 numpy 就会被整个打进来(26 MB); AVIF 解码器也用不到(7.5 MB, 只读 PNG)。
# 桌宠也不联网, 用不到 ssl。
EXCLUDES = ["numpy", "PIL._avif", "PIL.AvifImagePlugin", "ssl", "_ssl", "unittest", "pydoc", "doctest",
            "setuptools", "pkg_resources"]
pet = Analysis([os.path.join(SPECPATH, "desktop_pet.py")],
               datas=[(os.path.join(SPECPATH, "pet", "atlas.png"), "pet"),
                      (os.path.join(SPECPATH, "pet", "atlas.json"), "pet")],
               excludes=EXCLUDES)
hook = Analysis([os.path.join(SPECPATH, "hooks", "claude_pet_status.py")], excludes=EXCLUDES)

pet_exe = EXE(PYZ(pet.pure), pet.scripts, [], exclude_binaries=True, name="ClaudePet", console=False,
              icon=ICON, upx=False, version=version_info("Claude Pet", "ClaudePet"))
hook_exe = EXE(PYZ(hook.pure), hook.scripts, [], exclude_binaries=True, name="claude_pet_hook", console=True,
               icon=ICON, upx=False, version=version_info("Claude Pet hook for Claude Code", "claude_pet_hook"))
COLLECT(pet_exe, pet.binaries, pet.datas, hook_exe, hook.binaries, hook.datas, upx=False, name="ClaudePet")


# ---- 许可文件和简短说明放在 exe 旁边: 桌宠的代码(MIT)、形象(CC BY-NC), 以及打进去的 Python、Tcl/Tk、Pillow ----
def third_party_licenses():
    import importlib.metadata
    import tkinter
    tcl_lib = tkinter.Tcl().eval("info library")
    # Tcl 和 Tk 用的是同一份许可; python.org 的安装包只带了 Tk 那份
    tcltk = [p for p in (os.path.join(os.path.dirname(tcl_lib), f"tk{tkinter.TkVersion}", "license.terms"),
                         os.path.join(tcl_lib, "license.terms")) if os.path.exists(p)]
    parts = [("Python", os.path.join(sys.base_prefix, "LICENSE.txt")), ("Tcl/Tk", tcltk[0])]
    pillow = importlib.metadata.distribution("pillow")
    parts += [("Pillow", str(pillow.locate_file(f))) for f in pillow.files or []
              if os.path.basename(str(f)).upper().startswith("LICENSE")]
    out = []
    for name, path in parts:
        with open(path, encoding="utf-8", errors="replace") as f:
            out.append(f"{'=' * 78}\n{name}\n{'=' * 78}\n\n{f.read().strip()}\n")
    return "\n\n".join(out)


APP_OUT = os.path.join(DISTPATH, "ClaudePet")
with open(os.path.join(SPECPATH, "LICENSE"), encoding="utf-8") as f:
    mit = f.read()
with open(os.path.join(SPECPATH, "pet", "LICENSE.md"), encoding="utf-8") as f:
    art = f.read().replace("../LICENSE", "LICENSE.txt")
for name, text in (("LICENSE.txt", mit), ("LICENSE-artwork.md", art),
                   ("THIRD-PARTY-LICENSES.txt", third_party_licenses()),
                   ("README.txt", f"""Claude Pet {dp.VERSION}  ·  克劳德桌宠
https://github.com/Al111vin/Claude-Pet

1. Run ClaudePet.exe.  运行 ClaudePet.exe。
2. Right-click her and turn on "Connect to Claude Code", then start a new Claude Code session.
   右键她，打开“连接 Claude Code”，再新开一个 Claude Code 会话。
3. Optional: turn on "Start with Windows" in the same menu.
   想开机自启的话，在同一个菜单里打开“开机自启”。

Keep claude_pet_hook.exe and the _internal folder next to ClaudePet.exe.
claude_pet_hook.exe 和 _internal 文件夹要和 ClaudePet.exe 放在一起。
Settings / 设置: %APPDATA%\\Claude Pet

Unofficial fan project, not affiliated with Anthropic. Claude is a trademark of Anthropic.
粉丝自制的非官方项目，与 Anthropic 无关。Claude 是 Anthropic 的商标。
""")):
    with open(os.path.join(APP_OUT, name), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(text)
