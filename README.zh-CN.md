# 克劳德桌宠 · Claude Pet

[English](README.md) | **简体中文**

住在 Windows 桌面上的小桌宠，名字叫克劳德（英文界面叫 Claude）。她会跟着 Claude Code 的工作状态做动作；鼠标放到她身上时，能看到任务进度和套餐额度还剩多少。

> 这是粉丝自制的非官方项目，与 Anthropic 无关，也没有得到 Anthropic 的认可或赞助。Claude 是 Anthropic 的商标。

![平时桌面上只有她；鼠标放上去会出现任务进度、额度和工具条](docs/preview.zh-CN.png)

## 她会做什么

- **跟着 Claude Code 动**：Claude 工作时她也在忙，等你批准时会提醒你，做完了跳一下，出错了会难过。
- **任务进度**：Claude 列了任务清单时，头顶的卡片显示做到第几步。全部做完后，“全部完成”亮一分钟就收起。
- **额度**：显示 5 小时和每周额度还剩多少。5 小时额度剩 20% 和 5% 时各提醒一次。额度是估算的，见下面的“额度估算”。
- **不挡东西**：平时只有她站在任务栏上，界面都收着。鼠标在她身上停一下，任务卡片和工具条才出来，移开就收起。不想自动隐藏，可以在右键菜单里关掉。
- **工具条**：新建 Claude Code 会话、打开用量页面、展开详细面板。详细面板里有每一步任务、两个额度，还有“新建聊天”“打开 Claude”按钮。
- **陪着你**：眼睛跟着鼠标转，偶尔打个盹、挥挥手；每 45 分钟提醒你喝水，每小时提醒你起来活动。
- **互动**：单击打招呼，双击跳一下，拖动能把她拎起来，滚轮调大小，右键打开菜单。
- **其他**：中英文界面（跟着 Windows 的显示语言走，也可以在右键菜单里切换），可以隐藏到托盘。

她本身不联网，只读本机的文件。

## 下载（Windows）

1. 从[最新的 Release](https://github.com/Al111vin/Claude-Pet/releases/latest) 下载 `ClaudePet-<版本>-windows.zip`，解压到哪儿都行。
2. 运行解压出来的文件夹里的 `ClaudePet.exe`。里面自带 Python，不用另外装。程序没有数字签名，Windows 可能会提示“Windows 已保护你的电脑”：点“更多信息”，再点“仍要运行”。
3. 右键她，打开“连接 Claude Code”，再新开一个 Claude Code 会话。想开机就出来，把“开机自启”也打开。

她的设置存在 `%APPDATA%\Claude Pet`。要卸载：先把这两个开关关掉，右键她选“退出”，再删掉解压出来的文件夹和 `%APPDATA%\Claude Pet`。

Mac 版正在做。

## 需要什么

- Windows 10 或 11。透明窗口和托盘图标用的是 Windows 的接口。
- 要和 Claude Code 联动，得装 Claude Code。“新建会话”“新建聊天”“打开 Claude”这几个按钮要装 Claude 桌面版。
- 从源码运行还要 Python 3 和 Pillow（在 Python 3.13、Pillow 13 上测试过）。下载版已经带了。

## 从源码运行

在仓库文件夹里打开 PowerShell。

1. 装依赖：

   ```powershell
   py -m pip install -r requirements.txt
   ```

2. 运行：

   ```powershell
   pyw desktop_pet.py
   ```

   用 `pyw` 运行不会弹出命令行窗口；没有 `pyw` 的话，用 `pythonw desktop_pet.py` 也一样。她会站在任务栏上，拖到哪儿，下次打开还站在那儿。要退出就右键她，选“退出”。

右键菜单里的开关和下载版一样用。从源码运行时，她的设置存在仓库文件夹里。

## 和 Claude Code 联动

联动靠 Claude Code 的钩子。Claude 开始工作、用完工具、发通知、做完、出错时，钩子会运行桌宠的钩子程序（下载版是 `claude_pet_hook.exe`，源码版是 `hooks/claude_pet_status.py`），把状态和任务进度写进 `~/.claude/pet_status.json` 和 `~/.claude/pet_tasks.json`，桌宠读这两个文件。

右键菜单里的“连接 Claude Code”会帮你把钩子写进 `%USERPROFILE%\.claude\settings.json`。文件里别的内容原样保留，改之前的版本存在旁边的 `settings.json.claude-pet.bak`。关掉开关只会拿掉桌宠的钩子。挪了桌宠的文件夹，就把开关重新打开一次。不管打开还是关掉，都要新开一个 Claude Code 会话才生效。

想手动配置的话（从源码运行时）：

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

## 开机自启

在右键菜单里打开“开机自启”。它会把她加进你这个 Windows 账户的开机启动列表，任务管理器的“启动应用”里能看到。关掉就从列表里拿掉，你以前自己放进“启动”文件夹的 `Claude Pet` 快捷方式也会一起删掉。

## 额度估算

桌宠拿不到你真实的套餐额度。它读本机 Claude Code 的对话记录（`~/.claude/projects`），把每次请求的 token 按成本加权，再用你提供的真实读数推算额度有多大。

- 没有读数时，面板上只显示今天用了多少 token。
- 想看还剩百分之多少，就把 [`usage_calibration.example.json`](usage_calibration.example.json) 复制成她设置文件夹里的 `usage_calibration.json`（下载版是 `%APPDATA%\Claude Pet`，源码版是仓库文件夹），再换成你自己的读数。读数在 [claude.ai 的用量页面](https://claude.ai/settings/usage)上看：`percent` 是已用的百分比，`resets_at` 是重置时间，`measured_at` 是你看的时间。时间直接写本地时间就行，比如 `2026-11-29T15:10:00`。
- 同一个额度窗口里，读数越多、隔得越久，估算越准。超过 7 天的读数会自动失效。
- 从源码运行、又用 Claude 桌面版的话，也可以在仓库文件夹里开一个 Code 会话，说“校准桌宠用量”，Claude 会按 `CLAUDE.md` 里的步骤帮你记读数。
- 加权方法是按作者自己的读数拟合的，套餐不同可能有偏差，仅供参考。

## 换形象

`pet/atlas.png` 是 8 列 × 11 行的图集，每格 384 × 512 像素，每行是什么动作见 `desktop_pet.py` 里的 `CODEX_ROWS`。换成同样格式的图就能换形象。没有 `pet/atlas.png` 时，会用 `claude_art.py` 里用代码画的备用形象。

## 打包下载版

Windows 下载版用 PyInstaller 按 `ClaudePet.spec` 打包：

```powershell
py -m pip install pyinstaller
```

```powershell
py -m PyInstaller ClaudePet.spec --noconfirm
```

会生成 `dist\ClaudePet\`，里面有 `ClaudePet.exe`、`claude_pet_hook.exe`，还有放着 Python、Tk、Pillow 和图集的 `_internal` 文件夹。发 Release 时把整个 `ClaudePet` 文件夹压缩成 zip。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `desktop_pet.py` | 桌宠本体 |
| `claude_art.py` | 用代码画的备用形象 |
| `pet/atlas.png`、`pet/atlas.json` | 克劳德的图集和格式说明 |
| `hooks/claude_pet_status.py` | Claude Code 的钩子脚本（下载版里是 `claude_pet_hook.exe`） |
| `hooks/settings.example.json` | 钩子配置示例 |
| `usage_calibration.example.json` | 额度读数示例 |
| `ClaudePet.spec` | 打包 Windows 下载版的 PyInstaller 配置 |
| `docs/preview.png`、`docs/preview.zh-CN.png`、`docs/make_preview.py` | README 里的预览图（英文界面、中文界面）和生成它们的脚本（用的是假数据） |
| `CLAUDE.md` | 给 Claude Code 看的开发说明 |

运行后，她的设置文件夹里会出现 `pet_settings.json`（你的设置和位置），出错时还会有 `pet_error.log`。这两个文件和 `usage_calibration.json` 都写进了 `.gitignore`，不会被提交。

## 许可

- 代码：[MIT](LICENSE)。
- 克劳德的形象（`pet/atlas.png`、`docs/` 里的预览图，以及用它做的程序图标）：[CC BY-NC 4.0](pet/LICENSE.md)。可以转载和修改，但要注明出处，不能商用。
