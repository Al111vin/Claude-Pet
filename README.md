# Claude Pet

**English** | [简体中文](README.zh-CN.md)

A little desktop pet for Windows and macOS. Her name is Claude (克劳德 in the Chinese UI). She reacts to what Claude Code is doing, and when you hover over her, she shows your task progress and how much of your plan usage is left.

> This is an unofficial fan project. It is not affiliated with, endorsed by, or sponsored by Anthropic. Claude is a trademark of Anthropic.

![Usually it's just her on the desktop; hover over her to show task progress, usage and the toolbar](docs/preview.png)

## What she does

- **Follows Claude Code**: she gets busy while Claude works, nudges you when Claude needs your approval, hops when it's done, and looks upset when something goes wrong.
- **Task progress**: when Claude makes a task list, the card above her head shows which step it's on. When every step is done, "All done" stays up for a minute, then the card tucks away.
- **Usage**: shows how much of your 5-hour and weekly limits is left, and warns you when the 5-hour limit is down to 20% and again at 5%. The numbers are estimates; see [Usage estimate](#usage-estimate).
- **Stays out of the way**: most of the time it's just her, standing on the taskbar (or above the Dock on a Mac). Rest the mouse on her for a moment and the task card and toolbar appear; move away and they tuck away again. You can turn this off in the right-click menu.
- **Toolbar**: start a new Claude Code session, open the usage page, or expand the details panel. The panel lists every step of the task and both limits, and has "New chat" and "Open Claude" buttons.
- **Keeps you company**: her eyes follow the mouse, and now and then she naps or waves. She reminds you to drink some water every 45 minutes and to get up and move every hour.
- **Play with her**: click to say hi, double-click to make her jump, drag to pick her up, scroll to resize her, right-click for the menu (Control-click works too on a Mac).
- **Also**: English and Chinese UI (it follows your system language, and you can switch in the right-click menu), and she can hide in the system tray (the menu bar on a Mac).

The pet itself never goes online; it only reads files on your computer.

## Download (Windows)

1. Download `ClaudePet-<version>-windows.zip` from the [latest release](https://github.com/Al111vin/Claude-Pet/releases/latest) and unzip it wherever you like.
2. Run `ClaudePet.exe` in the unzipped folder. Python comes bundled, so there's nothing else to install. The app isn't code-signed, so Windows may say "Windows protected your PC": click **More info**, then **Run anyway**.
3. Right-click her, turn on **Connect to Claude Code**, and start a new Claude Code session. To have her start when you sign in to Windows, turn on **Start with Windows** too.

She keeps her settings in `%APPDATA%\Claude Pet`. To uninstall, turn both switches off, right-click her and choose Quit, then delete the unzipped folder and `%APPDATA%\Claude Pet`.

## Download (macOS)

1. Download `ClaudePet-<version>-macos.zip` from the [latest release](https://github.com/Al111vin/Claude-Pet/releases/latest), open it, and drag `Claude Pet.app` into your Applications folder.
2. Open Claude Pet. The app isn't notarized by Apple, so the first time macOS says it can't verify it: click **Done**, go to **System Settings > Privacy & Security**, scroll down and click **Open Anyway** next to "Claude Pet", then confirm. (On macOS 14 or earlier, you can instead Control-click the app and choose **Open**.)
3. Right-click (or Control-click) her, turn on **Connect to Claude Code**, and start a new Claude Code session. To have her open when you log in, turn on **Open at Login** too.

On a Mac she has a menu bar icon instead of a Dock icon; use it to show, hide or quit her. She keeps her settings in `~/Library/Application Support/Claude Pet`. To uninstall, turn both switches off, quit her, then move `Claude Pet.app` and that folder to the Trash.

## Requirements

- Windows 10 or 11, or a Mac with Apple silicon. The Mac download needs macOS 11 or later and has been tested on macOS 15 and 26. On an Intel Mac you can run her from source (not tested).
- Claude Code, for the status link. The "new session", "New chat" and "Open Claude" buttons need the Claude desktop app.
- To run from source: Python 3 and Pillow (tested with Python 3.13 and Pillow 13). The downloads already include them. On a Mac, use the Python from [python.org](https://www.python.org/downloads/macos/), which comes with Tk.

## Run from source

On Windows, open PowerShell in the repository folder.

1. Install the dependency:

   ```powershell
   py -m pip install -r requirements.txt
   ```

2. Run:

   ```powershell
   pyw desktop_pet.py
   ```

   `pyw` runs it without a console window; if you don't have `pyw`, `pythonw desktop_pet.py` works too. She stands on the taskbar, and wherever you drag her, she'll be there next time. To quit, right-click her and choose Quit.

On a Mac, open Terminal in the repository folder instead:

```bash
python3 -m pip install -r requirements.txt
```

```bash
nohup python3 desktop_pet.py >/dev/null 2>&1 &
```

`nohup` keeps her running after you close Terminal.

The right-click switches work the same way as in the download. When she runs from source, her settings are kept in the repository folder.

## Connect to Claude Code

The link works through Claude Code hooks. When Claude starts working, finishes using a tool, sends a notification, finishes, or hits an error, a hook runs the pet's hook program: `claude_pet_hook.exe` in the Windows download, `Claude Pet.app/Contents/MacOS/claude_pet_hook` in the Mac download, or `hooks/claude_pet_status.py` from source. It writes the status and task progress to `~/.claude/pet_status.json` and `~/.claude/pet_tasks.json`, and the pet reads those two files.

The **Connect to Claude Code** switch in the right-click menu adds these hooks to `%USERPROFILE%\.claude\settings.json` (`~/.claude/settings.json` on a Mac) for you. Everything else in the file stays as it is, and the previous version is saved next to it as `settings.json.claude-pet.bak`. Turning the switch off removes only the pet's hooks. If you move the pet's folder (or the app), turn the switch on again. Either way, start a new Claude Code session for the change to take effect. On a Mac, if the app is still running from your Downloads folder, she asks you to move it into Applications first, because macOS runs downloaded apps from a temporary location until you move them.

To set up the hooks by hand instead (when running from source on Windows; on a Mac, use the switch):

1. Copy the hook script into Claude's config folder:

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude\hooks" | Out-Null; Copy-Item hooks\claude_pet_status.py "$HOME\.claude\hooks\"
   ```

2. Find out where `py.exe` is:

   ```powershell
   (Get-Command py).Source
   ```

3. Open `%USERPROFILE%\.claude\settings.json` (create it if it doesn't exist), merge in the `hooks` section of [`hooks/settings.example.json`](hooks/settings.example.json), then fix the paths:
   - Replace every `YOU` with your Windows user name.
   - If the `py.exe` from step 2 isn't in `C:\Users\<your user name>\AppData\Local\Programs\Python\Launcher\`, change each `command` to that path. If you don't have `py`, the `python.exe` from `(Get-Command python).Source` works too.

   Backslashes in JSON have to be doubled (`\\`). If your `settings.json` already has a `hooks` section, add these events to it instead of overwriting what's there.

4. Start a new Claude Code session and the hooks take effect.

What each hook event means for her:

| Hook event | Argument passed to the script | What she does |
| --- | --- | --- |
| `UserPromptSubmit`, `PostToolUse` | `running` | Works along with Claude |
| `Notification` | `notify` | Nudges you when Claude needs your approval; stands quietly when it's your turn to reply |
| `Stop` | `done` | Hops: the work is done |
| `StopFailure` | `failed` | Looks upset: something went wrong |
| `SessionEnd` | `idle` | Goes back to normal: the session is over |

## Start with Windows / Open at Login

Turn on **Start with Windows** in the right-click menu. It adds her to your Windows account's startup list, so she shows up under Startup apps in Task Manager. Turning it off takes her off the list, along with any `Claude Pet` shortcut you put in your Startup folder yourself.

On a Mac the switch is called **Open at Login**. It adds `~/Library/LaunchAgents/io.github.al111vin.claudepet.plist`, so she opens when you log in (macOS may show a notification that a background item was added). Turning it off removes the file.

## Usage estimate

The pet can't see your real plan usage. It reads your local Claude Code transcripts (`~/.claude/projects`), weights each request's tokens by cost, and works out the size of your limits from real readings you give it.

- Without readings, the panel only shows how many tokens you've used today.
- To see the percentage left, copy [`usage_calibration.example.json`](usage_calibration.example.json) to `usage_calibration.json` in her settings folder (`%APPDATA%\Claude Pet` for the Windows download, `~/Library/Application Support/Claude Pet` for the Mac download, the repository folder when running from source). Then replace the samples with your own readings from the [usage page on claude.ai](https://claude.ai/settings/usage): `percent` is the percentage used, `resets_at` is when the limit resets, and `measured_at` is when you checked. Plain local times are fine, such as `2026-11-29T15:10:00`.
- The more readings in the same limit window, and the further apart they are, the better the estimate. Readings older than 7 days are dropped automatically.
- If you run from source and use the Claude desktop app, you can also open a Code session in the repository folder and say "calibrate the pet's usage". Claude will record the readings for you, following the steps in `CLAUDE.md`.
- The weighting was fitted to the author's own readings and may be off for other plans, so treat it as a rough guide.

## Changing the character

`pet/atlas.png` is a sprite sheet of 8 columns × 11 rows, with 384 × 512 px cells. `CODEX_ROWS` in `desktop_pet.py` lists which animation each row holds. Replace it with an image in the same format to change the character. Without `pet/atlas.png`, the pet falls back to the character drawn in code in `claude_art.py`.

## Building the downloads

Both downloads are built with PyInstaller from `ClaudePet.spec`. On Windows:

```powershell
py -m pip install pyinstaller
```

```powershell
py -m PyInstaller ClaudePet.spec --noconfirm
```

This makes `dist\ClaudePet\` with `ClaudePet.exe`, `claude_pet_hook.exe` and an `_internal` folder holding Python, Tk, Pillow and the sprite sheet. Zip the whole `ClaudePet` folder for a release.

The Mac app is built by GitHub Actions ([`.github/workflows/macos.yml`](.github/workflows/macos.yml)) on every push, on macOS 15 and 26. The same run checks it with [`.github/scripts/macos_check.py`](.github/scripts/macos_check.py), which opens real copies of the pet and tests drawing, the menus, the menu bar icon, the switches and the built app. When a release is published, the macOS 15 build is attached to it as `ClaudePet-<version>-macos.zip`. To build it on your own Mac, run `python3 -m pip install pyinstaller`, then `python3 -m PyInstaller ClaudePet.spec --noconfirm`; this makes `dist/Claude Pet.app`.

## Files

| File | Purpose |
| --- | --- |
| `desktop_pet.py` | The pet itself (Windows and macOS) |
| `pet_macos.py` | The Mac-only parts: the Core Animation layer she's drawn on, the menu bar icon and the screen size, called through `ctypes` |
| `claude_art.py` | Fallback character drawn in code |
| `pet/atlas.png`, `pet/atlas.json` | Claude's sprite sheet and its layout |
| `hooks/claude_pet_status.py` | Claude Code hook script (`claude_pet_hook.exe` in the download) |
| `hooks/settings.example.json` | Example hook settings |
| `usage_calibration.example.json` | Example usage readings |
| `ClaudePet.spec` | PyInstaller build for both downloads |
| `.github/workflows/macos.yml`, `.github/scripts/macos_check.py` | Builds and checks the Mac app on GitHub Actions |
| `third_party/tk-license.terms` | The Tcl/Tk license, bundled into the Mac app (the Mac Python doesn't include it) |
| `docs/preview.png`, `docs/preview.zh-CN.png`, `docs/make_preview.py` | Preview images for the READMEs (English and Chinese UI) and the script that makes them, using fake data |
| `CLAUDE.md` | Development notes for Claude Code (in Chinese) |

When she runs, she creates `pet_settings.json` (your settings and her position) in her settings folder, and `pet_error.log` if something goes wrong. Both, along with `usage_calibration.json`, are listed in `.gitignore` and won't be committed.

## License

- Code: [MIT](LICENSE).
- Claude's character artwork (`pet/atlas.png`, the preview images in `docs/`, and the app icon made from it): [CC BY-NC 4.0](pet/LICENSE.md). You may share and adapt it with credit, but not for commercial use.
