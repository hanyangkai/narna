"""Pick the few tools a message needs, so a short chat does not carry every tool schema."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any

from .text_fold import fold

MAX_TOOLS = 15
FIND_TOOL = {
    "name": "find_tools",
    "description": (
        "Find more tools by keyword when the listed tools cannot do the job, "
        "for example gmail, spreadsheet, slack, browser, image, code."
    ),
    "parameters": {"query": "string"},
}
_CORE = (
    "web_search",
    "web_fetch",
    "knowledge_search",
    "skill_get",
    "memory_search",
    "task_create",
    "task_list",
    "workflow_manage",
)
# Words are compared without tone marks. A trailing * matches a prefix.
_GROUPS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    # Offered in the desktop app only. The names match nothing elsewhere.
    (("may tinh", "tren may", "computer", "thu muc", "folder*", "desktop", "documents", "downloads", "man hinh", "file", "files", "tep",
      "excel", "xlsx", "csv", "word", "docx", "pdf", "sap xep", "don dep", "organi*", "doi ten", "rename*"),
     ("computer_list", "computer_read", "computer_find", "computer_organize", "computer_write", "computer_folders")),
    (("ung dung", "phan mem", "app", "apps", "cua so", "man hinh", "tren may", "computer", "bam nut", "bam vao", "click", "mo app", "window*"),
     ("computer_apps", "computer_open_app", "computer_screen", "computer_act")),
    (("excel", "xlsx", "bang tinh", "spreadsheet*", "word", "docx", "slide*", "powerpoint", "pptx", "thuyet trinh", "file", "tep",
      "tai ve", "xuat", "hop dong", "bao gia", "download*"), ("file_create",)),
    (("khach", "tin nhan", "inbox", "comment", "binh luan", "shop", "ban hang", "facebook", "zalo", "instagram", "tiktok",
      "customer*", "fanpage", "page"),
     ("social_channels_list", "social_inbox_read", "social_reply", "social_draft_create", "social_schedule")),
    (("bao gia", "thu tien", "vietqr", "chuyen khoan", "con no", "cong no", "khach no", "no tien", "chua tra", "nhac no", "doi no", "qua han", "thanh toan",
      "quote", "quotes", "invoice*", "owe*", "unpaid", "overdue", "payment*"), ("customer_quote_draft", "customer_quote_list", "debt_reminder_draft")),
    (("thu chi", "so quy", "so tien mat", "ghi so", "vua chi", "da chi", "chi tien", "chi phi", "khoan chi", "khoan thu", "vua tra", "tra tien", "tien dien", "tien nuoc",
      "tien nha", "tien hang", "tien mat", "mat bang", "nhap hang", "tra luong", "vua thu", "thu duoc", "da thu", "doanh thu", "lai lo", "lai hay lo", "loi nhuan", "dong tien", "con bao nhieu tien", "thu bao nhieu", "chi bao nhieu", "lai bao nhieu", "con lai bao nhieu",
      "expense*", "spent", "paid", "income", "profit*", "cash book", "cash flow"), ("cash_entry_add", "cash_book_read")),
    (("voucher*", "vouch*", "coupon*", "ma giam", "giam gia", "tich diem", "diem thuong", "khach cu", "khach quen", "loyalty"), ("social_voucher",)),
    (("dang bai", "bai dang", "bai viet", "caption", "content", "post", "len lich"),
     ("social_channels_list", "social_draft_create", "social_schedule", "artifact_save")),
    (("email", "mail", "thu dien tu", "gmail", "outlook"),
     ("gmail_search", "gmail_read", "gmail_send", "outlook_search", "outlook_read", "outlook_send")),
    (("lich hen", "lich hop", "cuoc hop", "calendar", "meeting"),
     ("calendar_list", "calendar_create", "ms_calendar_list", "ms_calendar_create")),
    (("bang tinh", "sheet*", "excel", "spreadsheet*"), ("sheets_search", "sheets_read", "sheets_create", "sheets_append", "sheets_update", "excel_search", "excel_read")),
    (("drive", "google docs", "tai lieu", "document*"),
     ("drive_search", "drive_read", "drive_create", "docs_search", "docs_read", "knowledge_ingest", "artifact_save")),
    (("don hang", "order*", "shopify", "woocommerce", "san pham", "product*"),
     ("shopify_products", "shopify_orders", "woocommerce_orders", "social_inbox_read")),
    (("file", "tep", "thu muc", "folder"), ("workspace_list", "workspace_read", "workspace_write", "grep_workspace")),
    (("anh", "hinh anh", "hinh", "image*", "logo", "banner", "poster"), ("image_gen", "vision_describe")),
    (("trang web", "website", "trinh duyet", "browser", "http*", "url", "link"),
     ("browser_navigate", "browser_snapshot", "browser_click", "browser_type", "browser_vision")),
    (("code", "python", "script", "lap trinh", "chay lenh", "shell"),
     ("code_exec", "execute_code", "shell_exec", "workspace_read", "workspace_write")),
    (("tinh", "cong", "phan tram", "calculat*", "%", "bao nhieu tien"), ("calculator",)),
    (("hom nay", "bay gio", "ngay may", "today", "now"), ("datetime_now",)),
    (("nhac", "moi ngay", "moi sang", "hang tuan", "quy trinh", "routine*", "schedule*"), ("workflow_manage", "jobs_list")),
    (("du an", "project*"), ("project_create", "project_list", "task_update")),
    (("van phong", "khong gian", "trang quan ly", "trang theo doi", "so khach", "ton kho", "office"), ("space_list", "space_read", "space_write")),
    (("viec", "task*"), ("task_create", "task_list", "task_update")),
    (("khach hang", "crm", "lead*", "co hoi ban hang", "deal*", "contact*", "danh ba"),
     ("hubspot_contacts", "hubspot_create", "hubspot_update", "pipedrive_deals", "pipedrive_contacts", "pipedrive_create_contact",
      "pipedrive_create_deal", "salesforce_contacts")),
    (("giao viec", "bang cong viec", "tien do", "deadline", "han chot"),
     ("asana_tasks", "asana_projects", "asana_create", "clickup_tasks", "clickup_lists", "clickup_create", "trello_boards", "trello_lists",
      "trello_create")),
    (("luot truy cap", "truy cap web", "traffic", "analytics", "ga4", "luong khach", "khach vao web"), ("ga4_report", "ga4_properties")),
    (("tu khoa", "seo", "search console", "thu hang", "len top"), ("search_console_report", "search_console_sites")),
    (("google form*", "bieu mau", "khao sat", "form dang ky"), ("forms_responses",)),
    (("danh ba", "so dien thoai cua", "google contacts"), ("contacts_search", "contacts_create")),
    (("ky nang", "skill*"), ("skill_list", "skill_get", "skill_save", "skill_hub_list", "skill_hub_install")),
    (("nghien cuu", "doi thu", "research", "competitor*", "so sanh"), ("web_search", "web_fetch", "parallel_delegate")),
    (("dich vu", "tho sua", "gia su", "giup viec", "bao mau", "thue nguoi", "tim nguoi", "babysitter", "plumber", "cleaner", "repair*"),
     ("service_search",)),
    (("giong noi", "doc thanh tieng", "voice", "audio"), ("text_to_speech",)),
    (("nho giup", "ghi nho", "remember"), ("profile_get", "profile_set", "memory_query")),
)
_PRODUCTS = {
    "slack": "slack_", "teams": "teams_", "notion": "notion_", "linear": "linear_", "asana": "asana_",
    "hubspot": "hubspot_", "salesforce": "salesforce_", "trello": "trello_", "shopify": "shopify_",
    "woocommerce": "woocommerce_", "telegram": "telegram_", "stripe": "stripe_", "discord": "discord_",
    "clickup": "clickup_", "pipedrive": "pipedrive_", "airtable": "airtable_", "whatsapp": "whatsapp_",
    "sharepoint": "sharepoint_", "onedrive": "onedrive_", "gmail": "gmail_", "outlook": "outlook_",
}


# An amount of money, in folded text: 500k, 2 trieu 3, 1.200.000d, 4.500.000, 4500000.
_AMOUNT = r"(?<![\w.,])(?:\d+(?:[.,]\d+)*\s*(?:k|nghin|ngan|trieu|tr|cu|ty|ti|d|dong|vnd)(?:\d+)?|\d{1,3}(?:[.,]\d{3})*[.,]000|\d{1,3}(?:[.,]\d{3}){2,}|[1-9]\d{1,8}000)(?!\w)"
_MONEY = re.compile(_AMOUNT)
# Read with tone marks: without them "sổ" (book) and "số" (number) are the same word.
_WROTE = re.compile(
    r"\b(?:đã|vừa)\s+(?:\w+\s+){0,2}?(?:ghi|lưu|cập nhật|nhập|thêm)\b(?:[^.!?\n]|\.(?=\d)){0,90}(?:\bsổ\b|\bkhoản (?:thu|chi|rút|tiền))"
    r"|\b(?:recorded|added|logged|saved)\b[^.!?\n]{0,80}\b(?:cash )?book\b"
)

# Folded text of the person: money that moved, such as "thu 4.500.000" or "tra luong tho 600 nghin".
_MOVED = re.compile(rf"(?<!\w)(?:thu|chi|ban|tra|mua|nhap|rut|nop|nhan|dong|coc|paid|spent|received|bought)(?:\s+(?!gia\b)[^\W\d]+){{0,4}}\s+{_AMOUNT}")
_NOTED = re.compile(r"\b(?:đã|vừa)\s+(?:\w+\s+){0,2}?(?:ghi(?! nhớ)|lưu|cập nhật|nhập)\b|\b(?:recorded|logged|saved)\b")


def said_day(message: str, today: str) -> str:
    """The day before today that the message is about, when it names just one: hôm qua or hôm kia. Models sometimes leave it out."""
    text = fold(message)
    back = {2 if "kia" in word else 1 for word in re.findall(r"\b(?:(?:hom|toi|sang|chieu|trua) qua|hom kia|yesterday)\b", text)}
    if len(back) != 1 or re.search(r"\b(?:(?:hom|sang|trua|chieu|toi) nay|today|vua|ngay \d+)\b", text):
        return ""
    return (date.fromisoformat(today) - timedelta(days=back.pop())).isoformat()


def nearest_year(message: str, today: str, value: Any) -> Any:
    """Dates in value that the person gave as day and month only, moved to the year that lies nearest to today."""
    if isinstance(value, dict):
        return {key: nearest_year(message, today, item) for key, item in value.items()}
    if isinstance(value, list):
        return [nearest_year(message, today, item) for item in value]
    if not isinstance(value, str):
        return value
    named = {
        (int(month), int(day))
        for day, month in re.findall(r"(?<![\d/.-])(\d{1,2})(?:[/-]| thang )(\d{1,2})(?![\d/-]| nam \d)", fold(message))
    }
    now = date.fromisoformat(today)

    def _move(match: re.Match[str]) -> str:
        month, day = int(match[2]), int(match[3])
        if (month, day) not in named:
            return match[0]
        near = []
        for year in (now.year - 1, now.year, now.year + 1):
            try:
                near.append(date(year, month, day))
            except ValueError:  # 29 February
                return match[0]
        return min(near, key=lambda item: abs(item - now)).isoformat()

    return re.sub(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", _move, value)


def has_money(message: str) -> bool:
    return bool(_MONEY.search(fold(message)))


def claims_cash_entry(answer: str) -> bool:
    """True when the answer says that an amount was written in the book of the business."""
    return bool(_WROTE.search(unicodedata.normalize("NFC", answer).lower()))


def may_claim_cash_entry(asked: str, answer: str) -> bool:
    """The person told of money that moved, and the answer says that it was noted without naming the book."""
    text = unicodedata.normalize("NFC", answer).lower()
    return bool(_MOVED.search(fold(asked)) and _NOTED.search(text) and has_money(answer))


# Read with tone marks. A new row on a page, or a change to one.
_ROW = re.compile(r"\b(?:đã|vừa)\s+(?:\w+\s+){0,2}?(?:thêm|lưu|ghi|cập nhật|sửa|xóa|xoá|đổi|chuyển)\b|\b(?:added|saved|updated|removed)\b")


def claims_row(answer: str) -> bool:
    return bool(_ROW.search(unicodedata.normalize("NFC", answer).lower()))


def _hit(text: str, word: str) -> bool:
    if word == "%":
        return "%" in text
    if word.endswith("*"):
        return re.search(rf"(?<!\w){re.escape(word[:-1])}", text) is not None
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def _search(specs: list[dict[str, Any]], query: str) -> list[str]:
    words = [word for word in re.findall(r"\w+", fold(query)) if len(word) > 2]
    ranked: list[tuple[int, str]] = []
    for spec in specs:
        name = str(spec["name"])
        name_text = fold(name.replace("_", " "))
        detail = fold(str(spec.get("description") or ""))
        score = sum(3 if word in name_text else 1 if word in detail else 0 for word in words)
        if score:
            ranked.append((-score, name))
    ranked.sort()
    return [name for _score, name in ranked]


def _offline(specs: list[dict[str, Any]], connected: set[str] | None) -> set[str]:
    """Names of app tools whose account is not connected. None means the state is unknown."""
    if connected is None:
        return set()
    from .universal_connect.runtime import TOOL_ACTIONS

    return {str(spec["name"]) for spec in specs if spec["name"] in TOOL_ACTIONS and spec["name"] not in connected}


def select_tools(
    specs: list[dict[str, Any]],
    message: str,
    *,
    allowed: set[str] | None = None,
    blocked: set[str] | None = None,
    keep: list[str] | None = None,
    wanted: list[str] | None = None,
    connected: set[str] | None = None,
    limit: int = MAX_TOOLS,
) -> list[dict[str, Any]]:
    """Return tool specs for this message, best match first, plus find_tools when some were left out."""
    usable = [
        spec
        for spec in specs
        if (allowed is None or spec["name"] in allowed) and spec["name"] not in (blocked or set())
    ]
    if len(usable) <= limit:
        return usable
    by_name = {str(spec["name"]): spec for spec in usable}
    text = fold(message)
    chosen: list[str] = [name for name in (keep or [])]
    offline = _offline(usable, connected)
    chosen.extend(name for name in (wanted or []) if name not in offline)
    # A product the person names stays in, so that the answer can offer to connect it.
    for product, prefix in _PRODUCTS.items():
        if _hit(text, product):
            chosen.extend(name for name in by_name if name.startswith(prefix))
    if _MONEY.search(text):
        chosen.extend(("cash_entry_add", "cash_book_read"))
    for words, names in _GROUPS:
        if any(_hit(text, word) for word in words):
            chosen.extend(name for name in names if name not in offline)
    chosen.extend(name for name in _search([s for s in usable if str(s["name"]).startswith(("mcp_", "computer_tool_"))], message)[:4])
    room = limit - 1
    picked = [name for name in dict.fromkeys(chosen) if name in by_name][: room - 4]
    picked = [name for name in dict.fromkeys([*picked, *_CORE]) if name in by_name][:room]
    return [by_name[name] for name in picked] + [FIND_TOOL]


def find_tools(
    specs: list[dict[str, Any]],
    query: str,
    *,
    allowed: set[str] | None = None,
    blocked: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Tools that match the query, limited to the ones this agent may use."""
    usable = [
        spec
        for spec in specs
        if (allowed is None or spec["name"] in allowed) and spec["name"] not in (blocked or set())
    ]
    by_name = {str(spec["name"]): spec for spec in usable}
    names = [name for words, group in _GROUPS if any(_hit(fold(query), word) for word in words) for name in group]
    names = [name for name in dict.fromkeys([*_search(usable, query), *names]) if name in by_name]
    return [by_name[name] for name in names[:8]]
