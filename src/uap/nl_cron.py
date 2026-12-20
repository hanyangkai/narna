"""Natural-language cron → everyMinutes / runAt / deliverTo (Hermes-like)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_nl_schedule(text: str) -> dict[str, Any]:
    """
    Parse phrases like:
      every day remind me to review risk via telegram:123456
      in 10 minutes check portfolio to discord:channelId
      every hour ping health via slack:C0123
    Returns {everyMinutes?, runAt?, prompt, channel?, deliverTo?, raw}.
    """
    raw = (text or "").strip()
    if not raw:
        raise ValueError("schedule text required")

    channel = "job"
    deliver_to: str | None = None
    ch_m = re.search(
        r"\b(?:to|on|via)\s+(telegram|discord|slack|email|web|whatsapp)"
        r"(?:\s*[:=]\s*([^\s,]+))?",
        raw,
        re.I,
    )
    if ch_m:
        channel = ch_m.group(1).lower()
        if ch_m.group(2):
            deliver_to = ch_m.group(2).strip().strip("'\"")

    body = re.sub(r"^/cron\s+", "", raw, flags=re.I).strip()
    # Remove delivery clause from prompt body
    body = re.sub(
        r"\b(?:to|on|via)\s+(telegram|discord|slack|email|web|whatsapp)"
        r"(?:\s*[:=]\s*[^\s,]+)?",
        " ",
        body,
        flags=re.I,
    )
    body = re.sub(r"\s+", " ", body).strip()

    every: int | None = None
    run_at: str | None = None
    prompt = body

    iso_m = re.search(r"\bat\s+(\d{4}-\d{2}-\d{2}T[\d:.\-+Z]+)\b", body, re.I)
    if iso_m:
        run_at = iso_m.group(1)
        prompt = (body[: iso_m.start()] + body[iso_m.end() :]).strip()
        prompt = re.sub(r"^(run|schedule|remind(?:\s+me)?)\s+", "", prompt, flags=re.I).strip()
        return _result(None, run_at, prompt or body, channel, deliver_to, raw)

    in_m = re.search(r"\bin\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b", body, re.I)
    if in_m:
        n = int(in_m.group(1))
        unit = in_m.group(2).lower()
        delta = timedelta(hours=n) if unit.startswith("h") else timedelta(minutes=n)
        run_at = _iso(_now() + delta)
        prompt = (body[: in_m.start()] + body[in_m.end() :]).strip()
        prompt = re.sub(r"^(run|schedule|remind(?:\s+me)?)\s+", "", prompt, flags=re.I).strip()
        return _result(None, run_at, prompt or "scheduled reminder", channel, deliver_to, raw)

    patterns: list[tuple[re.Pattern[str], int]] = [
        (re.compile(r"\bevery\s+(\d+)\s*(minutes?|mins?)\b", re.I), 0),
        (re.compile(r"\bevery\s+(\d+)\s*(hours?|hrs?)\b", re.I), 0),
        (re.compile(r"\bmỗi\s+(\d+)\s*(phút)\b", re.I), 0),
        (re.compile(r"\bmỗi\s+(\d+)\s*(giờ)\b", re.I), 0),
        (re.compile(r"\bevery\s+hour\b", re.I), 60),
        (re.compile(r"\bhourly\b", re.I), 60),
        (re.compile(r"\bmỗi\s+giờ\b", re.I), 60),
        (re.compile(r"\bevery\s+day\b|\bdaily\b", re.I), 1440),
        (re.compile(r"\bmỗi\s+ngày\b|\bhàng\s+ngày\b", re.I), 1440),
        (re.compile(r"\bevery\s+week\b|\bweekly\b", re.I), 10080),
        (re.compile(r"\bmỗi\s+tuần\b|\bhàng\s+tuần\b", re.I), 10080),
        (re.compile(r"\bevery\s+monday\b", re.I), 10080),
        (re.compile(r"\bmỗi\s+thứ\s+(hai|ba|tư|năm|sáu|bảy)\b|\bmỗi\s+chủ\s*nhật\b", re.I), 10080),
    ]

    for pat, fixed in patterns:
        m = pat.search(body)
        if not m:
            continue
        if fixed:
            every = fixed
        else:
            n = int(m.group(1))
            unit = (m.group(2) or "").lower() if m.lastindex and m.lastindex >= 2 else ""
            every = n * 60 if unit.startswith("h") or unit == "giờ" else n
        prompt = (body[: m.start()] + body[m.end() :]).strip()
        break

    prompt = re.sub(
        r"^(run|schedule|remind(?:\s+me)?(?:\s+to)?)\s+",
        "",
        prompt,
        flags=re.I,
    ).strip()
    prompt = re.sub(r"^(to|that)\s+", "", prompt, flags=re.I).strip() or body

    if every is None and run_at is None:
        run_at = _iso(_now() + timedelta(minutes=1))

    return _result(every, run_at, prompt[:4000], channel, deliver_to, raw)


def _result(
    every: int | None,
    run_at: str | None,
    prompt: str,
    channel: str,
    deliver_to: str | None,
    raw: str,
) -> dict[str, Any]:
    return {
        "everyMinutes": every,
        "runAt": run_at,
        "prompt": prompt,
        "channel": channel,
        "deliverTo": deliver_to,
        "raw": raw,
    }
