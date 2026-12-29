"""Local broker that starts one container per tenant job.

The API talks to this process over a Unix socket. Only this process mounts
the Docker socket. Each job container is bound to one tenant directory.
"""

from __future__ import annotations

import json
import os
import socket
import socketserver
import threading
import time
from pathlib import Path
from typing import Any

from .tenant_sandbox import (
    SandboxError,
    acquire_slot,
    container_spec,
    relative_inside,
    release_slot,
    sandbox_max,
    workspace_for_path,
)

_DOCKER = "/var/run/docker.sock"
_MODEL_ENV = (
    "NANA_GEMINI_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "UAP_GEMINI_API_KEY",
    "NANA_SHOP_LLM_MODEL",
    "NANA_OPENROUTER_API_KEY",
    "NANA_OPENROUTER_MODEL",
    "TAVILY_API_KEY",
    "EXA_API_KEY", "FIRECRAWL_API_KEY",
)
_running = 0
_running_lock = threading.Lock()


class _DockerConnection:
    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(30)
        self.sock.connect(_DOCKER)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def _docker(method: str, path: str, body: dict[str, Any] | None = None, *, timeout: float = 30) -> tuple[int, bytes]:
    payload = b"" if body is None else json.dumps(body).encode("utf-8")
    headers = [
        f"{method} {path} HTTP/1.1",
        "Host: docker",
        "Connection: close",
    ]
    if body is not None:
        headers.append("Content-Type: application/json")
        headers.append(f"Content-Length: {len(payload)}")
    raw = ("\r\n".join(headers) + "\r\n\r\n").encode("utf-8") + payload
    conn = _DockerConnection()
    conn.sock.settimeout(timeout)
    try:
        conn.sock.sendall(raw)
        chunks: list[bytes] = []
        while True:
            piece = conn.sock.recv(65536)
            if not piece:
                break
            chunks.append(piece)
    finally:
        conn.close()
    data = b"".join(chunks)
    head, _, rest = data.partition(b"\r\n\r\n")
    status_line = head.split(b"\r\n", 1)[0].decode("ascii", "replace")
    try:
        status = int(status_line.split()[1])
    except Exception:
        status = 0
    if b"transfer-encoding: chunked" in head.lower():
        rest = _dechunk(rest)
    return status, rest


def _dechunk(data: bytes) -> bytes:
    out = bytearray()
    view = memoryview(data)
    while view:
        line, _, rest = bytes(view).partition(b"\r\n")
        if not line:
            break
        try:
            size = int(line.split(b";", 1)[0], 16)
        except ValueError:
            break
        if size == 0:
            break
        out.extend(rest[:size])
        view = memoryview(rest[size + 2 :])
    return bytes(out)


def _docker_json(method: str, path: str, body: dict[str, Any] | None = None, *, timeout: float = 30) -> Any:
    status, raw = _docker(method, path, body, timeout=timeout)
    if status >= 400 or status == 0:
        detail = raw.decode("utf-8", "replace")[:300]
        raise SandboxError(f"docker {method} {path} failed ({status}): {detail}")
    if not raw.strip():
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {"raw": raw.decode("utf-8", "replace")}


def host_tenant_root() -> Path:
    override = (os.environ.get("UAP_SANDBOX_HOST_TENANT_ROOT") or "").strip()
    if override:
        return Path(override)
    hostname = socket.gethostname()
    info = _docker_json("GET", f"/containers/{hostname}/json")
    mounts = info.get("Mounts") if isinstance(info, dict) else None
    if not isinstance(mounts, list):
        raise SandboxError("sandbox broker cannot see the tenant volume")
    for mount in mounts:
        if not isinstance(mount, dict):
            continue
        if str(mount.get("Destination") or "") != "/data/tenants":
            continue
        source = str(mount.get("Source") or "")
        if source:
            return Path(source)
    raise SandboxError("tenant volume is not mounted at /data/tenants")


def _image() -> str:
    return (os.environ.get("UAP_SANDBOX_IMAGE") or "narna-vps-api").strip()


def _model_env(llm: dict[str, Any] | None) -> list[str]:
    env = [
        "PYTHONPATH=/app/src:/app/web/backend",
        "UAP_SHELL_BACKEND=local",
        "UAP_TENANT_SANDBOX=off",
        "NARNA_SOCIAL_OUTBOX_WAIT=1",
    ]
    for name in _MODEL_ENV:
        value = (os.environ.get(name) or "").strip()
        if value:
            env.append(f"{name}={value}")
    if llm:
        key = str(llm.get("apiKey") or "").strip()
        if key:
            env.append(f"UAP_JOB_LLM_KEY={key}")
            env.append(f"UAP_JOB_LLM_PROVIDER={str(llm.get('provider') or 'openrouter')}")
            if llm.get("model"):
                env.append(f"UAP_JOB_LLM_MODEL={llm.get('model')}")
            if llm.get("baseUrl"):
                env.append(f"UAP_JOB_LLM_BASE_URL={llm.get('baseUrl')}")
    return env


def _host_workspace(workspace: Path) -> str:
    local_root = Path(os.environ.get("UAP_TENANT_ROOT") or "/data/tenants").resolve()
    resolved = workspace_for_path(workspace, root=local_root)
    rel = resolved.relative_to(local_root)
    return str(host_tenant_root() / rel)


def _wait_container(container_id: str, timeout: float) -> int:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, raw = _docker("POST", f"/containers/{container_id}/wait", timeout=min(30, max(1, deadline - time.time())))
        except TimeoutError:
            # The container is still working. Docker answers this call only when it stops.
            continue
        if status == 200:
            try:
                return int(json.loads(raw.decode("utf-8")).get("StatusCode") or 0)
            except Exception:
                return 0
        time.sleep(0.4)
    raise SandboxError("sandbox container timed out")


def _logs(container_id: str) -> tuple[str, str]:
    status, raw = _docker("GET", f"/containers/{container_id}/logs?stdout=1&stderr=1", timeout=20)
    if status >= 400:
        return "", raw.decode("utf-8", "replace")[:2000]
    stdout = bytearray()
    stderr = bytearray()
    view = raw
    # Docker multiplexes stdout/stderr with an 8-byte header when no TTY.
    while len(view) >= 8 and view[0] in {1, 2}:
        size = int.from_bytes(view[4:8], "big")
        frame = view[8 : 8 + size]
        if view[0] == 1:
            stdout.extend(frame)
        else:
            stderr.extend(frame)
        view = view[8 + size :]
    if not stdout and not stderr:
        stdout.extend(raw)
    return stdout.decode("utf-8", "replace"), stderr.decode("utf-8", "replace")


def _remove(container_id: str) -> None:
    try:
        _docker("DELETE", f"/containers/{container_id}?force=1", timeout=20)
    except Exception:
        pass


def _start(spec: dict[str, Any], *, timeout: float) -> tuple[int, str, str]:
    created = _docker_json("POST", "/containers/create", spec)
    container_id = str(created.get("Id") or "")
    if not container_id:
        raise SandboxError("docker did not create a sandbox container")
    try:
        _docker_json("POST", f"/containers/{container_id}/start")
        code = _wait_container(container_id, timeout)
        stdout, stderr = _logs(container_id)
        return code, stdout, stderr
    finally:
        _remove(container_id)


def _queue(timeout: float) -> None:
    if not acquire_slot(timeout=timeout):
        raise SandboxError("sandbox queue is full")


def run_job_container(workspace: Path, job_id: str, *, llm: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
    global _running
    queue_sec = float(os.environ.get("UAP_SANDBOX_QUEUE_SEC") or "120")
    _queue(queue_sec)
    with _running_lock:
        _running += 1
    try:
        host_ws = _host_workspace(workspace)
        safe = "".join(ch for ch in job_id if ch.isalnum() or ch in "-_")[:80]
        spec = container_spec(
            image=_image(),
            host_workspace=host_ws,
            command=[
                "python",
                "-m",
                "uap.sandbox_worker",
                "--workspace",
                "/work",
                "--job",
                f"/work/.uap/sandbox-jobs/{safe}.json",
            ],
            env=_model_env(llm),
            network="bridge",
        )
        code, _stdout, stderr = _start(spec, timeout=timeout)
        result_path = workspace / ".uap" / "sandbox-jobs" / f"{safe}.result.json"
        if not result_path.exists():
            raise SandboxError((stderr or "sandbox job did not write a result")[:300])
        if code != 0:
            raise SandboxError((stderr or "sandbox job failed")[:300])
        return {"ok": True}
    finally:
        with _running_lock:
            _running = max(0, _running - 1)
        release_slot()


def run_shell_container(workspace: Path, cwd: str, argv: list[str], *, timeout: float) -> dict[str, Any]:
    global _running
    if not argv or any(not isinstance(item, str) or not item for item in argv):
        raise SandboxError("shell argv is required")
    queue_sec = float(os.environ.get("UAP_SANDBOX_QUEUE_SEC") or "120")
    _queue(queue_sec)
    with _running_lock:
        _running += 1
    try:
        host_ws = _host_workspace(workspace)
        rel = relative_inside(workspace, workspace / cwd)
        workdir = "/work" if rel == "." else f"/work/{rel}"
        spec = container_spec(
            image=_image(),
            host_workspace=host_ws,
            command=argv,
            env=["UAP_SHELL_BACKEND=local"],
            network="none",
            workdir=workdir,
        )
        code, stdout, stderr = _start(spec, timeout=timeout + 5)
        return {
            "ok": True,
            "okResult": code == 0,
            "exitCode": code,
            "stdout": stdout[:8000],
            "stderr": stderr[:2000],
        }
    finally:
        with _running_lock:
            _running = max(0, _running - 1)
        release_slot()


def handle(payload: dict[str, Any]) -> dict[str, Any]:
    op = str(payload.get("op") or "")
    if op == "status":
        return {"ok": True, "ready": True, "running": _running, "max": sandbox_max()}
    if op == "run_job":
        workspace = workspace_for_path(str(payload.get("workspace") or ""))
        llm = payload.get("llm") if isinstance(payload.get("llm"), dict) else None
        return run_job_container(
            workspace,
            str(payload.get("jobId") or ""),
            llm=llm,
            timeout=float(payload.get("timeoutSec") or 900),
        )
    if op == "shell":
        workspace = workspace_for_path(str(payload.get("workspace") or ""))
        argv = payload.get("argv") if isinstance(payload.get("argv"), list) else []
        return run_shell_container(
            workspace,
            str(payload.get("cwd") or "."),
            [str(item) for item in argv],
            timeout=float(payload.get("timeoutSec") or 15),
        )
    raise SandboxError("unknown sandbox operation")


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        line = self.rfile.readline(1_000_000)
        try:
            payload = json.loads(line.decode("utf-8"))
            if not isinstance(payload, dict):
                raise SandboxError("sandbox request must be an object")
            reply = handle(payload)
        except Exception as exc:
            reply = {"ok": False, "error": str(exc)[:400]}
        self.wfile.write((json.dumps(reply) + "\n").encode("utf-8"))


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def serve(path: str | None = None) -> None:
    sock_path = path or (os.environ.get("UAP_SANDBOX_SOCK") or "/run/narna/sandbox.sock")
    target = Path(sock_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    server = _Server(str(target), _Handler)
    os.chmod(target, 0o660)
    server.serve_forever()


def main() -> int:
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
