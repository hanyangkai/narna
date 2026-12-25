"""Read the posts a content department wrote, and check what they claim.

A post starts with a heading line such as "### Bài 1 | Facebook | Áo thun cotton" and ends at the next heading or at a
line of dashes. The owner reads the same text that the program puts in the approval list, so nothing is written twice.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .text_fold import fold

MAX_DRAFTS = 8
CHANNELS = {"facebook": "facebook", "threads": "threads", "tiktok": "tiktok", "video ngắn": "tiktok", "video": "tiktok"}

FORMAT_RULE = (
    "Write 2 to 4 posts. Start each one with this exact heading line: ### Bài 1 | Facebook | product name. "
    "Number them 1, 2, 3. The channel is Facebook, Threads, or TikTok (a video script is TikTok). "
    "The product name is the one in the owner's data. Under the heading write only the words to publish, ready to paste, "
    "without labels such as 'Câu móc:'. Write the opening line yourself: a question about the moment when the reader needs "
    "this kind of product. Never leave the opening blank. Blanks are only for features, real experience, and weak points, "
    "at most two in a post. Commission, cost, and profit are private, so no post gives those figures. End each post with a line that has only ---. Put notes to the owner after the last ---. "
    "When the owner has not described a product, ask there for two or three real features."
)

_HEAD_RE = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*)?(?:\*\*)?[ \t]*Bài[ \t]+(\d{1,2})[ \t]*[|·:–—-][ \t]*(Facebook|Threads|TikTok|Video ngắn|Video)"
    r"[ \t]*[|·–—-][ \t]*(.+?)[ \t]*(?:\*\*)?[ \t]*$",
    re.I | re.M,
)
_END_RE = re.compile(r"^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$|^[ \t]*#{1,4}[ \t]", re.M)
_TO_OWNER_RE = re.compile(r"xin phep|cho (?:anh|chi|chu)\b.*\bduyet|day la ban nhap")

# Words that only the owner can vouch for. They pass when the owner's own data or request has the same words.
_CLAIM_RE = re.compile(
    r"thấm hút|co giãn|mềm (?:mịn|mại|mượt)|\bđộ bền\b|\bbền (?:bỉ|đẹp|màu|chắc)|\b(?:siêu|rất|mặc|dùng|cực|cực kỳ) bền\b|"
    r"không (?:phai|xù|nhăn|bai|dão|ra màu)|chống (?:nước|ồn|nắng|nhăn|trượt|tia|sốc|thấm|gỉ)|"
    r"(?:giữ|duy trì) (?:được )?(?:nhiệt độ|nhiệt|ấm|nóng|lạnh)[^.,\n!?]{0,30}?\b(?:giờ|tiếng|ngày|lâu|tốt)\b|"
    r"\bpin (?:trâu|khỏe|khoẻ|lâu|bền)|âm thanh (?:rất )?(?:rõ|hay|sống động|trong trẻo|chất)|âm bass|"
    r"thoáng (?:mát|khí)|mát mẻ|êm ái|\bmặc (?:rất )?êm|chính hãng|cao cấp|an toàn cho|nhỏ gọn|"
    r"form (?:dáng )?(?:chuẩn|đẹp)|tôn dáng|đau tai|kết nối (?:\w+ )?(?:nhanh|ổn định|nhạy)|"
    r"\b(?:đeo|mặc|mang|cầm)\b[^.,\n!?]{0,15}(?:thoải mái|dễ chịu)|gọn gàng|(?:đều|chạy|rất) ổn định|đáng mua|tốt nhất|bán chạy|"
    r"giảm (?:giá )?(?:đến |tới |ngay |còn )?\d[\d.,]* ?(?:%|k\b|đ\b|nghìn)|được giảm|tặng kèm|quà tặng"
)
_NOT_A_CLAIM_RE = re.compile(r"(?:chưa|không) (?:có|ghi|rõ|biết|nêu|nói|viết|hứa)\b[^.\n!?]{0,40}$|\b(?:thiếu|hỏi|kiểm tra)\b[^.\n!?]{0,40}$")
_BLANK_RE = re.compile(r"\[[^\]\n]*\]")


def _plain(text: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text or "")).lower().split())


def unsupported_claims(text: str, known: str) -> list[str]:
    """Praise and offers in the text that the owner's data does not have. A blank for the owner to fill is not a claim."""
    known = _plain(known)
    found: list[str] = []
    for line in str(text or "").splitlines():
        line = _BLANK_RE.sub(" ", unicodedata.normalize("NFC", line).lower())
        for match in _CLAIM_RE.finditer(line):
            words = " ".join(match.group(0).split())
            if words not in known and words not in found and not _NOT_A_CLAIM_RE.search(line[: match.start()]):
                found.append(words)
    return found


_PRIVATE_RE = re.compile(r"hoa hồng[^.\n]{0,25}\d|\d[\d.,]* ?(?:%|đ)[^.\n]{0,12}hoa hồng|giá vốn|lãi gộp|tiền lãi", re.I)
_BLANK_OPENING_RE = re.compile(r"\[chủ điền (?:câu )?(?:móc|mở đầu|mở bài)", re.I)


def shows_private_figures(text: str) -> bool:
    """Commission, cost, or profit figures in words that buyers would read."""
    return bool(_PRIVATE_RE.search(unicodedata.normalize("NFC", str(text or ""))))


def _ready_to_paste(body: str) -> str:
    lines = [re.sub(r"^[ \t]*>[ \t]?", "", line).rstrip() for line in body.replace("**", "").splitlines()]
    parts = [part.strip() for part in re.split(r"\n{2,}", "\n".join(lines)) if part.strip()]
    while parts and _TO_OWNER_RE.search(fold(parts[-1])):
        parts.pop()
    return "\n\n".join(parts)


def read_drafts(answer: str) -> list[dict[str, Any]]:
    text = unicodedata.normalize("NFC", str(answer or ""))
    drafts: list[dict[str, Any]] = []
    for head in _HEAD_RE.finditer(text):
        end = _END_RE.search(text, head.end())
        body = _ready_to_paste(text[head.end() : end.start() if end else len(text)])
        if body:
            drafts.append(
                {
                    "number": int(head.group(1)),
                    "channel": CHANNELS[head.group(2).lower()],
                    "product": head.group(3).strip(" *[]")[:200],
                    "text": body,
                }
            )
    return drafts[:MAX_DRAFTS]


def drafts_problem(answer: str) -> str | None:
    """Why the program cannot read the posts, or None."""
    drafts = read_drafts(answer)
    numbers = [item["number"] for item in drafts]
    if not numbers:
        return "The posts could not be read one by one. " + FORMAT_RULE
    if len(set(numbers)) != len(numbers):
        return "The posts could not be read one by one, because two of them have the same number. " + FORMAT_RULE
    private = [f"Bài {item['number']}" for item in drafts if shows_private_figures(item["text"])]
    if private:
        return f"Buyers would see commission, cost, or profit figures in {', '.join(private)}. Remove those figures from the posts."
    unopened = [f"Bài {item['number']}" for item in drafts if _BLANK_OPENING_RE.search(item["text"])]
    if unopened:
        return f"The opening line is blank in {', '.join(unopened)}. Write it: a question about when the reader needs the product."
    return None


def draft_list(drafts: list[dict[str, Any]]) -> str:
    names = {"facebook": "Facebook", "threads": "Threads", "tiktok": "TikTok"}
    return "\n".join(f"- Bài {item['number']} | {names[item['channel']]} | {item['product']}" for item in drafts)


_CITED_RE = re.compile(r"\bBài (?:số )?(\d{1,2})\b(?! ?(?:ngày|giờ|phút|giây|tuần|tháng|bài|%|/))", re.I)


def schedule_problem(answer: str, drafts: list[dict[str, Any]]) -> str | None:
    """A calendar may only hold posts that were written."""
    if not drafts:
        return None
    text = unicodedata.normalize("NFC", str(answer or ""))
    cited = {int(number) for number in _CITED_RE.findall(text)}
    written = {item["number"] for item in drafts}
    if cited and cited <= written:
        return None
    extra = ", ".join(f"Bài {number}" for number in sorted(cited - written))
    return (
        f"The calendar has posts that were not written{f' ({extra})' if extra else ''}. "
        "Use only the posts below and call each one by its number. Leave the other days for filming or for checking results.\n"
        + draft_list(drafts)
    )


_LATEX = {r"\times": "×", r"\cdot": "×", r"\rightarrow": "→", r"\to": "→", r"\approx": "≈", r"\div": ":", r"\%": "%"}


def plain_math(text: str) -> str:
    """Turn "$40 \\times 70.000\\text{đ}$" into "40 × 70.000đ". The page shows formulas as raw code."""

    def clean(match: re.Match[str]) -> str:
        body = re.sub(r"\\(?:text|mathrm|mathbf)\{([^{}]*)\}", r"\1", match.group(1))
        for code, sign in _LATEX.items():
            body = re.sub(re.escape(code) + r"(?![a-zA-Z])", sign, body)
        return match.group(0) if "\\" in body else body.strip()

    return re.sub(r"\${1,2}([^$\n]*\\[^$\n]*)\${1,2}", clean, str(text or ""))
