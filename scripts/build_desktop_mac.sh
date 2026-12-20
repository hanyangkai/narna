#!/usr/bin/env bash
# Build portable NARNA-Desktop macOS folder (PyInstaller)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PY="${NARNA_BUILD_PYTHON:-}"
if [[ -z "$PY" ]]; then
  for c in python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      PY="$c"
      break
    fi
  done
fi
if [[ -z "$PY" ]]; then
  echo "Need Python 3.11+. Set NARNA_BUILD_PYTHON or install python3.11." >&2
  exit 1
fi
echo "==> using $PY ($($PY -V))"

echo "==> install build deps"
"$PY" -m pip install -q -e ".[desktop,app]" pyinstaller pillow

echo "==> pyinstaller"
cd desktop
"$PY" -m PyInstaller --noconfirm --clean narna-desktop.spec
cd "$ROOT"

APP="$ROOT/desktop/dist/NARNA.app"
if [[ ! -x "$APP/Contents/MacOS/NARNA" ]]; then
  echo "Build failed — app bundle missing at $APP" >&2
  exit 1
fi

if [[ -n "${NARNA_MACOS_SIGN_IDENTITY:-}" ]]; then
  echo "==> sign with NARNA_MACOS_SIGN_IDENTITY"
  codesign --force --deep --options runtime --sign "$NARNA_MACOS_SIGN_IDENTITY" "$APP"
  if [[ -n "${NARNA_MACOS_NOTARY_PROFILE:-}" ]]; then
    echo "==> notarize"
    ditto -c -k --keepParent "$APP" "$ROOT/desktop/dist/NARNA-notarize.zip"
    xcrun notarytool submit "$ROOT/desktop/dist/NARNA-notarize.zip" --keychain-profile "$NARNA_MACOS_NOTARY_PROFILE" --wait
    xcrun stapler staple "$APP"
  else
    echo "Signed, but notarization skipped because NARNA_MACOS_NOTARY_PROFILE is unset."
  fi
else
  echo "==> ad-hoc sign (needed to launch on Apple Silicon; not notarized)"
  codesign --force --deep --sign - "$APP"
fi

STAGE="$ROOT/desktop/dist/zip-stage"
rm -rf "$STAGE" && mkdir -p "$STAGE"
ditto "$APP" "$STAGE/NARNA.app"
cat > "$STAGE/HUONG-DAN.txt" <<'TXT'
NARNA cho macOS

1. Kéo NARNA.app vào thư mục Applications.
2. Mở NARNA.app. Lần đầu macOS có thể chặn vì app chưa được Apple notarize:
   System Settings → Privacy & Security → kéo xuống → "Open Anyway" → mở lại.
   (Hoặc chuột phải NARNA.app → Open → Open.)
3. NARNA mở trong cửa sổ riêng. Đóng cửa sổ là thoát app.

Dữ liệu và key nằm trong ~/.narna. Log: ~/.narna/desktop.log

---
NARNA for macOS: drag NARNA.app to Applications and open it. If macOS blocks it
the first time, go to System Settings → Privacy & Security → "Open Anyway".
TXT

mkdir -p dist
ZIP="dist/NARNA-Desktop-macos.zip"
rm -f "$ZIP"
# ditto keeps the bundle's symlinks and exec bits; plain zip -r can break the .app
(cd "$STAGE" && ditto -c -k --sequesterRsrc . "$ROOT/$ZIP")
rm -rf "$STAGE"
echo "OK: $ZIP"
echo "Run: open $APP"
