# NARNA Desktop

Run the **local AI agent** on your PC — Hermes-like chat + tools + ADQA, no cloud account required.

## Quick start

| Platform | Download | Run |
|----------|----------|-----|
| **Windows** | [NARNA-Desktop-Setup.exe](https://github.com/hanyangkai/narna/releases/latest) (recommended) or [portable zip](https://narna.org/dl/NARNA-Desktop-windows.zip) | Installer → Start menu, or unzip → `NARNA.exe` |
| **macOS** | [NARNA-Desktop-macos.zip](https://narna.org/dl/NARNA-Desktop-macos.zip) | Unzip → drag `NARNA.app` to Applications → open |
| **Any OS** | `pip install "narna[desktop]"` | `narna desktop` (opens in browser) |

The packaged app opens NARNA in **its own window** (no terminal, no browser tab).
Closing the window hides to the **system tray** (Open / Quit from the tray icon);
Quit from the tray fully exits. Requires `pystray` + `Pillow` (included in the
`app` extra and PyInstaller builds). Logs go to `~/.narna/desktop.log`.

`narna desktop --business --window` opens the saved business workspace. If no URL is saved yet, the launcher asks for it, for example `https://narna.org/shop`. The desktop window then uses the same login, shops, and server jobs as the browser. The local agent remains at `/` for offline Ask. Closing the desktop window does not cancel a job already queued on the server. An available update can be downloaded to `~/.narna/updates`. The running app is not replaced by that download.

Windows signing runs only when `NARNA_WINDOWS_CERT` is set. macOS signing and notarization run only when `NARNA_MACOS_SIGN_IDENTITY` and `NARNA_MACOS_NOTARY_PROFILE` are set. Without those credentials the build stays unsigned or ad-hoc signed.

The desktop window has an **Update** button. It reads the published build from
[`https://narna.org/dl/latest.json`](https://narna.org/dl/latest.json), the same
zips as the download page. When a newer version is on narna.org, Update downloads
that zip and restarts NARNA with the new build.

### macOS — first launch

The app is ad-hoc signed but not Apple-notarized yet, so macOS may block the
first launch. Open **System Settings → Privacy & Security**, scroll down and
click **Open Anyway**, then open NARNA again. (On older macOS: right-click
`NARNA.app` → **Open** → **Open**.) After that it opens normally.

### Windows — SmartScreen

The exe is not code-signed yet. If you see *“Windows protected your PC”*,
click **More info → Run anyway**. The window uses Microsoft Edge WebView2,
which ships with Windows 10/11. Prefer the Setup installer when available;
the portable zip also auto-clears Mark of the Web so pythonnet can load after
a browser download.

## How it works (Hermes-style)

1. **Download** portable app or install via pip
2. **Launch** — local FastAPI agent server starts on `127.0.0.1`
3. **Setup wizard** — paste OpenRouter / OpenAI / Ollama key (BYOK)
4. **Chat** — agent runs tools on your PC (shell, browser, memory, skills)
5. **ADQA** — every reply scored with Decision Quality (DQS)

All data stays in `~/.narna/` (config, sessions, decision memory, traces).

## CLI equivalents

```bash
narna desktop          # browser UI (default)
narna desktop --tui    # fullscreen terminal UI
narna chat             # REPL with slash commands
narna config set apiKey sk-...
narna config show
```

## Optional: social channels

Desktop agent works **without** Telegram/WhatsApp tokens. To connect social channels later:

```bash
narna gateway channels   # list channels
narna gateway run        # poll Telegram etc. (needs bot tokens)
```

## Options

| Path | Needs Python? | Command |
|------|---------------|---------|
| **Windows Setup / portable zip** | No | Setup.exe, or unzip → `NARNA.exe` |
| **Portable macOS zip** | No | Unzip → `NARNA.app` |
| **pip** | Yes 3.11+ | `pip install "narna[desktop]" && narna desktop` |
| **install.ps1 / install.sh** | Yes | See [`desktop/README.md`](../desktop/README.md) |

Build portable binaries (maintainers):

```powershell
.\scripts\build_desktop_exe.ps1   # Windows
bash scripts/build_desktop_mac.sh # macOS
```

Also: `narna desktop --tui` · `narna desktop --daemon --gateway` · https://narna.org/download

Install like Hermes:
```bash
curl -fsSL https://raw.githubusercontent.com/hanyangkai/narna/main/scripts/install.sh | bash
narna desktop
narna browser setup    # optional computer-use
narna daemon install   # optional always-on (macOS/Linux)
```
