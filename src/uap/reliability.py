"""Idempotency keys and a small circuit breaker for workspace operations."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


class IdempotencyStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "idempotency.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, key: str) -> dict[str, Any] | None:
        cleaned = " ".join(str(key or "").split())[:120]
        if not cleaned:
            return None
        row = self._read().get(cleaned)
        return row if isinstance(row, dict) else None

    def remember(self, key: str, payload: dict[str, Any]) -> dict[str, Any]:
        cleaned = " ".join(str(key or "").split())[:120]
        if not cleaned:
            raise ValueError("idempotency key is required")
        with self._lock:
            data = self._read()
            existing = data.get(cleaned)
            if isinstance(existing, dict):
                return existing
            data[cleaned] = payload
            self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return payload


class CircuitBreaker:
    """Open a provider after repeated failures, then allow one trial call."""

    def __init__(self, *, threshold: int = 5, cooldown_sec: float = 30.0) -> None:
        self.threshold = max(1, int(threshold))
        self.cooldown_sec = max(1.0, float(cooldown_sec))
        self._lock = threading.Lock()
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}

    def guard(self, name: str) -> None:
        key = str(name or "provider")
        with self._lock:
            opened = self._opened_at.get(key)
            if opened is None:
                return
            if time.monotonic() - opened >= self.cooldown_sec:
                return
            raise RuntimeError(f"circuit open for {key}")

    def success(self, name: str) -> None:
        key = str(name or "provider")
        with self._lock:
            self._failures[key] = 0
            self._opened_at.pop(key, None)

    def failure(self, name: str) -> None:
        key = str(name or "provider")
        with self._lock:
            count = int(self._failures.get(key) or 0) + 1
            self._failures[key] = count
            if count >= self.threshold:
                self._opened_at[key] = time.monotonic()


_BREAKER = CircuitBreaker()


def provider_breaker() -> CircuitBreaker:
    return _BREAKER
