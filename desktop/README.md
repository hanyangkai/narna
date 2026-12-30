# NARNA Desktop — run on your PC

Decision-quality AI agent on Windows / macOS / Linux. **BYOK** — keys stay in `~/.narna`.

## Windows (no Python)

**Recommended:** download `NARNA-Desktop-Setup.exe` from [Releases](https://github.com/hanyangkai/narna/releases), run the installer, open NARNA from the Start menu.

**Portable zip:** download `NARNA-Desktop-windows.zip` → unzip → double-click `NARNA.exe`. NARNA clears Windows Mark of the Web automatically so a browser download works without `Unblock-File`.

Build locally: `.\scripts\build_desktop_exe.ps1` (also builds `NARNA-Desktop-Setup.exe` when Inno Setup is installed)

## macOS app (no Python)

1. Download `NARNA-Desktop-macos.zip` from [Releases](https://github.com/hanyangkai/narna/releases)
2. Unzip → drag `NARNA.app` to Applications → open it
3. First launch blocked? System Settings → Privacy & Security → **Open Anyway**
   (the build is ad-hoc signed, not Apple-notarized yet)

Build locally: `bash scripts/build_desktop_mac.sh`

## Quick install (needs Python 3.11+)

### Windows (PowerShell)

```powershell
irm https://raw.githubusercontent.com/hanyangkai/narna/main/desktop/install.ps1 | iex
narna desktop
```

### macOS / Linux

```bash
curl -fsSL https://raw.githubusercontent.com/hanyangkai/narna/main/desktop/install.sh | bash
narna desktop
```

### pip

```bash
pip install "narna[desktop]"
narna desktop
```

## Modes

| Command | What |
|---------|------|
| `narna desktop` | Local Ask UI in browser |
| `narna desktop --tui` | Fullscreen TUI |
| `narna desktop --window` | Same UI in its own window |
| `narna desktop --business --window` | Shared business workspace in the app window |
| `NARNA.exe` / `NARNA.app` | Same UI in its own window, no Python |

When the tray backend is installed, closing the window hides NARNA and leaves the local server running. Quit from the tray stops it. `narna update download` saves a release package. `narna update install` replaces a packaged install. A source checkout keeps the package. Neither command claims the package was signed. The macOS build is still ad-hoc signed until notarization credentials exist.

## Data

Config + memory: `~/.narna` (override `NARNA_HOME` / `--workspace`).

## Folders on this computer

The agent sees only the folders chosen under **Quyền trên máy**. Each one is read only until the person switches it to
"Xem và sửa", and every change waits for approval unless they turn that off. Hidden files, key files, app data, and links
that lead out of a folder stay out of reach. Nothing is deleted, and the last 50 changes can be undone from the same page.

- Rules and tools: `src/uap/computer_access.py`. Choices: `~/.narna/computer-access.json`.
- Only `desktop_server.create_app` turns the tools on. The hosted service, chat bots, delegated agents, scheduled jobs,
  and other machines on the network never get them.
- Permissions change only through `DesktopBridge`, from the app's own page. There is no HTTP route for it.
- The local API refuses calls from other web pages (Origin and Host checks).

## Other apps on this computer

The agent works only in apps the person added under **Quyền trên máy**. It reads a window as text and presses items through
the accessibility service, so it never clicks a point on the screen and takes no screenshots. Each app is "Chỉ xem",
"Hỏi từng bước" (the default), or "Chỉ hỏi bước quan trọng".

- Rules and tools: `src/uap/computer_apps.py`. Windows and macOS code: `src/uap/app_control.py`.
- In every mode, a step that could send, save, delete or pay waits for approval, and so does any button NARNA does not know.
- An approval covers those exact items. If the window changed since then, nothing runs.
- Password managers, terminals, file managers, system settings and remote control apps can never be added.
- macOS needs the Accessibility permission for NARNA. An update of an app that is not notarized may ask again.
- `python desktop/check_app_control.py` works in Notepad or TextEdit once. CI runs it on both systems.

## Tools that run on this computer

MCP servers started as a local program (stdio), from a short catalog with exact versions or from a pasted `mcpServers` block.

- Rules: `src/uap/local_tools.py`. Choices: `~/.narna/local-tools.json`. Keys: `~/.narna/secrets/`.
- A program runs with the person's own rights, outside the folder limits. The dialog says so and shows the command.
- Every operation starts at "Hỏi từng lần". What a tool says about itself is not believed. A changed operation is off until
  the person looks at it.
- The catalog needs Node.js (`npx`) or uv (`uvx`) on the computer.

## Shared apps in their own window

**App đã cài** takes a link like `https://narna.org/a/<id>`. The app then opens in a window of its own and gets an icon: Start menu
and desktop on Windows, `~/Applications` on macOS, the application menu on Linux.

- Code: `src/uap/desktop_apps.py`. The list and what each app saved: `~/.narna/shared-apps/`.
- The app is a stranger's code. Its window is a separate process (`NARNA --app=<id>`) without a local server and without a bridge to
  Python. The local API refuses it like any other web page.
- Only links of narna.org are accepted. A link out of the app opens in the normal browser.
- Apps are added and removed only through `DesktopBridge`, from the app's own page. There is no HTTP route for it.
- Shortcuts end in "(NARNA)" and never replace a file that is already there.
- `python desktop/check_app_window.py <program>` starts a test app through its shortcut and lets it try to get out. CI runs it on both systems.

**Dừng ngay** in the chat, or "Dừng điều khiển máy" in the tray, ends all steps and local programs at once.
