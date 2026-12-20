# NARNA Desktop — run on your PC

Decision-quality AI agent on Windows / macOS / Linux. **BYOK** — keys stay in `~/.narna`.

## Windows portable (no Python)

1. Download `NARNA-Desktop-windows.zip` from [Releases](https://github.com/hanyangkai/narna/releases)
2. Unzip → double-click `NARNA.exe`
3. NARNA opens in its own window — paste your LLM key

Build locally: `.\scripts\build_desktop_exe.ps1`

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
