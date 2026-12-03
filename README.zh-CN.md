# 克劳德桌宠 · Claude Pet

[English](README.md) | **简体中文**

住在 Windows 和 Mac 桌面上的小桌宠，名字叫克劳德（英文界面叫 Claude）。她会跟着 Claude Code 的工作状态做动作；鼠标放到她身上时，能看到任务进度和套餐额度还剩多少。

> 这是粉丝自制的非官方项目，与 Anthropic 无关，也没有得到 Anthropic 的认可或赞助。Claude 是 Anthropic 的商标。

![平时桌面上只有她；鼠标放上去会出现任务进度、额度和工具条](docs/preview.zh-CN.png)

## 她会做什么

- **跟着 Claude Code 动**：Claude 工作时她也在忙，等你批准时会提醒你，做完了跳一下，出错了会难过。
- **任务进度**：Claude 列了任务清单时，头顶的卡片显示做到第几步。全部做完后，“全部完成”亮一分钟就收起。
- **额度**：显示 5 小时和每周额度还剩多少。5 小时额度剩 20% 和 5% 时各提醒一次。额度是估算的，见下面的“额度估算”。
- **不挡东西**：平时只有她站在任务栏上（Mac 上是程序坞上方），界面都收着。鼠标在她身上停一下，任务卡片和工具条才出来，移开就收起。不想自动隐藏，可以在右键菜单里关掉。
- **工具条**：新建 Claude Code 会话、打开用量页面、展开详细面板。详细面板里有每一步任务、两个额度，还有“新建聊天”“打开 Claude”按钮。
- **陪着你**：眼睛跟着鼠标转，偶尔打个盹、挥挥手；每 45 分钟提醒你喝水，每小时提醒你起来活动。
- **互动**：单击打招呼，双击跳一下，拖动能把她拎起来，滚轮调大小，右键打开菜单（Mac 上按住 Control 单击也行）。
- **其他**：中英文界面（跟着系统语言走，也可以在右键菜单里切换），可以隐藏到托盘（Mac 上是菜单栏）。

她本身不联网，只读本机的文件。

## 下载（Windows）

1. 从[最新的 Release](https://github.com/Al111vin/Claude-Pet/releases/latest) 下载 `ClaudePet-<版本>-windows.zip`，解压到哪儿都行。
2. 运行解压出来的文件夹里的 `ClaudePet.exe`。里面自带 Python，不用另外装。程序没有数字签名，Windows 可能会提示“Windows 已保护你的电脑”：点“更多信息”，再点“仍要运行”。
3. 右键她，打开“连接 Claude Code”，再新开一个 Claude Code 会话。想开机就出来，把“开机自启”也打开。

她的设置存在 `%APPDATA%\Claude Pet`。要卸载：先把这两个开关关掉，右键她选“退出”，再删掉解压出来的文件夹和 `%APPDATA%\Claude Pet`。

## 下载（Mac）

1. 从[最新的 Release](https://github.com/Al111vin/Claude-Pet/releases/latest) 下载 `ClaudePet-<版本>-macos.zip`，打开后把 `Claude Pet.app` 拖进“应用程序”文件夹。
2. 打开 Claude Pet。程序没有经过 Apple 公证，第一次打开时 macOS 会说无法验证它：点“完成”，打开“系统设置 > 隐私与安全性”，往下翻，在“Claude Pet”旁边点“仍要打开”，再确认一次。（macOS 14 及更早的版本，也可以按住 Control 单击这个 App，选“打开”。）
3. 右键（或按住 Control 单击）她，打开“连接 Claude Code”，再新开一个 Claude Code 会话。想登录时就出来，把“登录时打开”也打开。

在 Mac 上她不在程序坞里，而是在菜单栏有个图标，用它显示、隐藏或退出。她的设置存在 `~/Library/Application Support/Claude Pet`。要卸载：先把这两个开关关掉，让她退出，再把 `Claude Pet.app` 和这个文件夹移到废纸篓。

## 需要什么

- Windows 10 或 11，或者 Apple 芯片的 Mac。Mac 下载版要 macOS 11 或更新的版本，在 macOS 15 和 26 上测试过。Intel 芯片的 Mac 可以从源码运行（没测试过）。
- 要和 Claude Code 联动，得装 Claude Code。“新建会话”“新建聊天”“打开 Claude”这几个按钮要装 Claude 桌面版。
- 从源码运行还要 Python 3 和 Pillow（在 Python 3.13、Pillow 13 上测试过）。下载版已经带了。Mac 上请用 [python.org](https://www.python.org/downloads/macos/) 的 Python，它自带 Tk。

## 从源码运行

Windows 上，在仓库文件夹里打开 PowerShell。

1. 装依赖：

   ```powershell
   py -m pip install -r requirements.txt
   ```

2. 运行：

   ```powershell
   pyw desktop_pet.py
   ```

   用 `pyw` 运行不会弹出命令行窗口；没有 `pyw` 的话，用 `pythonw desktop_pet.py` 也一样。她会站在任务栏上，拖到哪儿，下次打开还站在那儿。要退出就右键她，选“退出”。

Mac 上，在仓库文件夹里打开“终端”：

```bash
python3 -m pip install -r requirements.txt
```

```bash
nohup python3 desktop_pet.py >/dev/null 2>&1 &
```

加了 `nohup`，关掉终端她也不会跟着退出。

右键菜单里的开关和下载版一样用。从源码运行时，她的设置存在仓库文件夹里。

## 和 Claude Code 联动

联动靠 Claude Code 的钩子。Claude 开始工作、用完工具、发通知、做完、出错时，钩子会运行桌宠的钩子程序（Windows 下载版是 `claude_pet_hook.exe`，Mac 下载版是 `Claude Pet.app/Contents/MacOS/claude_pet_hook`，源码版是 `hooks/claude_pet_status.py`），把状态和任务进度写进 `~/.claude/pet_status.json` 和 `~/.claude/pet_tasks.json`，桌宠读这两个文件。

右键菜单里的“连接 Claude Code”会帮你把钩子写进 `%USERPROFILE%\.claude\settings.json`（Mac 上是 `~/.claude/settings.json`）。文件里别的内容原样保留，改之前的版本存在旁边的 `settings.json.claude-pet.bak`。关掉开关只会拿掉桌宠的钩子。挪了桌宠的文件夹（或 App），就把开关重新打开一次。不管打开还是关掉，都要新开一个 Claude Code 会话才生效。在 Mac 上，如果 App 还在“下载”文件夹里运行，她会先请你把它挪进“应用程序”：下载的 App 挪动之前，macOS 是从一个临时位置运行它的。

想手动配置的话（Windows 上从源码运行时；Mac 上请用开关）：

1. 把钩子脚本复制到 Claude 的配置文件夹：

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude\hooks" | Out-Null; Copy-Item hooks\claude_pet_status.py "$HOME\.claude\hooks\"
   ```

2. 查一下 `py.exe` 在哪儿：

   ```powershell
   (Get-Command py).Source
   ```

3. 打开 `%USERPROFILE%\.claude\settings.json`（没有就新建一个），把 [`hooks/settings.example.json`](hooks/settings.example.json) 里的 `hooks` 合并进去，再改路径：
   - 把所有的 `YOU` 换成你的 Windows 用户名。
   - 上一步查到的 `py.exe` 如果不在 `C:\Users\你的用户名\AppData\Local\Programs\Python\Launcher\`，就把每个 `command` 换成查到的路径。没有 `py` 的话，用 `(Get-Command python).Source` 查到的 `python.exe` 也行。

   JSON 里的反斜杠要写两个（`\\`）。`settings.json` 里原来就有 `hooks` 的话，把这几个事件加进去，别把原来的覆盖掉。

4. 新开一个 Claude Code 会话，钩子就生效了。

各个钩子对应的状态：

| 钩子事件 | 传给脚本的参数 | 她在做什么 |
| --- | --- | --- |
| `UserPromptSubmit`、`PostToolUse` | `running` | 工作中 |
| `Notification` | `notify` | 等你批准时提醒你；轮到你回复时安静站着 |
| `Stop` | `done` | 做完了，跳一下 |
| `StopFailure` | `failed` | 出错了 |
| `SessionEnd` | `idle` | 会话结束，回到平常 |

## 开机自启 / 登录时打开

在右键菜单里打开“开机自启”。它会把她加进你这个 Windows 账户的开机启动列表，任务管理器的“启动应用”里能看到。关掉就从列表里拿掉，你以前自己放进“启动”文件夹的 `Claude Pet` 快捷方式也会一起删掉。

Mac 上这个开关叫“登录时打开”。它会新建 `~/Library/LaunchAgents/io.github.al111vin.claudepet.plist`，你登录时她就出来（macOS 可能会通知你“已添加后台项目”）。关掉就删掉这个文件。

## 额度估算

桌宠拿不到你真实的套餐额度。它读本机 Claude Code 的对话记录（`~/.claude/projects`），把每次请求的 token 按成本加权，再用你提供的真实读数推算额度有多大。

- 没有读数时，面板上只显示今天用了多少 token。
- 想看还剩百分之多少，就把 [`usage_calibration.example.json`](usage_calibration.example.json) 复制成她设置文件夹里的 `usage_calibration.json`（Windows 下载版是 `%APPDATA%\Claude Pet`，Mac 下载版是 `~/Library/Application Support/Claude Pet`，源码版是仓库文件夹），再换成你自己的读数。读数在 [claude.ai 的用量页面](https://claude.ai/settings/usage)上看：`percent` 是已用的百分比，`resets_at` 是重置时间，`measured_at` 是你看的时间。时间直接写本地时间就行，比如 `2026-11-29T15:10:00`。
- 同一个额度窗口里，读数越多、隔得越久，估算越准。超过 7 天的读数会自动失效。
- 从源码运行、又用 Claude 桌面版的话，也可以在仓库文件夹里开一个 Code 会话，说“校准桌宠用量”，Claude 会按 `CLAUDE.md` 里的步骤帮你记读数。
- 加权方法是按作者自己的读数拟合的，套餐不同可能有偏差，仅供参考。

## 换形象

`pet/atlas.png` 是 8 列 × 11 行的图集，每格 384 × 512 像素，每行是什么动作见 `desktop_pet.py` 里的 `CODEX_ROWS`。换成同样格式的图就能换形象。没有 `pet/atlas.png` 时，会用 `claude_art.py` 里用代码画的备用形象。

## 打包下载版

两个下载版都用 PyInstaller 按 `ClaudePet.spec` 打包。Windows 上：

```powershell
py -m pip install pyinstaller
```

```powershell
py -m PyInstaller ClaudePet.spec --noconfirm
```

会生成 `dist\ClaudePet\`，里面有 `ClaudePet.exe`、`claude_pet_hook.exe`，还有放着 Python、Tk、Pillow 和图集的 `_internal` 文件夹。发 Release 时把整个 `ClaudePet` 文件夹压缩成 zip。

Mac 版由 GitHub Actions（[`.github/workflows/macos.yml`](.github/workflows/macos.yml)）在每次推送时打包，macOS 15 和 26 各打一份。同一次运行还会用 [`.github/scripts/macos_check.py`](.github/scripts/macos_check.py) 检查：真的开几只桌宠，测画面、菜单、菜单栏图标、两个开关和打包出来的 App。发布 Release 时，macOS 15 打的包会作为 `ClaudePet-<版本>-macos.zip` 自动加到 Release 里。想在自己的 Mac 上打包，先运行 `python3 -m pip install pyinstaller`，再运行 `python3 -m PyInstaller ClaudePet.spec --noconfirm`，会生成 `dist/Claude Pet.app`。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `desktop_pet.py` | 桌宠本体（Windows 和 Mac 共用） |
| `pet_macos.py` | 只在 Mac 上用的部分：画她的 Core Animation 图层、菜单栏图标、屏幕大小，用 `ctypes` 调用 |
| `claude_art.py` | 用代码画的备用形象 |
| `pet/atlas.png`、`pet/atlas.json` | 克劳德的图集和格式说明 |
| `hooks/claude_pet_status.py` | Claude Code 的钩子脚本（下载版里是 `claude_pet_hook.exe`） |
| `hooks/settings.example.json` | 钩子配置示例 |
| `usage_calibration.example.json` | 额度读数示例 |
| `ClaudePet.spec` | 打包两个下载版的 PyInstaller 配置 |
| `.github/workflows/macos.yml`、`.github/scripts/macos_check.py` | 在 GitHub Actions 上打包和检查 Mac 版 |
| `third_party/tk-license.terms` | Tcl/Tk 的许可，打进 Mac 版里（Mac 的 Python 不带这个文件） |
| `docs/preview.png`、`docs/preview.zh-CN.png`、`docs/make_preview.py` | README 里的预览图（英文界面、中文界面）和生成它们的脚本（用的是假数据） |
| `CLAUDE.md` | 给 Claude Code 看的开发说明 |

运行后，她的设置文件夹里会出现 `pet_settings.json`（你的设置和位置），出错时还会有 `pet_error.log`。这两个文件和 `usage_calibration.json` 都写进了 `.gitignore`，不会被提交。

## 许可

- 代码：[MIT](LICENSE)。
- 克劳德的形象（`pet/atlas.png`、`docs/` 里的预览图，以及用它做的程序图标）：[CC BY-NC 4.0](pet/LICENSE.md)。可以转载和修改，但要注明出处，不能商用。
