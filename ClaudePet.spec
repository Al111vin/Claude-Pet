# -*- mode: python ; coding: utf-8 -*-
"""打包成 Windows 程序 / Mac 程序(PyInstaller)。在仓库文件夹里运行:

    py -m pip install pyinstaller                 (Mac: python3 -m pip install pyinstaller pillow)
    py -m PyInstaller ClaudePet.spec --noconfirm  (Mac: python3 -m PyInstaller ClaudePet.spec --noconfirm)

Windows 输出 dist/ClaudePet/:
    ClaudePet.exe        桌宠本体(没有命令行窗口)
    claude_pet_hook.exe  Claude Code 的钩子(就是 hooks/claude_pet_status.py; 右键菜单“连接 Claude Code”会把它写进钩子)
    _internal/           Python、Tk、Pillow 和图集
    旁边还有许可文件和 README.txt
Mac 输出 dist/Claude Pet.app(在哪种芯片的 Mac 上打包就是哪种; 发布的是 GitHub Actions 打的, 见 .github/workflows/macos.yml):
    Contents/MacOS/Claude Pet       桌宠本体(不在程序坞里显示, 图标在菜单栏)
    Contents/MacOS/claude_pet_hook  钩子
    Contents/Resources/licenses/    许可文件(放在包里面, 不然会破坏签名)
图标从图集里截她的脸(和托盘图标一样), 生成在 build/ 里, 不进仓库。
"""
import glob
import os
import sys

sys.path.insert(0, SPECPATH)
import desktop_pet as dp  # noqa: E402

MACOS = sys.platform == "darwin"
os.makedirs(workpath, exist_ok=True)
COPYRIGHT = "Copyright (c) 2026 Al111vin"


# ---- 许可: 桌宠的代码(MIT)、形象(CC BY-NC), 以及打进去的 Python、Tcl/Tk、Pillow ----
def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().strip()


def third_party_licenses():
    import importlib.metadata
    import tkinter
    tcl_lib = tkinter.Tcl().eval("info library")
    lib = os.path.dirname(tcl_lib)
    stdlib = os.path.dirname(os.__file__)
    # Python 的许可: Windows 在安装文件夹里, Mac / Linux 在标准库文件夹里
    py = [p for p in (os.path.join(sys.base_prefix, "LICENSE.txt"), os.path.join(stdlib, "LICENSE.txt"))
          if os.path.exists(p)]
    # Tcl 和 Tk 用的是同一份许可; python.org 的 Windows 安装包只带了 Tk 那份, Mac 安装包一份都没带,
    # 就用仓库里 third_party/tk-license.terms(从 Windows 的 Python 里原样复制的)
    tcltk = [p for p in (os.path.join(lib, f"tk{tkinter.TkVersion}", "license.terms"),
                         os.path.join(tcl_lib, "license.terms"), *sorted(glob.glob(os.path.join(lib, "t*", "license.terms"))),
                         os.path.join(SPECPATH, "third_party", "tk-license.terms"))
             if os.path.exists(p)]
    if not py:
        raise SystemExit(f"Python LICENSE.txt not found in {sys.base_prefix} or {stdlib}")
    if not tcltk:
        raise SystemExit("Tcl/Tk license.terms not found")
    parts = [("Python", _read(py[0])), ("Tcl/Tk", _read(tcltk[0]))]
    pillow = importlib.metadata.distribution("pillow")
    parts += [("Pillow", _read(pillow.locate_file(f))) for f in pillow.files or []
              if os.path.basename(str(f)).upper().startswith("LICENSE")]
    return "\n\n".join(f"{'=' * 78}\n{name}\n{'=' * 78}\n\n{text}\n" for name, text in parts)


def license_files():
    """[(文件名, 内容)]: 代码许可、形象许可、第三方许可。"""
    art = _read(os.path.join(SPECPATH, "pet", "LICENSE.md")).replace("../LICENSE", "LICENSE.txt")
    return [("LICENSE.txt", _read(os.path.join(SPECPATH, "LICENSE")) + "\n"), ("LICENSE-artwork.md", art + "\n"),
            ("THIRD-PARTY-LICENSES.txt", third_party_licenses())]


# Pillow 里有可选的 numpy 引用, 装了 numpy 就会被整个打进来(26 MB); AVIF 解码器也用不到(7.5 MB, 只读 PNG)。
# 桌宠也不联网, 用不到 ssl。
EXCLUDES = ["numpy", "PIL._avif", "PIL.AvifImagePlugin", "ssl", "_ssl", "unittest", "pydoc", "doctest",
            "setuptools", "pkg_resources"]
DATAS = [(os.path.join(SPECPATH, "pet", "atlas.png"), "pet"), (os.path.join(SPECPATH, "pet", "atlas.json"), "pet")]

if MACOS:
    # 许可文件先写到 build/ 里, 当成数据打进 Contents/Resources/licenses(.app 签名以后不能再往里加文件)
    LIC_DIR = os.path.join(workpath, "licenses")
    os.makedirs(LIC_DIR, exist_ok=True)
    for name, text in license_files():
        with open(os.path.join(LIC_DIR, name), "w", encoding="utf-8") as f:
            f.write(text)
        DATAS.append((os.path.join(LIC_DIR, name), "licenses"))
    ICON = dp.make_tray_icon(dp.load_provider(), os.path.join(workpath, "Claude Pet.icns"))

    pet = Analysis([os.path.join(SPECPATH, "desktop_pet.py")], datas=DATAS, excludes=EXCLUDES)
    hook = Analysis([os.path.join(SPECPATH, "hooks", "claude_pet_status.py")], excludes=EXCLUDES)
    pet_exe = EXE(PYZ(pet.pure), pet.scripts, [], exclude_binaries=True, name="Claude Pet", console=False,
                  upx=False)                                # 图标给 BUNDLE(.app 的图标)
    hook_exe = EXE(PYZ(hook.pure), hook.scripts, [], exclude_binaries=True, name="claude_pet_hook", console=True,
                   upx=False)
    # 第一个程序(Claude Pet)是 .app 的主程序
    coll = COLLECT(pet_exe, pet.binaries, pet.datas, hook_exe, hook.binaries, hook.datas, upx=False,
                   name="Claude Pet")
    BUNDLE(coll, name="Claude Pet.app", icon=ICON, bundle_identifier=dp.BUNDLE_ID, version=dp.VERSION,
           info_plist={
               "CFBundleVersion": dp.VERSION,
               "LSUIElement": True,                 # 不在程序坞里显示: 她自己在桌面上, 图标在菜单栏
               "LSBackgroundOnly": False,           # 最后一个程序(钩子)是命令行程序, PyInstaller 会默认设成 True
               "NSHighResolutionCapable": True,
               "LSMinimumSystemVersion": "11.0",
               "LSApplicationCategoryType": "public.app-category.entertainment",
               "NSHumanReadableCopyright": COPYRIGHT,
           })
else:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)

    ICON = dp.make_tray_icon(dp.load_provider(), os.path.join(workpath, "ClaudePet.ico"),
                             (256, 128, 64, 48, 32, 24, 16))

    def version_info(description, name):
        """exe 的“属性 → 详细信息”和任务管理器里显示的名字、版本。"""
        v = tuple(int(x) for x in dp.VERSION.split(".")) + (0,)
        return VSVersionInfo(
            ffi=FixedFileInfo(filevers=v, prodvers=v),
            kids=[StringFileInfo([StringTable("040904B0", [
                StringStruct("FileDescription", description), StringStruct("FileVersion", dp.VERSION),
                StringStruct("ProductName", "Claude Pet"), StringStruct("ProductVersion", dp.VERSION),
                StringStruct("OriginalFilename", name + ".exe"),
                StringStruct("LegalCopyright", COPYRIGHT)])]),
                VarFileInfo([VarStruct("Translation", [1033, 1200])])])

    pet = Analysis([os.path.join(SPECPATH, "desktop_pet.py")], datas=DATAS,
                   excludes=EXCLUDES + ["pet_macos"])          # Mac 的底层, Windows 上用不到
    hook = Analysis([os.path.join(SPECPATH, "hooks", "claude_pet_status.py")], excludes=EXCLUDES)
    pet_exe = EXE(PYZ(pet.pure), pet.scripts, [], exclude_binaries=True, name="ClaudePet", console=False,
                  icon=ICON, upx=False, version=version_info("Claude Pet", "ClaudePet"))
    hook_exe = EXE(PYZ(hook.pure), hook.scripts, [], exclude_binaries=True, name="claude_pet_hook", console=True,
                   icon=ICON, upx=False, version=version_info("Claude Pet hook for Claude Code", "claude_pet_hook"))
    COLLECT(pet_exe, pet.binaries, pet.datas, hook_exe, hook.binaries, hook.datas, upx=False, name="ClaudePet")

    # 许可文件和简短说明放在 exe 旁边
    APP_OUT = os.path.join(DISTPATH, "ClaudePet")
    for name, text in license_files() + [("README.txt", f"""Claude Pet {dp.VERSION}  ·  克劳德桌宠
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
""")]:
        with open(os.path.join(APP_OUT, name), "w", encoding="utf-8", newline="\r\n") as f:
            f.write(text)
