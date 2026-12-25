"""Per-workspace model cost ledger. Actual provider cost stays empty unless reported."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ids import new_id

# USD per 1M tokens. Used only as an estimate when the provider does not return a price.
ESTIMATE_RATES = {
    "mock": (0.0, 0.0),
    "gemini": (0.10, 0.40),
    "openrouter": (0.15, 0.60),
    "openai": (0.15, 0.60),
    "anthropic": (0.80, 4.00),
    "ollama": (0.0, 0.0),
}


# List prices per model, USD per 1M tokens. They win over the provider rate. Checked 2026-12-25; still an estimate.
MODEL_RATES = (
    (":free", (0.0, 0.0)),
    ("openrouter/free", (0.0, 0.0)),
    ("gemini-3.5-flash-lite", (0.30, 2.50)),
    ("claude-haiku-5-5", (0.10, 0.50)),
    ("claude-haiku-5.5", (0.10, 0.50)),
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def estimate_usd(provider: str, prompt_tokens: int, completion_tokens: int, model: str = "") -> float:
    name = str(model or "").lower()
    by_model = next((rates for part, rates in MODEL_RATES if part in name), None)
    prompt_rate, completion_rate = by_model or ESTIMATE_RATES.get(str(provider or "").lower(), (0.50, 1.50))
    return round(
        (max(0, prompt_tokens) * prompt_rate + max(0, completion_tokens) * completion_rate) / 1_000_000,
        6,
    )


def _spent(rows: list[dict[str, Any]], *, company_id: str | None = None, month: str | None = None) -> float:
    wanted = month or _now()[:7]
    total = 0.0
    for row in rows:
        if not str(row.get("ts") or "").startswith(wanted):
            continue
        owner = row.get("companyId")
        if company_id and owner and owner != company_id:
            continue
        actual = row.get("actualUsd")
        total += float(actual if actual is not None else row.get("estimatedUsd") or 0)
    return round(total, 6)


class CostLedger:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "cost-ledger.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        provider: str,
        model: str = "",
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        session_id: str | None = None,
        agent_id: str | None = None,
        actual_usd: float | None = None,
        kind: str = "ask",
        latency_ms: int | None = None,
        company_id: str | None = None,
        department: str | None = None,
    ) -> dict[str, Any]:
        estimated = estimate_usd(provider, int(prompt_tokens or 0), int(completion_tokens or 0), model)
        row = {
            "entryId": new_id("cost"),
            "kind": kind,
            "provider": str(provider or "unknown"),
            "model": str(model or ""),
            "promptTokens": int(prompt_tokens or 0),
            "completionTokens": int(completion_tokens or 0),
            "estimatedUsd": estimated,
            "actualUsd": actual_usd,
            "sessionId": session_id,
            "agentId": agent_id,
            "latencyMs": int(latency_ms) if latency_ms is not None else None,
            "ts": _now(),
        }
        if company_id:
            row["companyId"] = company_id
        if department:
            row["department"] = department
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def _rows(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows

    def list_entries(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return self._rows()[-max(1, min(int(limit or 50), 500)) :]

    def month_spent(self, *, company_id: str | None = None, month: str | None = None) -> float:
        """USD spent in one calendar month (UTC): the reported price when there is one, otherwise the estimate.

        With company_id, runs of other companies are left out. Chat runs have no company and always count.
        """
        return _spent(self._rows(), company_id=company_id, month=month)

    def summary(self, *, company_id: str | None = None) -> dict[str, Any]:
        every = self._rows()
        rows = every[-500:]
        estimated = round(sum(float(row.get("estimatedUsd") or 0) for row in rows), 6)
        actual_values = [float(row["actualUsd"]) for row in rows if row.get("actualUsd") is not None]
        return {
            "count": len(rows),
            "promptTokens": sum(int(row.get("promptTokens") or 0) for row in rows),
            "completionTokens": sum(int(row.get("completionTokens") or 0) for row in rows),
            "estimatedUsd": estimated,
            "actualUsd": round(sum(actual_values), 6) if actual_values else None,
            "actualAvailable": bool(actual_values),
            "recent": rows[-12:],
            "month": _now()[:7],
            "monthUsd": _spent(every, company_id=company_id),
        }


def record_ask_cost(
    workspace: str | Path,
    result: dict[str, Any],
    *,
    provider: str = "mock",
    agent_id: str | None = None,
) -> dict[str, Any]:
    answer = str(result.get("answer") or "")
    models = result.get("modelsUsed") or []
    model = ""
    if isinstance(models, list) and models:
        first = models[0]
        model = str(first.get("model") if isinstance(first, dict) else first)
        if isinstance(first, dict) and first.get("provider"):
            provider = str(first.get("provider"))
    prompt_tokens = max(1, len(str(result.get("sessionId") or "")) + 8)
    completion_tokens = max(1, len(answer) // 4)
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    if usage:
        prompt_tokens = int(usage.get("promptTokens") or prompt_tokens)
        completion_tokens = int(usage.get("completionTokens") or completion_tokens)
    actual = usage.get("costUsd") if usage else None
    return CostLedger(workspace).record(
        provider=provider,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        session_id=str(result.get("sessionId") or "") or None,
        agent_id=agent_id or str(result.get("skillId") or "") or None,
        actual_usd=float(actual) if actual is not None else None,
        kind="ask",
        latency_ms=int(result["latencyMs"]) if result.get("latencyMs") is not None else None,
    )
