"""Per-channel reply windows for human (owner) replies from the Nana inbox.

Bot replies are always immediate (they answer the message that just arrived), so only owner replies
can fall outside a window. Facts (see docs/CHANNELS-RD.md):

* Messenger / Instagram: 24h standard messaging window; Instagram also has the separate 7-day
  HUMAN_AGENT window (human replies only; needs Human Agent approval from Meta).
* Zalo OA consulting (CS) message: free inside 48h of the user's last interaction, allowed up to
  7 days, billable after 48h.
* Threads has no DMs.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .. import config
from ..plans import aware

MESSENGER_WINDOW_H = 24
INSTAGRAM_WINDOW_H = 24
INSTAGRAM_HUMAN_AGENT_H = 24 * 7
ZALO_FREE_WINDOW_H = 48
ZALO_MAX_WINDOW_H = 24 * 7

STANDARD = "standard"
HUMAN_AGENT = "human_agent"
PAID = "paid"


class WindowError(PermissionError):
    """Owner reply is not allowed (outside the window / channel has no DMs)."""

    def __init__(self, code: str, detail: str):
        super().__init__(code)
        self.code = code
        self.detail = detail


def plan_owner_reply(conv: Any, now: datetime) -> str:
    """Return how an owner reply must be sent (STANDARD | HUMAN_AGENT | PAID) or raise WindowError."""
    channel = conv.channel
    last = aware(conv.last_customer_at)
    age = (now - last) if last is not None else None

    def within(hours: int) -> bool:
        return age is not None and age <= timedelta(hours=hours)

    if channel == "messenger":
        if not within(MESSENGER_WINDOW_H):
            raise WindowError("outside_24h_window", "Đã quá 24 giờ kể từ tin nhắn cuối của khách")
        return STANDARD
    if channel == "instagram":
        if within(INSTAGRAM_WINDOW_H):
            return STANDARD
        if config.human_agent_enabled() and within(INSTAGRAM_HUMAN_AGENT_H):
            return HUMAN_AGENT
        hint = "" if config.human_agent_enabled() else " (tính năng Human Agent chưa được bật cho ứng dụng)"
        raise WindowError("outside_24h_window", f"Đã quá 24 giờ kể từ tin nhắn cuối của khách trên Instagram{hint}")
    if channel == "zalo":
        if within(ZALO_FREE_WINDOW_H):
            return STANDARD
        if config.zalo_paid_cs_enabled() and within(ZALO_MAX_WINDOW_H):
            return PAID
        raise WindowError(
            "outside_48h_window",
            "Đã quá 48 giờ kể từ tương tác cuối của khách trên Zalo. Tin nhắn tư vấn sau 48 giờ (tối đa 7 ngày) "
            "bị Zalo tính phí và đang tắt",
        )
    if channel == "threads":
        raise WindowError("no_direct_messages", "Threads không có tin nhắn trực tiếp — hãy trả lời trong mục Bình luận")
    return STANDARD
