"""Check GitHub Releases, download an update package, and install it after the app exits."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _parse_version(tag: str) -> tuple[int, ...]:
    s = (tag or "").strip().lstrip("vV")
    parts = re.findall(r"\d+", s)
    return tuple(int(p) for p in parts[:4]) if parts else (0,)


def check_update(
    *,
    current: str | None = None,
    repo: str = "hanyangkai/narna",
) -> dict[str, Any]:
    """Compare installed version to latest GitHub release tag."""
    if current is None:
        try:
            from narna import __version__ as current
        except Exception:
            current = "0.0.0"
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "narna-agent-update-check",
        },
        method="GET",
    )
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {
            "ok": False,
            "current": current,
            "error": f"GitHub HTTP {e.code}",
        }
    except Exception as e:
        return {"ok": False, "current": current, "error": str(e)[:200]}

    tag = str(data.get("tag_name") or "").strip()
    html = str(data.get("html_url") or f"https://github.com/{repo}/releases/latest")
    assets = [
        {
            "name": a.get("name"),
            "url": a.get("browser_download_url"),
            "size": a.get("size"),
        }
        for a in (data.get("assets") or [])
        if isinstance(a, dict)
    ]
    newer = _parse_version(tag) > _parse_version(str(current))
    return {
        "ok": True,
        "current": current,
        "latest": tag.lstrip("v"),
        "tag": tag,
        "updateAvailable": newer,
        "url": html,
        "assets": assets,
        "publishedAt": data.get("published_at"),
    }


def _asset_for_platform(assets: list[dict[str, Any]], platform: str) -> dict[str, Any] | None:
    names = []
    if platform.startswith("win"):
        names = ("windows", "win", ".exe")
    elif platform == "darwin":
        names = ("macos", "darwin", "mac")
    else:
        names = ("linux",)
    for asset in assets:
        label = str(asset.get("name") or "").lower()
        if any(token in label for token in names) and asset.get("url"):
            return asset
    return None


def download_update(
    dest_dir: str,
    *,
    current: str | None = None,
    repo: str = "hanyangkai/narna",
    platform: str | None = None,
) -> dict[str, Any]:
    """Download the platform package into dest_dir. Does not install or restart."""
    import sys
    from pathlib import Path

    info = check_update(current=current, repo=repo)
    if not info.get("ok"):
        return info
    if not info.get("updateAvailable"):
        info["downloaded"] = False
        info["installed"] = False
        return info
    asset = _asset_for_platform(list(info.get("assets") or []), platform or sys.platform)
    if asset is None:
        return {
            "ok": False,
            "current": info.get("current"),
            "latest": info.get("latest"),
            "error": "no package for this platform",
            "downloaded": False,
            "installed": False,
            "url": info.get("url"),
        }
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    name = Path(str(asset.get("name") or "narna-update.bin")).name
    target = folder / name
    req = urllib.request.Request(
        str(asset["url"]),
        headers={"User-Agent": "narna-agent-update-download"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            target.write_bytes(resp.read())
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200], "downloaded": False, "installed": False}
    out = {
        "ok": True,
        "current": info.get("current"),
        "latest": info.get("latest"),
        "downloaded": True,
        "installed": False,
        "path": str(target),
        "asset": name,
        "staged": True,
        "note": "The package is saved locally. Call install to replace the app after it exits.",
    }
    _write_pending(folder, out)
    return out


def _pending_path(dest_dir: str | Path) -> Path:
    from pathlib import Path

    return Path(dest_dir) / "pending-update.json"


def _write_pending(folder: Path, payload: dict[str, Any]) -> None:
    _pending_path(folder).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _safe_extract(archive: Path, dest: Path) -> None:
    import zipfile

    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            target = (dest / name).resolve()
            if name.startswith("/") or ".." in Path(name).parts or not str(target).startswith(str(root)):
                raise ValueError("unsafe path in update package")
            if name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                out.write(src.read())


def _payload_root(extracted: Path) -> Path:
    children = [p for p in extracted.iterdir() if p.name != "__MACOSX"]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return extracted


def install_root() -> Path | None:
    """Directory that holds the packaged app. Source checkouts return None."""
    import sys
    from pathlib import Path

    override = (os.environ.get("NARNA_INSTALL_ROOT") or "").strip()
    if override:
        return Path(override)
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin" and ".app/" in str(exe):
        for parent in exe.parents:
            if parent.suffix == ".app":
                return parent
    return exe.parent


def install_update(
    dest_dir: str,
    *,
    install_to: str | Path | None = None,
    relaunch: bool = False,
) -> dict[str, Any]:
    """Replace the installed app from a downloaded package.

    A source checkout does not overwrite the Python environment. A packaged app
    stages the replacement and, when relaunch is requested, applies it after this
    process exits. The result never claims the package was signed.
    """
    import shutil
    import sys
    from pathlib import Path

    folder = Path(dest_dir)
    pending_file = _pending_path(folder)
    if not pending_file.is_file():
        return {"ok": False, "installed": False, "error": "no downloaded update"}
    pending = json.loads(pending_file.read_text(encoding="utf-8"))
    package = Path(str(pending.get("path") or ""))
    if not package.is_file():
        return {"ok": False, "installed": False, "error": "update package missing"}
    root = Path(install_to) if install_to else install_root()
    if root is None:
        return {
            "ok": True,
            "installed": False,
            "staged": True,
            "signed": False,
            "reason": "source_checkout",
            "path": str(package),
            "note": "A source checkout keeps the downloaded package. Install a packaged build to replace the app.",
        }
    if package.suffix.lower() != ".zip":
        return {"ok": False, "installed": False, "signed": False, "error": "update package must be a zip"}
    staged = folder / "staged"
    if staged.exists():
        shutil.rmtree(staged)
    try:
        _safe_extract(package, staged)
    except Exception as exc:
        return {"ok": False, "installed": False, "signed": False, "error": str(exc)[:200]}
    payload = _payload_root(staged)
    root.mkdir(parents=True, exist_ok=True)
    running_here = getattr(sys, "frozen", False) and install_root() == root.resolve()
    if running_here and relaunch:
        helper = _write_helper(folder, payload, root)
        _spawn_helper(helper)
        return {
            "ok": True,
            "installed": False,
            "staged": True,
            "restart_required": True,
            "signed": False,
            "path": str(package),
            "note": "The update is staged. NARNA will replace the app after this process exits, then start again.",
        }
    try:
        _copy_tree(payload, root)
    except OSError as exc:
        return {
            "ok": False,
            "installed": False,
            "staged": True,
            "signed": False,
            "error": str(exc)[:200],
            "note": "The package stayed staged. Close NARNA and start it again to finish the install.",
        }
    pending_file.unlink(missing_ok=True)
    return {
        "ok": True,
        "installed": True,
        "staged": False,
        "restart_required": False,
        "signed": False,
        "install_root": str(root),
        "note": "The packaged files were replaced. This install does not claim the package was signed.",
    }


def _copy_tree(src: Path, dest: Path) -> None:
    import shutil

    for item in src.iterdir():
        target = dest / item.name
        if item.is_dir():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)


def _write_helper(folder: Path, payload: Path, root: Path) -> Path:
    import sys

    helper = folder / ("apply-update.cmd" if sys.platform.startswith("win") else "apply-update.sh")
    if sys.platform.startswith("win"):
        helper.write_text(
            "@echo off\r\n"
            "timeout /t 2 /nobreak >nul\r\n"
            # Windows of shared apps run the same program and would keep its files locked.
            "taskkill /F /IM NARNA.exe >nul 2>&1\r\n"
            f'xcopy /E /I /Y "{payload}" "{root}"\r\n'
            f'start "" "{root / "NARNA.exe"}"\r\n',
            encoding="utf-8",
        )
    else:
        helper.write_text(
            "#!/bin/sh\n"
            "sleep 2\n"
            f'cp -R "{payload}/." "{root}/"\n'
            f'open "{root}" 2>/dev/null || "{root}/NARNA" &\n',
            encoding="utf-8",
        )
        helper.chmod(0o755)
    return helper


def _spawn_helper(helper: Path) -> None:
    import subprocess
    import sys

    if sys.platform.startswith("win"):
        subprocess.Popen(["cmd", "/c", str(helper)], close_fds=True)
    else:
        subprocess.Popen(["/bin/sh", str(helper)], start_new_session=True)


def apply_pending_on_start(workspace: str | Path) -> dict[str, Any] | None:
    """Apply a staged package before the window opens, when this process is the packaged app."""
    from pathlib import Path

    folder = Path(workspace) / "updates"
    if not _pending_path(folder).is_file():
        return None
    try:
        return install_update(str(folder), relaunch=False)
    except Exception as exc:
        return {"ok": False, "installed": False, "error": str(exc)[:200]}
