"""Provider-agnostic tool-calling loop for one customer message."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..llm.base import AgentTurn, LLMProvider, ToolCall, customer_block
from ..models import Shop, ShopConversation
from .prompt import build_agent_prompt
from .tools import ToolContext, call_tool, openai_tools_schema

logger = logging.getLogger("nana-shop")

MAX_STEPS = 5
DEFAULT_BUDGET_S = 20.0
STEP_TIMEOUT_S = 8.0


@dataclass
class AgentOutcome:
    reply_text: str = ""
    intent: str = "other"
    handoff: bool = False
    handoff_reason: str = ""
    handoff_reply: str = ""
    order: Any = None
    order_created: bool = False
    allowed_amounts: set[int] = field(default_factory=set)
    loyal_note: str = ""
    buttons: list[dict[str, Any]] = field(default_factory=list)
    button_style: str = "quick"
    trace: dict[str, Any] = field(default_factory=dict)
    used_agent: bool = True
    fallback: bool = False  # provider had no tools → caller should use single-call path


def _history_messages(history: list[dict[str, str]]) -> list[dict[str, Any]]:
    msgs: list[dict[str, Any]] = []
    for m in history:
        if m["role"] == "customer":
            msgs.append({"role": "user", "content": customer_block(m["text"])})
        else:
            msgs.append({"role": "assistant", "content": m["text"]})
    return msgs


def _tool_result_message(call: ToolCall, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "content": json.dumps(result, ensure_ascii=False, default=str),
    }


def run_agent(
    db: Session,
    shop: Shop,
    conv: ShopConversation,
    *,
    knowledge: dict[str, Any],
    history: list[dict[str, str]],
    user_text: str,
    provider: LLMProvider,
    now: datetime,
    draft: dict[str, Any] | None = None,
    max_steps: int = MAX_STEPS,
    budget_s: float = DEFAULT_BUDGET_S,
) -> AgentOutcome:
    """Run up to max_steps tool rounds. Falls back when the provider cannot call tools."""
    if not getattr(provider, "supports_tools", False):
        return AgentOutcome(used_agent=False, fallback=True)

    system = build_agent_prompt(knowledge, draft=draft or {})
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        *_history_messages(history),
        {"role": "user", "content": customer_block(user_text)},
    ]
    tools = openai_tools_schema()
    ctx = ToolContext(db=db, shop=shop, conv=conv, knowledge=knowledge, now=now, user_text=user_text)
    started = time.monotonic()
    tokens_in = tokens_out = 0
    provider_name = getattr(provider, "name", "unknown")
    model_name = getattr(provider, "model", "") or ""
    steps = 0
    final_text = ""

    while steps < max_steps:
        if time.monotonic() - started > budget_s:
            logger.warning("agent budget exhausted after %s steps", steps)
            break
        step_started = time.monotonic()
        try:
            turn: AgentTurn = provider.generate_agent_turn(messages, tools, timeout_s=STEP_TIMEOUT_S)
        except Exception as e:  # noqa: BLE001
            logger.warning("agent turn failed: %s", e)
            if steps == 0:
                return AgentOutcome(used_agent=False, fallback=True,
                                    trace={"path": "agent", "error": type(e).__name__})
            break
        usage = turn.usage or {}
        tokens_in += int(usage.get("tokensIn") or 0)
        tokens_out += int(usage.get("tokensOut") or 0)
        if not model_name:
            model_name = str(usage.get("model") or "")
        steps += 1

        if turn.tool_calls:
            # Record assistant tool-call message for the next round
            messages.append({
                "role": "assistant",
                "content": turn.content or "",
                "tool_calls": [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)}}
                    for c in turn.tool_calls
                ],
            })
            for call in turn.tool_calls:
                result = call_tool(ctx, call.name, call.arguments)
                messages.append(_tool_result_message(call, result))
                if ctx.stop:
                    break
            if ctx.stop:
                break
            # Per-step soft timeout: continue if under budget
            if time.monotonic() - step_started > STEP_TIMEOUT_S and time.monotonic() - started > budget_s * 0.8:
                break
            continue

        final_text = (turn.content or "").strip()
        break

    ms = int((time.monotonic() - started) * 1000)
    tool_trace = [
        {"name": t.name, "args": t.args_summary, "result": t.result_summary, "ms": t.ms, "ok": t.ok}
        for t in ctx.traces
    ]
    trace = {
        "path": "agent",
        "provider": provider_name,
        "model": model_name,
        "tokensIn": tokens_in,
        "tokensOut": tokens_out,
        "ms": ms,
        "steps": steps,
        "tools": tool_trace,
    }

    if ctx.handoff:
        return AgentOutcome(
            reply_text=ctx.handoff_reply or final_text,
            intent="handoff",
            handoff=True,
            handoff_reason=ctx.handoff_reason or "agent_handoff",
            handoff_reply=ctx.handoff_reply,
            order=ctx.order,
            order_created=ctx.order_created,
            allowed_amounts=set(ctx.allowed_amounts),
            loyal_note=ctx.loyal_note,
            buttons=list(ctx.buttons),
            button_style=ctx.button_style,
            trace=trace,
        )

    if not final_text and ctx.order is not None:
        final_text = f"Dạ shop đã ghi nhận đơn #{ctx.order.id} ạ."
    if not final_text and ctx.traces:
        # Last tool gave a customer-facing message we can surface carefully
        last = ctx.traces[-1]
        if "message" in (last.result_summary or ""):
            final_text = ""

    return AgentOutcome(
        reply_text=final_text,
        intent="order" if ctx.order_created else ("other" if final_text else "handoff"),
        handoff=not bool(final_text.strip()),
        handoff_reason="" if final_text.strip() else "agent_empty",
        order=ctx.order,
        order_created=ctx.order_created,
        allowed_amounts=set(ctx.allowed_amounts),
        loyal_note=ctx.loyal_note,
        buttons=list(ctx.buttons),
        button_style=ctx.button_style,
        trace=trace,
    )
