"""Check GitHub Releases and download an update package. The running app is not replaced."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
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
    return {
        "ok": True,
        "current": info.get("current"),
        "latest": info.get("latest"),
        "downloaded": True,
        "installed": False,
        "path": str(target),
        "asset": name,
        "note": "The package is saved locally. Install it after the app is closed. This check does not replace the running app.",
    }
