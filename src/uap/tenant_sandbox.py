"""Per-job tenant sandbox on one shared host.

Interactive chat still runs in the API process. A company run, a scheduled
agent job, or an allowlisted shell command gets its own container. The
container sees only that tenant workspace, with memory and CPU limits.
When the host is full, the job waits in line.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from pathlib import Path
from typing import Any

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
_SLOTS = threading.BoundedSemaphore(1)
_SLOT_LIMIT = 1
_SLOT_LOCK = threading.Lock()


class SandboxError(RuntimeError):
    """The job could not run inside its tenant sandbox."""


def sandbox_mode() -> str:
    raw = (os.environ.get("UAP_TENANT_SANDBOX") or "off").strip().lower()
    if raw in {"docker", "on", "1", "true"}:
        return "docker"
    return "off"


def _mem_available_bytes() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except Exception:
        return None
    return None


def sandbox_max() -> int:
    raw = (os.environ.get("UAP_SANDBOX_MAX") or "").strip()
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            return 2
    available = _mem_available_bytes()
    if available is None:
        return 2
    gib = available / (1024 ** 3)
    if gib >= 6:
        return 4
    if gib >= 3:
        return 3
    return 2


def sandbox_memory() -> str:
    return (os.environ.get("UAP_SANDBOX_MEMORY") or "512m").strip() or "512m"


def sandbox_cpus() -> str:
    return (os.environ.get("UAP_SANDBOX_CPUS") or "0.5").strip() or "0.5"


def tenant_root() -> Path:
    raw = os.environ.get("UAP_TENANT_ROOT") or os.environ.get("NARNA_TENANT_ROOT") or ""
    if raw:
        return Path(raw)
    return Path.cwd() / ".uap" / "tenants"


def workspace_for_path(path: str | Path, *, root: Path | None = None) -> Path:
    """Return the single tenant workspace that contains path.

    Guest workspaces live under ``guest/<id>``. The shared ``guest`` folder
    itself is not a workspace.
    """
    base = (root or tenant_root()).resolve()
    resolved = Path(path).resolve()
    try:
        rel = resolved.relative_to(base)
    except ValueError as exc:
        raise SandboxError("path is outside the tenant root") from exc
    parts = rel.parts
    if not parts or parts[0] in {".", ".."} or not _SAFE_NAME.match(parts[0]):
        raise SandboxError("tenant path is not allowed")
    if parts[0] == "guest":
        if len(parts) < 2 or not _SAFE_NAME.match(parts[1]):
            raise SandboxError("guest workspace is not allowed")
        return base / "guest" / parts[1]
    return base / parts[0]


def relative_inside(workspace: Path, path: Path) -> str:
    resolved = path.resolve()
    base = workspace.resolve()
    try:
        rel = resolved.relative_to(base)
    except ValueError as exc:
        raise SandboxError("path is outside the tenant workspace") from exc
    if ".." in rel.parts:
        raise SandboxError("path is outside the tenant workspace")
    return rel.as_posix() or "."


def job_dir(workspace: Path) -> Path:
    path = workspace / ".uap" / "sandbox-jobs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_job(workspace: Path, job_id: str, payload: dict[str, Any]) -> Path:
    safe = "".join(ch for ch in job_id if ch.isalnum() or ch in "-_")[:80]
    if not safe:
        raise SandboxError("job id is required")
    path = job_dir(workspace) / f"{safe}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def read_result(workspace: Path, job_id: str) -> dict[str, Any]:
    safe = "".join(ch for ch in job_id if ch.isalnum() or ch in "-_")[:80]
    path = job_dir(workspace) / f"{safe}.result.json"
    if not path.exists():
        raise SandboxError("sandbox job did not write a result")
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SandboxError("sandbox result is unreadable") from exc
    if not isinstance(row, dict):
        raise SandboxError("sandbox result is unreadable")
    return row


def memory_bytes(value: str | None = None) -> int:
    raw = (value or sandbox_memory()).strip().lower()
    match = re.fullmatch(r"(\d+)([kmgt]?)b?", raw)
    if not match:
        return 512 * 1024 * 1024
    amount = int(match.group(1))
    unit = match.group(2)
    scale = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3, "t": 1024**4}[unit]
    return amount * scale


def nano_cpus(value: str | None = None) -> int:
    try:
        cpus = float(value or sandbox_cpus())
    except ValueError:
        cpus = 0.5
    return max(1, int(cpus * 1_000_000_000))


def container_spec(
    *,
    image: str,
    host_workspace: str,
    command: list[str],
    env: list[str],
    network: str,
    workdir: str = "/work",
) -> dict[str, Any]:
    """Docker Engine create body. The only host bind is this tenant workspace."""
    return {
        "Image": image,
        "Cmd": command,
        "WorkingDir": workdir,
        "Env": env,
        "HostConfig": {
            "Binds": [f"{host_workspace}:/work"],
            "Memory": memory_bytes(),
            "NanoCpus": nano_cpus(),
            "PidsLimit": 256,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "NetworkMode": network,
            "AutoRemove": False,
        },
    }


def _slot() -> threading.BoundedSemaphore:
    global _SLOTS, _SLOT_LIMIT
    limit = sandbox_max()
    with _SLOT_LOCK:
        if limit != _SLOT_LIMIT:
            _SLOTS = threading.BoundedSemaphore(limit)
            _SLOT_LIMIT = limit
        return _SLOTS


def acquire_slot(*, timeout: float) -> bool:
    return _slot().acquire(timeout=timeout)


def release_slot() -> None:
    try:
        _slot().release()
    except ValueError:
        pass


def broker_socket() -> str:
    return (os.environ.get("UAP_SANDBOX_SOCK") or "/run/narna/sandbox.sock").strip()


def broker_call(payload: dict[str, Any], *, timeout: float) -> dict[str, Any]:
    path = broker_socket()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(path)
        sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        chunks: list[bytes] = []
        while True:
            piece = sock.recv(65536)
            if not piece:
                break
            chunks.append(piece)
            if b"\n" in piece:
                break
    except OSError as exc:
        raise SandboxError("sandbox broker is unavailable") from exc
    finally:
        sock.close()
    raw = b"".join(chunks).decode("utf-8").strip()
    if not raw:
        raise SandboxError("sandbox broker returned no result")
    try:
        row = json.loads(raw.splitlines()[0])
    except Exception as exc:
        raise SandboxError("sandbox broker returned an unreadable result") from exc
    if not isinstance(row, dict):
        raise SandboxError("sandbox broker returned an unreadable result")
    if not row.get("ok"):
        raise SandboxError(str(row.get("error") or "sandbox job failed"))
    return row


def sandbox_status() -> dict[str, Any]:
    mode = sandbox_mode()
    status: dict[str, Any] = {
        "mode": mode,
        "max": sandbox_max(),
        "memory": sandbox_memory(),
        "cpus": sandbox_cpus(),
        "ready": mode == "off",
    }
    if mode != "docker":
        return status
    try:
        row = broker_call({"op": "status"}, timeout=2)
        status["ready"] = bool(row.get("ready"))
        status["running"] = int(row.get("running") or 0)
    except SandboxError as exc:
        status["ready"] = False
        status["error"] = str(exc)
    return status


def run_workspace_job(
    workspace: str | Path,
    job_id: str,
    payload: dict[str, Any],
    *,
    router: Any = None,
    llm: dict[str, str] | None = None,
    timeout: float = 900,
) -> dict[str, Any]:
    """Run one job against one tenant workspace."""
    from .sandbox_worker import run_job

    root = Path(workspace)
    write_job(root, job_id, payload)
    if sandbox_mode() != "docker":
        result = run_job(root, payload, router=router)
        safe = "".join(ch for ch in job_id if ch.isalnum() or ch in "-_")[:80]
        (job_dir(root) / f"{safe}.result.json").write_text(
            json.dumps(result, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return result
    request = {
        "op": "run_job",
        "workspace": str(root.resolve()),
        "jobId": job_id,
        "timeoutSec": int(timeout),
    }
    if llm:
        request["llm"] = llm
    started = time.time()
    broker_call(request, timeout=timeout + 30)
    if time.time() - started > timeout + 25:
        raise SandboxError("sandbox job timed out")
    return read_result(root, job_id)


def run_shell_in_sandbox(parts: list[str], *, cwd: Path, timeout: int) -> dict[str, Any]:
    workspace = workspace_for_path(cwd)
    rel = relative_inside(workspace, cwd)
    row = broker_call(
        {
            "op": "shell",
            "workspace": str(workspace),
            "cwd": rel,
            "argv": parts,
            "timeoutSec": int(timeout),
        },
        timeout=timeout + 20,
    )
    return {
        "ok": bool(row.get("okResult")),
        "exitCode": row.get("exitCode"),
        "stdout": str(row.get("stdout") or "")[:8000],
        "stderr": str(row.get("stderr") or "")[:2000],
        "cwd": str(cwd),
        "backend": "sandbox",
    }
