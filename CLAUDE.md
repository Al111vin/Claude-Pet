# Claude 桌宠

- 名字：中文界面叫“克劳德”，英文界面叫 Claude（`TEXT` 里的 `pet_name`、`tray_name`）。
- `desktop_pet.py`：桌宠本体（Tkinter + Pillow，逐像素透明窗口）。用 `pyw desktop_pet.py` 运行；开机自启的快捷方式在 Windows“启动”文件夹里，名为 `Claude Pet.lnk`。Windows 和 Mac 共用这一个文件（`WINDOWS` / `MACOS` 分开的地方），Mac 的底层在 `pet_macos.py`（见下面“Mac 版”）。
- `claude_art.py`：代码画的备用形象。`pet/atlas.png` + `pet/atlas.json` 存在时优先用 Codex 生成的图集（8 列 x 11 行）。
- 状态联动：`~/.claude/settings.json` 里的钩子调用 `~/.claude/hooks/claude_pet_status.py`，写 `~/.claude/pet_status.json`（工作状态）和 `~/.claude/pet_tasks.json`（任务进度）。项目里的 `hooks/claude_pet_status.py` 是它的副本（给别人用），改钩子时两边一起改；钩子配置改了也要同步 `hooks/settings.example.json` 和 `desktop_pet.py` 里的 `HOOK_EVENTS`。
- 右键菜单的两个开关：“连接 Claude Code”（`set_hooks`）往 `~/.claude/settings.json` 里写 / 删桌宠的钩子（命令或参数里带 `claude_pet_status` / `claude_pet_hook` 的就算桌宠的），别的内容原样保留，改之前备份成 `settings.json.claude-pet.bak`；打包版指向 `claude_pet_hook.exe`，源码版把脚本复制到 `~/.claude/hooks/` 再用 py.exe 跑。“开机自启”（`set_autostart`）写注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `Claude Pet`；“启动”文件夹里的 `Claude Pet.lnk` 也算开着，关掉时一起删。
- 打包版（`FROZEN`）：图集从包里读（`ASSET_DIR`），设置、读数、错误日志放 `%APPDATA%\Claude Pet`（`DATA_DIR`）。源码版还是放仓库文件夹；用户自己用的是源码版。
- 界面文字：都在 `desktop_pet.py` 的 `TEXT` 里（`zh` / `en` 两套，键要一一对应），代码里用 `tr("键")` 取。右键菜单“语言”切换，存在 `pet_settings.json` 的 `lang`。还没存过 `lang` 时（第一次打开）按 Windows 显示语言选（`system_lang`）：中文系统用 zh，其他都用 en。
- 额度显示的是“还剩多少”（100% − 估算的已用量），剩 20% / 5% 时各提醒一次。
- 任务显示（`Pet.task_visible`）：全部做完后头顶卡片的“全部完成”只亮 1 分钟（`TASK_DONE_SECS`），然后卡片和详细面板里都收起；没做完但 20 分钟没动静也收起（`TASK_IDLE_SECS`），除非 Claude 正在忙这个会话（按 `pet_status.json` 里的 `session` 判断）。面板没有任务时整块不显示，只剩额度和按钮。
- 待机不抖：图集里 6 张 idle 帧是分开画的，相邻两帧轮廓差 6–9%，轮着播就像一直在抖。所以待机只站一张（`AtlasArt.steady_idle`）：眼睛跟着鼠标时用 look 那 16 帧（同一张画，只有眼睛和头在转；`Pet.update_look` 多留 4° 余量，鼠标在两个方向中间时不来回跳），关了“眼睛跟着鼠标”就用 idle 第 0 帧。平时随机动作只有待机（15–40 秒）、打盹、挥手（`next_action`），不随机播工作 / 等待 / 看书 / 跳。Claude 做完了（先跳一下）和“轮到你”（`CALM_STATUS`）也安静站着，只有工作中和要你确认时才播动画。
- 自动隐藏界面（默认开，`pet_settings.json` 的 `autohide`，右键菜单“自动隐藏界面”可关）：详细面板、头顶卡片、工具条平时都不画，只剩人物；鼠标在她身上停 0.2 秒（`HOVER_SHOW_SECS`）才出来，出来以后整块界面范围内都算在她身上（`hover_box`），离开 0.8 秒（`HOVER_HIDE_SECS`）收起。每帧读鼠标位置来判断（`Pet.poll_hover`），不靠鼠标事件，鼠标停着不动也不会收。窗口照样留着面板的位置，只是不画，所以出来、收起时她不会跳。说话气泡不受影响，界面收着时照常冒出来。
- 隐藏：右键菜单“隐藏到托盘”（`Pet.hide` / `show_pet`），只留右下角托盘图标（`TrayIcon`：自己的线程和消息循环，事件经队列交给主循环）。单击图标显示/隐藏，右键图标是“显示/隐藏、退出”；再运行一次程序也会叫她出来（新进程按窗口类名 `ClaudeDesktopPetTray` 找到托盘窗口发消息后自己退出）。
- 重启桌宠别强杀（托盘会留个空壳图标）：`taskkill /pid <pythonw 的 pid>`（不加 /F）或给托盘窗口发 WM_CLOSE，她会正常退出并记住位置和详细面板是否展开（`pet_settings.json` 的 `cx`、`panel`），再从“启动”文件夹的快捷方式打开。用户习惯让面板保持展开（平时自动隐藏，鼠标放到她身上时看额度和任务），别在重启时把它弄收起。

## 校准额度估算

桌宠拿不到真实的套餐额度，它用 `usage_calibration.json` 里的真实读数，拟合“百分比 = 本地看不到的用量 + 本地加权用量 / 额度”来估算。
用户说“校准桌宠用量”（英文 README 里写的是 “calibrate the pet's usage”）时：

1. 用 `get_usage` 工具读当前的 5 小时和每周额度（percentUsed、resetsAt）。
2. 往 `usage_calibration.json` 的 `samples` 里追加两条（没有这个文件就照 `usage_calibration.example.json` 新建）：
   `{"window": "five_hour" 或 "seven_day", "percent": 整数, "resets_at": resetsAt, "measured_at": 现在的 UTC 时间}`。
3. 同一个窗口里的读数越多、跨度越大，估算越准；超过 7 天的读数会自动失效。

官方规则（2026-11-28 用读数核对过）：
- 5 小时窗口从上个窗口重置后第一次请求所在的 10 分钟整点开始（16:16 发消息 → 16:10–21:10）。重置后没再用过，就显示 0%。请求时间取对话记录里的 `api-request` 行。
- 加权：缓存读取按 0.04 算（`READ_WEIGHT`，不是 API 价格的 0.1），Haiku 打 0.2 折，Sonnet 打 0.6 折。按 0.1 算时，估算只有官方的一半左右。

## 打包和发布（Windows 下载版；Mac 版见下面）

- 打包：`py -m PyInstaller ClaudePet.spec --noconfirm` → `dist/ClaudePet/`：`ClaudePet.exe`（没有命令行窗口）、`claude_pet_hook.exe`（命令行程序，和 py.exe 一样被钩子调用时不弹窗）、`_internal`，旁边还有许可文件和 README.txt（spec 最后生成）。spec 里排除了 numpy、AVIF 解码器和 ssl，整个包约 50 MB。exe 图标在打包时从图集截脸生成（`make_tray_icon`），不进仓库。
- 版本号是 `desktop_pet.py` 的 `VERSION`，exe 的属性里也用它。发版：改 `VERSION` → 打包 → 测试 → 把 `dist/ClaudePet` 整个压成 `release/ClaudePet-v<版本>-windows.zip` → 用户在 GitHub 网页上新建 Release（标签 `v<版本>`）并上传 zip。`build/`、`dist/`、`release/` 在 `.gitignore` 里。
- 测试打包版：钩子 exe 用临时的 `USERPROFILE` 跑，别写真的 `~/.claude`。桌宠 exe 和源码版用同一个互斥锁（只能开一只），测之前让用户的源码版正常退出（给托盘窗口发 WM_CLOSE），测完从“启动”文件夹的快捷方式打开她；测完删掉 `%APPDATA%\Claude Pet`。测开关时把 `CLAUDE_SETTINGS`、`LOG_FILE`、`RUN_KEY`、`startup_dir` 指到临时的地方，别动真的 settings.json、pet_error.log 和开机启动项。

## Mac 版

- `pet_macos.py` 用 ctypes 直接调 Objective-C（不装 PyObjC），只在 Mac 上导入，导入失败时退回 Tk 自己的透明窗口（`MAC_IMPORT_ERROR` 记进错误日志）：`screen_info`（主屏幕去掉菜单栏和程序坞的范围，单位是点，和 Retina 倍数）、`LayerSurface`（在 Tk 窗口上叠一层 CALayer，按真实像素显示整帧，Retina 上也清楚）、`MenuBarIcon`（菜单栏图标，用法和 Windows 的 `TrayIcon` 一样）。
- 退回 Tk 自己画（没有 CALayer）时：Tk 在 Mac 上把图片按 SourceAtop 画进窗口（只画在已经不透明的地方），透明窗口上直接画什么都看不见。所以 `Pet.show` 先垫一张同样形状的黑白位图（XBM 做的 `BitmapImage`，位图照常画），再把 PNG 画在上面；边缘按一半透明度切齐。
- 坐标：桌宠内部都按屏幕像素算；`Pet.ps` = 一个 Tk 坐标单位是几个像素（Windows 1，Mac Retina 2）。和 Tk 打交道时换算：窗口位置 / 大小除以 `ps`（`move_window`、`layout`），鼠标位置和事件坐标乘以 `ps`（`pointer`、`on_press` 等）；右键菜单本身按 Tk 坐标画。Mac 上 `k = ps`。排查用的环境变量：`CLAUDE_PET_PIXEL_SCALE=2`（按两倍画）、`CLAUDE_PET_NO_LAYER=1`（不用 CALayer）。
- Mac 上的不同：右键是 Tk 的 2 号键，也认 Control + 单击；只开一只靠锁住 `~/Library/Caches/claude-pet.lock`（里面是 pid，第二只给它发 SIGUSR1 叫她出来）；SIGTERM、注销 = 正常退出；“开机自启”叫“登录时打开”，写 `~/Library/LaunchAgents/io.github.al111vin.claudepet.plist`；打包版的数据放 `~/Library/Application Support/Claude Pet`，钩子程序是 `Claude Pet.app/Contents/MacOS/claude_pet_hook`；有菜单栏图标时不在程序坞里显示。下载版没签名，还在“下载”里运行时（App Translocation）两个开关先提示挪进“应用程序”（`app_needs_move`）。
- 打包在 GitHub Actions 上做（`.github/workflows/macos.yml`，macos-15 和 macos-26 两台，Apple 芯片）：同一个 `ClaudePet.spec` 在 Mac 上出 `dist/Claude Pet.app`（Mac 的 Python 不带 Tcl/Tk 的许可文件，用仓库里的 `third_party/tk-license.terms`，是从 Windows 的 Python 原样复制的）。每次推送都跑 `.github/scripts/macos_check.py`：pyflakes、源码版（1 倍 / 2 倍 / 不用 CALayer 各开一只真的桌宠：截图对比画面是不是正的、透明的地方透不透，右键菜单、拖动、滚轮、菜单栏图标、再开一次、SIGTERM），打包版（包结构、签名、钩子程序、启动 / 第二只 / 退出）。都用临时 HOME。
- 看结果：任务日志要登录，但注释（annotation）匿名能读：`GET https://api.github.com/repos/Al111vin/Claude-Pet/actions/runs` → `.../runs/<id>/jobs` → `.../check-runs/<job id>/annotations`。每一步有 `summary <检查名>`（长了分成 `1/2` 几条）列出 PASS / FAIL。步骤的注释一条最多 4096 个字符，放不下截图：截图在每个任务另建的 check run `screenshots (macos-15)` 的注释里（`GET .../commits/<sha>/check-runs` 找到它，再读它的 annotations），标题 `img <检查名> <图名> i/n`，几条拼起来是 base64 JPEG。测试版的 .app 在这次运行的 artifact `ClaudePet-macos-15`（要登录下载，压缩包里还有一层 zip）。
- 发布：GitHub 上发布 Release 时，工作流把 macos-15 打的 `ClaudePet-v<版本>-macos.zip` 自动加到 Release 里（检查都过了才加）。用户自己的 Mac 用来测试，Intel Mac 还没打包。

## 上传 GitHub

- `pet_settings.json`、`usage_calibration.json`、`pet_error.log` 是个人数据，在 `.gitignore` 里，别提交，也别把里面的内容写进 README 或示例文件。
- 给别人看的说明以英文为主：`README.md` 是英文版，`README.zh-CN.md` 是中文版，顶上互相链接，两份内容要一致。改了功能、钩子或安装方式，两份都要改。`pet/LICENSE.md`（英文在前）、示例文件里的说明、`.gitignore` 的注释也用英文。
- 预览图用 `docs/make_preview.py` 重新生成：`py docs/make_preview.py` 出英文界面的 `docs/preview.png`（`README.md` 用），`py docs/make_preview.py zh` 出中文界面的 `docs/preview.zh-CN.png`（`README.zh-CN.md` 用）。在屏幕外开桌宠，任务和额度都是假数据。别拿真窗口截图，会带上真实的任务和额度。
- 许可：代码用 MIT（`LICENSE`），克劳德的形象用 CC BY-NC 4.0（`pet/LICENSE.md`）。
- 这台电脑没装独立的 Git：命令行用 GitHub Desktop 自带的 `%LOCALAPPDATA%\GitHubDesktop\app-*\resources\app\git\cmd\git.exe`（不在 PATH 上）。用户要求时可以用它提交；推送在 GitHub Desktop 里做（用户点 Push origin）。
- 仓库是公开的 https://github.com/Al111vin/Claude-Pet 。提交署名用 Al111vin + GitHub 隐私邮箱（只设在这个仓库的 `.git/config` 里），别换成全局设置里的邮箱。
