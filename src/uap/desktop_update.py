"""Desktop app updates from the same zips served at narna.org/dl/.

The packaged app checks ``https://narna.org/dl/latest.json`` (published with the
website download files). GitHub Releases is only a fallback when that feed is
missing. Clicking Update downloads the platform zip, stages it, then replaces
the installed app after NARNA quits.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_FEED_URL = "https://narna.org/dl/latest.json"
DEFAULT_DOWNLOAD_BASE = "https://narna.org/dl"
ALLOWED_HOSTS = {
    "narna.org",
    "www.narna.org",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


def _parse_version(tag: str) -> tuple[int, ...]:
    s = (tag or "").strip().lstrip("vV")
    parts = re.findall(r"\d+", s)
    return tuple(int(p) for p in parts[:4]) if parts else (0,)


def current_version() -> str:
    try:
        from narna import __version__ as current

        return str(current)
    except Exception:
        return "0.0.0"


def feed_url() -> str:
    return (os.environ.get("NARNA_UPDATE_FEED") or DEFAULT_FEED_URL).strip()


def download_base() -> str:
    return (os.environ.get("NARNA_DOWNLOAD_BASE") or DEFAULT_DOWNLOAD_BASE).rstrip("/")


def platform_key() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _host_allowed(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in ALLOWED_HOSTS:
        return True
    return host.endswith(".githubusercontent.com")


def _http_json(url: str, *, timeout: float = 12) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "narna-desktop-update",
        },
        method="GET",
    )
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if token and "github.com" in url:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("update feed is not an object")
    return data


def _platform_urls(version: str) -> dict[str, str]:
    base = download_base()
    return {
        "windows": f"{base}/NARNA-Desktop-windows.zip",
        "macos": f"{base}/NARNA-Desktop-macos.zip",
        "page": "https://narna.org/download",
        "version": version,
    }


def _from_feed(data: dict[str, Any]) -> dict[str, Any] | None:
    version = str(data.get("version") or data.get("latest") or "").strip().lstrip("vV")
    if not version:
        return None
    urls = _platform_urls(version)
    windows = str(data.get("windows") or urls["windows"])
    macos = str(data.get("macos") or urls["macos"])
    sha = data.get("sha256") if isinstance(data.get("sha256"), dict) else {}
    return {
        "source": "narna.org",
        "latest": version,
        "tag": f"v{version}",
        "windows": windows,
        "macos": macos,
        "sha256": {
            "windows": str(sha.get("windows") or ""),
            "macos": str(sha.get("macos") or ""),
        },
        "url": str(data.get("page") or urls["page"]),
        "publishedAt": data.get("publishedAt") or data.get("published_at"),
    }


def _from_github(data: dict[str, Any], repo: str) -> dict[str, Any]:
    tag = str(data.get("tag_name") or "").strip()
    version = tag.lstrip("vV")
    urls = _platform_urls(version)
    assets = []
    for asset in data.get("assets") or []:
        if isinstance(asset, dict):
            assets.append(
                {
                    "name": asset.get("name"),
                    "url": asset.get("browser_download_url"),
                    "size": asset.get("size"),
                }
            )
    return {
        "source": "github",
        "latest": version,
        "tag": tag,
        "windows": urls["windows"],
        "macos": urls["macos"],
        "sha256": {"windows": "", "macos": ""},
        "url": str(data.get("html_url") or f"https://github.com/{repo}/releases/latest"),
        "assets": assets,
        "publishedAt": data.get("published_at"),
    }


def check_update(
    *,
    current: str | None = None,
    repo: str = "hanyangkai/narna",
) -> dict[str, Any]:
    """Compare the installed version to the published desktop download."""
    current = current if current is not None else current_version()
    info: dict[str, Any] | None = None
    errors: list[str] = []

    try:
        feed = _http_json(feed_url())
        info = _from_feed(feed)
        if info is None:
            errors.append("narna.org feed missing version")
    except Exception as exc:  # noqa: BLE001 — fall back to GitHub
        errors.append(f"feed: {exc}"[:200])

    if info is None:
        url = f"https://api.github.com/repos/{repo}/releases/latest"
        try:
            info = _from_github(_http_json(url), repo)
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "current": current,
                "error": f"GitHub HTTP {exc.code}",
                "errors": errors,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "current": current,
                "error": str(exc)[:200],
                "errors": errors,
            }

    latest = str(info.get("latest") or "")
    newer = _parse_version(latest) > _parse_version(str(current))
    plat = platform_key()
    download = str(info.get(plat) or info.get("url") or "")
    return {
        "ok": True,
        "current": current,
        "latest": latest,
        "tag": info.get("tag") or f"v{latest}",
        "updateAvailable": newer,
        "url": info.get("url"),
        "downloadUrl": download,
        "windows": info.get("windows"),
        "macos": info.get("macos"),
        "sha256": (info.get("sha256") or {}).get(plat) or "",
        "assets": info.get("assets") or [],
        "publishedAt": info.get("publishedAt"),
        "source": info.get("source"),
        "platform": plat,
        "canInstall": bool(getattr(sys, "frozen", False) and plat in {"windows", "macos"}),
    }


def updates_dir(workspace: Path | None = None) -> Path:
    root = workspace or Path(os.environ.get("NARNA_HOME") or Path.home() / ".narna")
    path = Path(root) / "updates"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_target() -> dict[str, Any] | None:
    """Return the on-disk app the updater should replace, or None if not frozen."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        # .../NARNA.app/Contents/MacOS/NARNA
        if exe.parent.name == "MacOS" and exe.parents[2].suffix == ".app":
            app = exe.parents[2]
            return {"kind": "macos", "app": str(app), "parent": str(app.parent), "exe": str(exe)}
        return None
    return {"kind": "windows" if sys.platform.startswith("win") else "linux", "dir": str(exe.parent), "exe": str(exe)}


def _download(url: str, dest: Path, *, timeout: float = 120) -> None:
    if not _host_allowed(url):
        raise RuntimeError(f"refusing download from {urlparse(url).hostname}")
    req = urllib.request.Request(url, headers={"User-Agent": "narna-desktop-update"}, method="GET")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out)
    tmp.replace(dest)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _find_payload(extract_dir: Path, kind: str) -> Path:
    if kind == "macos":
        direct = extract_dir / "NARNA.app"
        if direct.is_dir():
            return direct
        matches = list(extract_dir.rglob("NARNA.app"))
        if matches:
            return matches[0]
        raise RuntimeError("update zip does not contain NARNA.app")
    direct = extract_dir / "NARNA.exe"
    if direct.is_file():
        return extract_dir
    matches = list(extract_dir.rglob("NARNA.exe"))
    if matches:
        return matches[0].parent
    raise RuntimeError("update zip does not contain NARNA.exe")


def _write_windows_helper(helper: Path, *, pid: int, src: Path, dest: Path, exe: Path) -> None:
    helper.write_text(
        "\r\n".join(
            [
                "$ErrorActionPreference = 'Stop'",
                f"$pidToWait = {int(pid)}",
                f"$src = '{src}'",
                f"$dest = '{dest}'",
                f"$exe = '{exe}'",
                "try { Wait-Process -Id $pidToWait -Timeout 90 } catch {}",
                "Start-Sleep -Seconds 1",
                "Copy-Item -Path (Join-Path $src '*') -Destination $dest -Recurse -Force",
                "Get-ChildItem -Path $dest -Recurse -Include *.dll,*.exe,*.pyd | Unblock-File -ErrorAction SilentlyContinue",
                "Start-Process -FilePath $exe",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _write_macos_helper(helper: Path, *, pid: int, src: Path, app: Path) -> None:
    helper.write_text(
        "\n".join(
            [
                "#!/bin/bash",
                "set -euo pipefail",
                f"PID={int(pid)}",
                f"SRC={json.dumps(str(src))}",
                f"APP={json.dumps(str(app))}",
                'while kill -0 "$PID" 2>/dev/null; do sleep 0.3; done',
                "sleep 1",
                'rm -rf "$APP"',
                'ditto "$SRC" "$APP"',
                'xattr -dr com.apple.quarantine "$APP" >/dev/null 2>&1 || true',
                'open "$APP"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    helper.chmod(0o755)


def _spawn_helper(helper: Path) -> None:
    if sys.platform.startswith("win"):
        subprocess.Popen(  # noqa: S603
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(helper),
            ],
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0),
        )
        return
    subprocess.Popen(["/bin/bash", str(helper)], close_fds=True, start_new_session=True)  # noqa: S603


def _quit_soon(delay: float = 1.2) -> None:
    def _quit() -> None:
        time.sleep(delay)
        os._exit(0)

    threading.Thread(target=_quit, daemon=True).start()


def apply_update(
    *,
    workspace: Path | None = None,
    quit_after: bool | None = None,
    check: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Download the published desktop zip and stage an in-place replace."""
    info = check if check is not None else check_update()
    if not info.get("ok"):
        return {"ok": False, "error": info.get("error") or "update check failed", "check": info}
    if not info.get("updateAvailable"):
        return {"ok": True, "updated": False, "message": "Already on the latest version", "check": info}

    target = install_target()
    if target is None:
        return {
            "ok": True,
            "updated": False,
            "canInstall": False,
            "message": "This copy is not the packaged app. Download the new zip from narna.org/download.",
            "downloadUrl": info.get("downloadUrl"),
            "check": info,
        }

    url = str(info.get("downloadUrl") or "")
    if not url:
        return {"ok": False, "error": "no download URL for this platform", "check": info}

    latest = str(info.get("latest") or "update")
    stage_root = updates_dir(workspace) / latest
    if stage_root.exists():
        shutil.rmtree(stage_root)
    stage_root.mkdir(parents=True, exist_ok=True)
    zip_path = stage_root / "app.zip"
    _download(url, zip_path)
    expected = str(info.get("sha256") or "").strip().lower()
    if expected:
        actual = _sha256(zip_path)
        if actual != expected:
            return {"ok": False, "error": "downloaded zip failed checksum", "check": info}

    extract_dir = stage_root / "extract"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)

    kind = str(target["kind"])
    payload = _find_payload(extract_dir, "macos" if kind == "macos" else "windows")
    helper = stage_root / ("apply-update.ps1" if kind == "windows" else "apply-update.sh")
    pid = os.getpid()
    if kind == "macos":
        app = Path(str(target["app"]))
        if app.name != "NARNA.app":
            return {"ok": False, "error": "refusing to replace a non-NARNA app bundle"}
        _write_macos_helper(helper, pid=pid, src=payload, app=app)
    else:
        dest = Path(str(target["dir"]))
        exe = Path(str(target["exe"]))
        _write_windows_helper(helper, pid=pid, src=payload, dest=dest, exe=exe)

    _spawn_helper(helper)
    should_quit = bool(getattr(sys, "frozen", False)) if quit_after is None else quit_after
    if should_quit and os.environ.get("NARNA_UPDATE_NO_QUIT") != "1":
        _quit_soon()
    return {
        "ok": True,
        "updated": True,
        "restarting": should_quit,
        "latest": latest,
        "message": "Update downloaded. NARNA will restart to finish installing.",
        "check": info,
    }
