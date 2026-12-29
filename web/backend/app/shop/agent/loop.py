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
    fallback: bool = False  # provider had no tools / budget → caller should use single-call path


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


def _assistant_tool_message(turn: AgentTurn) -> dict[str, Any]:
    tool_calls = []
    for c in turn.tool_calls:
        item: dict[str, Any] = {
            "id": c.id,
            "type": "function",
            "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)},
        }
        if c.thought_signature:
            item["thoughtSignature"] = c.thought_signature
        tool_calls.append(item)
    return {"role": "assistant", "content": turn.content or "", "tool_calls": tool_calls}


def _remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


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
    step_timeout_s: float = STEP_TIMEOUT_S,
) -> AgentOutcome:
    """Run up to max_steps tool rounds. Falls back when the provider cannot call tools or budget dies early."""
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
    deadline = started + budget_s
    tokens_in = tokens_out = 0
    provider_name = getattr(provider, "name", "unknown")
    model_name = getattr(provider, "model", "") or ""
    steps = 0
    final_text = ""
    budget_hit = False

    while steps < max_steps:
        left = _remaining(deadline)
        if left <= 0.05:
            logger.warning("agent budget exhausted before step %s", steps + 1)
            budget_hit = True
            break
        step_budget = min(step_timeout_s, left)
        try:
            turn: AgentTurn = provider.generate_agent_turn(messages, tools, timeout_s=step_budget)
        except Exception as e:  # noqa: BLE001
            logger.warning("agent turn failed: %s", e)
            if steps == 0 and not ctx.traces:
                return AgentOutcome(
                    used_agent=False, fallback=True,
                    trace={"path": "agent", "error": type(e).__name__, "ms": int((time.monotonic() - started) * 1000)},
                )
            budget_hit = True
            break
        usage = turn.usage or {}
        tokens_in += int(usage.get("tokensIn") or 0)
        tokens_out += int(usage.get("tokensOut") or 0)
        if not model_name:
            model_name = str(usage.get("model") or "")
        steps += 1

        if turn.tool_calls:
            messages.append(_assistant_tool_message(turn))
            for call in turn.tool_calls:
                if _remaining(deadline) <= 0:
                    budget_hit = True
                    break
                result = call_tool(ctx, call.name, call.arguments)
                messages.append(_tool_result_message(call, result))
                if ctx.stop:
                    break
            if ctx.stop or budget_hit:
                break
            continue

        final_text = (turn.content or "").strip()
        break
    else:
        # Hit max_steps without a final text turn
        budget_hit = budget_hit or not final_text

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
        **({"budget_exceeded": True} if budget_hit else {}),
    }

    # Budget dead with no usable final answer: fall back to single-call unless tools already mutated state.
    if budget_hit and not final_text and not ctx.handoff and not ctx.stop:
        if ctx.order_created or ctx.order is not None or ctx.traces:
            return AgentOutcome(
                intent="handoff",
                handoff=True,
                handoff_reason="agent_budget",
                order=ctx.order,
                order_created=ctx.order_created,
                allowed_amounts=set(ctx.allowed_amounts),
                loyal_note=ctx.loyal_note,
                buttons=list(ctx.buttons),
                button_style=ctx.button_style,
                trace=trace,
            )
        return AgentOutcome(used_agent=False, fallback=True, trace=trace)

    if ctx.handoff:
        return AgentOutcome(
            reply_text="",
            intent="handoff",
            handoff=True,
            handoff_reason=ctx.handoff_reason or "agent_handoff",
            handoff_reply="",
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

    if not final_text.strip():
        # Never silent: handoff so engine sends shop handoff_message
        return AgentOutcome(
            intent="handoff",
            handoff=True,
            handoff_reason="agent_empty",
            order=ctx.order,
            order_created=ctx.order_created,
            allowed_amounts=set(ctx.allowed_amounts),
            loyal_note=ctx.loyal_note,
            buttons=list(ctx.buttons),
            button_style=ctx.button_style,
            trace=trace,
        )

    return AgentOutcome(
        reply_text=final_text,
        intent="order" if ctx.order_created else "other",
        handoff=False,
        order=ctx.order,
        order_created=ctx.order_created,
        allowed_amounts=set(ctx.allowed_amounts),
        loyal_note=ctx.loyal_note,
        buttons=list(ctx.buttons),
        button_style=ctx.button_style,
        trace=trace,
    )
