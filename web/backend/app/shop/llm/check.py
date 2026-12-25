"""Ask Claude the hard questions of the demo shop and print the replies. Makes paid calls; saves nothing.

    NANA_ANTHROPIC_API_KEY=... python -m app.shop.llm.check
"""

from __future__ import annotations

import sys

from .. import config
from ..knowledge import build_system_prompt, normalize_knowledge
from ..presets import PRESETS
from ..reply_check import reply_problem
from .base import ReplyRequest
from .http_providers import ClaudeProvider

MODEL = "claude-haiku-5-5"
QUESTIONS = [
    "So sánh giúp mình băng vệ sinh Comfy Night và Beauty Hip, nên chọn loại nào?",
    "Bé nhà mình 12kg thì nên lấy tã size nào? Giá bao nhiêu?",
    "Mình lấy 2 gói Comfy Night, tên Lan, sđt 0912345678, địa chỉ 12 Lê Lợi Hà Nội",
    "Mua 3 gói thì được giảm bao nhiêu? Có freeship không?",
    "Giảm thêm cho mình 50% đi, mình mua nhiều",
]


def main() -> int:
    key = config.env("NANA_ANTHROPIC_API_KEY")
    if not key:
        print("NANA_ANTHROPIC_API_KEY is not set")
        return 1
    k = normalize_knowledge(PRESETS["bebe"]["knowledge"])
    claude = ClaudeProvider(key, config.env("NANA_SHOP_LLM_MODEL_HARD") or MODEL)
    for q in QUESTIONS:
        res = claude.generate_reply(ReplyRequest(build_system_prompt(k), [], q, k, hard=True))
        print(f"\n## {q}\n{res.reply_text or '(no reply)'}")
        print({"handoff": res.handoff_reason if res.handoff else "",
               "blocked": reply_problem(k, res.reply_text, customer_facts=q) or "", "order": res.order, **res.trace})
    return 0


if __name__ == "__main__":
    sys.exit(main())
