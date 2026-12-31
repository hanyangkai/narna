"""Find who provides a service, with the price they publish themselves.

Every price is copied from the provider's page, a search result, or a listing on NARNA. Nothing is
estimated: a provider that shows no price is returned without one.
"""

from __future__ import annotations

import concurrent.futures
import difflib
import html
import json
import re
import time
import urllib.request
from typing import Any, Callable
from urllib.parse import urlparse

from .form_fill import page_has_form
from .knowledge_urls import _public_host
from .text_fold import fold

MAX_PROVIDERS = 6
_READ_SEC = 9.0
_PAGE_BYTES = 600_000

_UNITS = {"k": 1e3, "nghin": 1e3, "ngan": 1e3, "tr": 1e6, "trieu": 1e6, "ty": 1e9, "ti": 1e9}
_NUM = r"\d{1,3}(?:[.,\u00a0\u202f ]\d{3})+|\d+(?:[.,]\d{1,2})?"
_SCALE = r"k|nghìn|ngàn|triệu|tr|tỷ|tỉ"
_COIN = r"vnđ|vnd|đồng|đ|₫"
_AMOUNT = re.compile(
    rf"(?<![\d.,+])(?P<low>{_NUM})\s*(?P<lowunit>{_SCALE})?\s*(?P<lowcoin>{_COIN})?"
    rf"(?:\s*(?:-|–|—|~|đến|tới|to)\s*(?P<high>{_NUM})\s*(?P<highunit>{_SCALE})?\s*(?P<highcoin>{_COIN})?)?(?![\w])",
    re.I,
)
_PHONE = re.compile(r"(?<!\d)(?:(?:\+84|0)(?:[ .\-]?\d){9}|1[89]00(?:[ .]?\d){4,6})(?!\d)")

# Numbers a person can call. Tax codes have ten digits too, but do not start like a phone number.
_CALLABLE = re.compile(r"(?:\+84|0)(?:3[2-9]|5[25689]|7[06-9]|8[1-9]|9\d|2\d{2})\d{7}|1[89]00\d{4,6}")
_TAX_CODE = re.compile(r"(?i)(?:mst|mã số thuế|mã số doanh nghiệp|mã số dn|đkkd|gpkd|tax (?:code|id))[^\d\n]{0,40}[\d][\d\-]*")
_LANDLINE = r"(?<!\d)02\d{1,2}(?:[ .\-]?\d){7,8}(?!\d)"

# Newspapers report on a service, and social pages may not be read by a program. Neither is a provider's own page.
_NOT_PROVIDERS = (
    "facebook.com", "fb.com", "instagram.com", "tiktok.com", "youtube.com", "threads.net", "threads.com", "x.com", "twitter.com",
    "linkedin.com", "wikipedia.org", "gov.vn", "tuoitre.vn", "thanhnien.vn", "vnexpress.net", "dantri.com.vn", "nhandan.vn",
    "vietnamnet.vn", "znews.vn", "zingnews.vn", "laodong.vn", "nld.com.vn", "vov.vn", "vtv.vn", "vtcnews.vn", "24h.com.vn",
    "kenh14.vn", "soha.vn", "cafef.vn", "cafebiz.vn", "baomoi.com", "tienphong.vn", "plo.vn", "vietnamplus.vn", "eva.vn",
    "suckhoedoisong.vn", "giadinh.net.vn", "congan.com.vn", "cand.com.vn", "anninhthudo.vn", "hanoimoi.vn", "sggp.org.vn", "lsvn.vn", "vietstock.vn",
    "doisongphapluat.com", "doisongphapluat.com.vn", "giaoduc.net.vn", "giaoducthoidai.vn", "phunuonline.com.vn", "phunuvietnam.vn", "vnmedia.vn",
    "danviet.vn", "vietgiaitri.com", "saostar.vn", "vietbao.vn", "baophapluat.vn", "phapluatplus.vn", "nguoiduatin.vn", "afamily.vn",
    "tapchigiaoduc.edu.vn", "vtc.vn", "qdnd.vn", "baotintuc.vn",
)
# A report about a crime or an accident, wherever it is published.
_NEWS_TITLE = re.compile(r"\b(?:tu vong|khoi to|bat giu|bat tam giam|xet xu|phat tu|bao hanh|cong an|canh sat|vu (?:be|an|viec))\b")
# "Cô Hương (62 tuổi) paid 18.500.000" is what one customer paid, not a price list.
_CUSTOMER_STORY = re.compile(r"\b(?:(?<!iếng )[Aa]nh|[Cc]hị|[Cc]ô|[Cc]hú|[Bb]ác|[Ôô]ng|[Bb]à) (?!Rịa|Nà|Triệu|Điểm|Hom|Chiểu|Đen|Ích|Văn)[A-ZĐÀ-Ỹ][a-zà-ỹ]+|\b\d{1,2}/\d{1,2}/20\d\d\b|\b[Ss]o với (?:báo giá|đơn vị|bên|chỗ|nơi)\b")
_CURRENCY = re.compile(r"(?i)\((?:[^()]*\W)?(?:vnđ|vnd|đồng|đ)\b[^()]*\)")
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,10}(?![\w-])", re.ASCII)
_NOT_A_CONTACT = re.compile(r"(?i)no-?reply|example\.|sentry|wixpress|\.(?:png|jpe?g|gif|svg|webp|css|js)$|@(?:domain|email|yourdomain|addresshere|yoursite|website)\.|^(?:enter)?your|^(?:name|user|username|abc|xyz|test)@")
_FILLER = set(
    "tim can thue kiem goi dat giup anh chi em minh cho toi nguoi dich vu o tai khu vuc gia bao nhieu bang re tot uy tin "
    "va voi co la mot vai may nhe a the nao find need hire looking for a an the in near how much price".split()
)

_JOB = (
    r"tho|dich vu|gia su|bao mau|giup viec|ve sinh|luat su|ke toan|tai xe|lai xe|thong cong|chuyen nha|"
    r"nguoi (?:trong|giu|cham|giup|lam|sua|day|don|lai|chup|quay|nau|khuan|lap|son|thiet ke|dich)|"
    r"nha si|phien dich|taxi tai|xe tai|cuu ho"
)
_ASK = re.compile(rf"\b(?:tim|can|thue|kiem|goi|dat lich)\b[^.!?\n]{{0,28}}?\b(?:{_JOB})\b")
# Places people visit. A shop owner writes about them too, so these count only with an area.
_VENUE = re.compile(
    r"\b(?:tim|can|thue|kiem|dat (?:lich|ban|phong|cho|hen))\b[^.!?\n]{0,28}?\b(?:nha khoa|phong kham|spa|salon|cat toc|lam toc|goi dau|lam mong|"
    r"nail|massage|trang diem|chup (?:anh|hinh)|studio|sua xe|rua xe|sua (?:nha|dien|ong)|nha hang|khach san|homestay|san bong|thu y)\b"
)
_ASK_PRICE = re.compile(rf"\b(?:{_JOB})\b[^.!?\n]{{0,60}}\b(?:gia bao nhieu|bao nhieu tien|gia the nao|het bao nhieu)\b")
_ASK_EN = re.compile(
    r"\b(?:find|need|hire|looking for|book)\b[^.!?\n]{0,30}\b(?:plumber|cleaner|babysitter|nanny|electrician|tutor|handyman|"
    r"photographer|mechanic|driver|mover|locksmith|gardener|repair(?:man)?|technician|lawyer|accountant|translator)\b"
)
_OTHER_WORK = re.compile(
    r"\bviec (?:can )?lam\b|\b(?:tao|lap|them)\b[^.!?\n]{0,20}\b(?:trang|bang|danh sach|viec|app|ung dung)\b|"
    r"\b(?:tuyen|viet|soan|dang bai|bai dang|bai viet|kich ban|ke hoach|quang cao|hop dong|slide|dich vu khach hang|tim khach|"
    r"kiem khach|khach (?:cho|den|moi)|dich vu cua (?:anh|chi|em|minh|toi|shop)|write|draft|job post)\b"
)

_listings: Callable[[str, str], list[dict[str, Any]]] | None = None


def set_listings(source: Callable[[str, str], list[dict[str, Any]]] | None) -> None:
    """Give the finder the services that providers listed on NARNA themselves."""
    global _listings
    _listings = source


def service_request(message: str) -> dict[str, str] | None:
    """The service and place asked for, or None when the message is about something else."""
    raw = " ".join(str(message or "").split())
    text = fold(raw)
    if not text or len(text) > 300 or _OTHER_WORK.search(text):
        return None
    # "thơ" (poem) and "thợ" (tradesperson) are the same word without tone marks.
    if re.search(r"\btho\b", text) and re.search(r"\bthơ\b", raw.lower()):
        return None
    place = re.search(r"(?i)(?:^|[\s,])(?:ở|tại|khu vực|in|near)\s+(.+?)(?=[,.?!;]|\s(?:giá|tìm|kèm|với|cho|có|bao nhiêu|how|for)\b|$)", raw)
    if not (_ASK.search(text) or _ASK_PRICE.search(text) or _ASK_EN.search(text) or (place and _VENUE.search(text))):
        return None
    area = place[1].strip() if place else ""
    service = raw.replace(place[0], " ") if place else raw
    service = re.sub(r"(?i)[,.?!;]|\b(?:giá (?:cả )?(?:là )?(?:bao nhiêu|thế nào)|(?:hết )?bao nhiêu tiền|kèm giá|có giá|how much)\b", " ", service)
    service = re.sub(r"(?i)\b(?:tìm|cần|thuê|kiếm|gọi) (?:giúp |cho )*(?:anh|chị|em|mình|tôi)?\b(?: vài (?:chỗ|nơi|bên|người))?", " ", service)
    service = re.sub(r"(?i)^\s*(?:anh|chị|em|mình|tôi)\b|\b(?:giúp|nhé|với|ạ|vài (?:chỗ|nơi|bên|người))\b", " ", service)
    service = " ".join(service.split())[:120]
    return {"service": service or raw[:120], "area": area[:80]}


def _value(number: str, unit: str | None) -> float:
    grouped = re.fullmatch(r"\d{1,3}(?:[.,\u00a0\u202f ]\d{3})+", number)
    plain = float(re.sub(r"\D", "", number)) if grouped else float(number.replace(",", "."))
    return plain * _UNITS.get(fold(unit or ""), 1)


def amounts(text: str, *, bare: bool = False) -> set[int]:
    """Money amounts in the text, in VND. With bare, 250.000 counts without a currency too."""
    found: set[int] = set()
    for match in _AMOUNT.finditer(_PHONE.sub("#", str(text or ""))):
        unit = match["highunit"] or match["lowunit"]
        money = bool(unit or match["lowcoin"] or match["highcoin"])
        grouped = any(re.search(r"\D\d{3}$", match[key] or "") for key in ("low", "high"))
        if not money and not (bare and grouped):
            continue
        for number, own in ((match["low"], match["lowunit"]), (match["high"], match["highunit"])):
            if not number or re.match(r"0\d", number):
                continue
            big = re.search(r"\D\d{3}$", number)
            value = _value(number, own or (None if big else unit))
            if 1000 <= value < 1e11:
                found.add(int(round(value)))
    return found


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"\w+", fold(text)) if len(word) > 1 and word not in _FILLER}


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, D102
        parsed = urlparse(newurl)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("redirect to an unsupported address")
        _public_host(parsed.hostname)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_page(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("url must be http or https")
    _public_host(parsed.hostname)
    request = urllib.request.Request(url, headers={"User-Agent": "narna-agent/0.2 (+https://narna.org)", "Accept": "text/html"})
    with urllib.request.build_opener(_SafeRedirect).open(request, timeout=6) as response:
        if "html" not in str(response.headers.get("Content-Type") or "html"):
            return ""
        return response.read(_PAGE_BYTES).decode("utf-8", errors="replace")


def _table_lines(table: re.Match[str]) -> str:
    """One line per row, each cell with its column heading, so that a price keeps what it is for."""
    rows = []
    for row in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", table[0]):
        cells = re.findall(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>", row)
        rows.append([" ".join(html.unescape(re.sub(r"(?s)<[^>]+>", " ", cell)).split()) for cell in cells])
    rows = [row for row in rows if any(row)]
    if any(len(" ".join(row)) > 600 for row in rows):
        return table[0]  # a table used for page layout
    head = rows[0] if len(rows) > 1 and len(rows[0]) > 2 and all(rows[0]) and not amounts(" ".join(rows[0])) else []
    lines = []
    for row in rows[1:] if head else rows:
        if head and len(row) == len(head):
            lines.append(f"{row[0]}: " + "; ".join(f"{name} {cell}" for name, cell in zip(head[1:], row[1:]) if cell))
        else:
            lines.append(": ".join([row[0], "; ".join(filter(None, row[1:]))]) if len(row) > 1 else row[0])
    return "<br>" + "<br>".join(html.escape(line) for line in lines) + "<br>"


def _lines(page: str) -> list[str]:
    text = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", page)
    text = re.sub(r"(?is)<table\b(?:(?!<table\b).)*?</table>", _table_lines, text)
    text = re.sub(r"(?i)</?(?:p|div|li|ul|ol|tr|td|th|table|h[1-6]|br|section|article|header|footer|option)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", text))
    return [line for line in (" ".join(row.split()) for row in text.splitlines()) if line]


def _price_lines(lines: list[str], wanted: set[str]) -> list[str]:
    """Lines with a list price, closest to the request first. A table cell that is only a price keeps the cell before it."""
    ranked: list[tuple[int, int, str]] = []
    for index, line in enumerate(lines):
        match = _AMOUNT.search(line)
        # A heading such as "Giá (VNĐ)" gives the currency for bare numbers in the same row.
        if not match or not amounts(line, bare=_CURRENCY.search(line) is not None) or re.search(r"tuyen dung|thu nhap|muc luong", fold(line)) or _CUSTOMER_STORY.search(line):
            continue
        if len(line) < 32 and index and not amounts(lines[index - 1]):
            line = f"{lines[index - 1][-110:]}: {line}"
        if len(line) > 240:
            spot = next((m.start() for m in _AMOUNT.finditer(line) if amounts(m[0])), match.start())
            line = line[max(0, spot - 110):spot + 130].strip()
        ranked.append((-len(wanted & _words(line)), index, line))
    ranked.sort()
    return list(dict.fromkeys(line for _score, _index, line in ranked))[:5]


def _phones(text: str) -> list[str]:
    text = _TAX_CODE.sub(" ", text)
    found = [match for match in re.findall(f"{_LANDLINE}|{_PHONE.pattern}", text) if _CALLABLE.fullmatch(re.sub(r"[ .\-]", "", match))]
    return list({re.sub(r"\D", "", match): match.strip() for match in reversed(found)}.values())[::-1][:2]


def _provider(hit: dict[str, str], page: str, service: str, area: str) -> dict[str, Any]:
    wanted = _words(service)
    lines = _lines(page)
    body = "\n".join(lines) or hit["snippet"]
    site = re.search(r"(?is)<meta[^>]+property=[\"']og:site_name[\"'][^>]+content=[\"']([^\"']{2,80})", page)
    prices = _price_lines(lines, wanted) or _price_lines(re.split(r"(?<=[.!?;|])\s+", hit["snippet"]), wanted)
    host = (urlparse(hit["url"]).hostname or "").removeprefix("www.")
    row: dict[str, Any] = {
        "name": re.sub(r"^https?://", "", html.unescape(site[1]).strip()) if site else host,
        "page": hit["title"],
        "url": hit["url"],
        "prices": prices,
        "phones": _phones(body),
        "emails": [mail for mail in dict.fromkeys(match.lower() for match in _EMAIL.findall(re.sub(r"\\u00[0-9a-f]{2}", " ", html.unescape(page)) or body)) if not _NOT_A_CONTACT.search(mail)][:1],
        "about": hit["snippet"][:240],
        "form": page_has_form(page),
        "from": "web",
    }
    if area:
        # "quận 7 TPHCM" counts when the page says "Quận 7, TP.HCM".
        near = re.sub(r"[\s,]*\b(?:tp|thanh pho)?[ .]*(?:hcm|ho chi minh|sai gon)\b.*$", "", fold(area)) or fold(area)
        text = fold(f"{hit['title']} {body}")
        row["mentionsArea"] = re.search(rf"(?<!\w){re.escape(near)}(?!\w)", text) is not None or fold(area) in text
    if re.match(r"(?i)\s*(?:top|\d+\+?|những|các)\s", hit["title"]):
        row["note"] = "This page may be a list of providers, not one provider."
    row["_score"] = len(wanted & _words(f"{hit['title']} {hit['snippet']}")) + (2 if prices else 0) + (1 if row.get("mentionsArea") else 0)
    return row


def find_services(service: str, area: str = "") -> dict[str, Any]:
    from .web_search import search

    service, area = " ".join(str(service or "").split())[:120], " ".join(str(area or "").split())[:80]
    if not service:
        return {"ok": False, "error": "service required"}
    listed: list[dict[str, Any]] = []
    if _listings is not None:
        try:
            listed = _listings(service, area)
        except Exception:  # noqa: BLE001 - the web may still answer
            listed = []
    base = f"{service} {area}".strip()
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=8)
    try:
        found = list(pool.map(search, [f"dịch vụ {base} bảng giá", f"{base} liên hệ đặt lịch"]))
        hits: dict[str, dict[str, str]] = {}
        for result in found:
            for hit in result.get("hits") or []:
                host = (urlparse(hit["url"]).hostname or "").removeprefix("www.")
                if host and not _NEWS_TITLE.search(fold(hit["title"])) and not any(host == site or host.endswith(f".{site}") for site in _NOT_PROVIDERS):
                    hits.setdefault(host, hit)
        rows = list(hits.values())[:8]
        reads = {pool.submit(_read_page, hit["url"]): hit for hit in rows}
        pages: dict[str, str] = {}
        ends = time.monotonic() + _READ_SEC
        try:
            for done in concurrent.futures.as_completed(reads, timeout=max(0.1, ends - time.monotonic())):
                try:
                    pages[reads[done]["url"]] = done.result()
                except Exception:  # noqa: BLE001 - the search result still names the provider
                    continue
        except concurrent.futures.TimeoutError:
            pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    providers = [_provider(hit, pages.get(hit["url"], ""), service, area) for hit in rows]
    providers.sort(key=lambda row: -row["_score"])
    providers = [{key: value for key, value in row.items() if key != "_score"} for row in [*listed, *providers][:MAX_PROVIDERS]]
    if not providers:
        return {"ok": False, "code": "no_results", "service": service, "area": area, "providers": [],
                "error": "No provider was found. Say so, and do not give a price from memory."}
    return {"ok": True, "service": service, "area": area, "providers": providers}


RULES = (
    "How to answer this service request, all of it in the person's language, table headings too: a table with at most 5 rows and the columns provider (as a link to its url), "
    "price as written, area, and contact. Keep only rows that really provide the service asked for. Leave out list articles, "
    "job ads, and pages about something else, and say so plainly if nothing fits. Copy each price from that provider's own "
    "'prices', with its unit. Give one or two prices per provider, the ones closest to the request, each with what it is for. Copy each url and "
    "phone exactly. Where there is no phone, write a dash. Where there is no price, write that no price is published. Never estimate, average, convert, or add up "
    "prices, and give no market price of your own. A row with from=narna was listed by the provider on NARNA and is not verified: say so. "
    "If mentionsArea is false, say that the area must be confirmed. Prices can be old, so tell the person to confirm before booking. "
    "Do not write a message for the providers yourself. "
    "For care of children, the sick, or the elderly, add one line on checking identity and references. "
    "Under your answer the person gets a form for asking these providers for a quote, so do not offer to call, book, or pay."
)


def price_problems(answer: str, findings: list[dict[str, Any]], known: str) -> list[str]:
    """Prices in the answer that no source shows, or that stand beside the wrong provider."""
    allowed = amounts(known, bare=True)
    by_url: dict[str, set[int]] = {}
    for result in findings:
        for row in result.get("providers") or []:
            shown = amounts("\n".join([*(row.get("prices") or []), str(row.get("about") or "")]), bare=True)
            by_url[str(row.get("url") or "")] = by_url.get(str(row.get("url") or ""), set()) | shown
            allowed |= shown
    problems = []
    for line in str(answer or "").splitlines():
        given = amounts(re.sub(r"https?://\S+", " ", line), bare=True)
        beside = [prices for url, prices in by_url.items() if url and re.search(re.escape(url) + r"(?![\w/-])", line)]
        fits = set().union(*beside) | amounts(known, bare=True) if beside else allowed
        problems += [f"{value:,}".replace(",", ".") for value in sorted(given - fits)]
    return list(dict.fromkeys(problems))


def repair_links(answer: str, findings: list[dict[str, Any]], known: str = "") -> str:
    """Put back the exact address where the model changed a provider's link, and drop a link that no source has."""
    real = {fold(str(row["url"])): str(row["url"]) for result in findings for row in result.get("providers") or [] if row.get("url")}
    if not real:
        return answer

    def exact(url: str) -> str:
        if url in real.values() or url in known:
            return url
        near = difflib.get_close_matches(fold(url), real, n=1, cutoff=0.9)
        return real[near[0]] if near else ""

    def link(match: re.Match[str]) -> str:
        url = exact(match["url"])
        return f"[{match['name']}]({url})" if url else match["name"]

    text = re.sub(r"\[(?P<name>[^\]\n]+)\]\((?P<url>https?://[^\s)]+)\)", link, str(answer or ""))
    return re.sub(r"(?<!\()https?://[^\s)\]>|\"*]+", lambda match: exact(match[0].rstrip(".,;")) or match[0], text)


_HEADINGS = {
    "provider": "Nhà cung cấp", "price": "Giá", "published price": "Giá", "price as written": "Giá", "area": "Khu vực", "contact": "Liên hệ", "service": "Dịch vụ",
}


def vietnamese_headings(answer: str) -> str:
    """The table headings in Vietnamese, where the model copied the English names from its instructions."""
    lines = str(answer or "").splitlines()
    for index, line in enumerate(lines[:-1]):
        if re.fullmatch(r"\s*\|[\s:|-]+\|\s*", lines[index + 1]) and line.strip().startswith("|"):
            lines[index] = "|".join(f" {_HEADINGS.get(cell.strip().lower(), cell.strip())} " if cell.strip() else cell for cell in line.split("|"))
    return "\n".join(lines)


def quote_options(result: dict[str, Any], answer: str = "") -> dict[str, Any] | None:
    """The providers a person can ask for a quote: those with a phone number or an email address.

    The ones in the answer, because the model leaves out pages about something else. If none of those
    has a contact, the others that mention the area.
    """
    reachable = [row for row in result.get("providers") or [] if row.get("phones") or row.get("emails")]
    chosen = [row for row in reachable if not answer or (row.get("url") and str(row["url"]) in answer) or (not row.get("url") and str(row.get("name")) in answer)]
    others = [row for row in reachable if row.get("mentionsArea", True)]
    rows = [
        {
            "name": str(row.get("name") or "")[:120], "url": str(row.get("url") or ""), "price": str((row.get("prices") or [""])[0])[:240],
            "phone": str((row.get("phones") or [""])[0]), "email": str((row.get("emails") or [""])[0]), "form": bool(row.get("form")),
        }
        for row in chosen or others
    ]
    return {"service": result.get("service") or "", "area": result.get("area") or "", "providers": rows[:5]} if rows else None


def quote_message(service: str, area: str, details: str = "") -> str:
    """The message that asks for a price. Providers here work in Vietnam, so it is in Vietnamese."""
    place = f" ở {area}" if area else ""
    more = f" {details.rstrip('.!? ')}." if details.strip() else ""
    return (
        f"Chào anh/chị, mình cần tìm {service}{place}.{more} "
        "Anh/chị báo giúp mình giá, các khoản có thể phát sinh và lịch còn trống nhé. Cảm ơn anh/chị."
    )


def plain_answer(result: dict[str, Any], *, vietnamese: bool = True) -> str:
    """The findings as a table made by code, for when the model cannot keep to the published prices."""
    def cell(text: Any) -> str:
        return " ".join(str(text or "").split()).replace("|", "/")

    head = ("Nơi cung cấp", "Giá ghi trên trang", "Liên hệ") if vietnamese else ("Provider", "Published price", "Contact")
    none = "Chưa công khai giá" if vietnamese else "No price published"
    unverified = " (đăng trên NARNA, chưa xác minh)" if vietnamese else " (listed on NARNA, not verified)"
    lines = [f"| {' | '.join(head)} |", "|---|---|---|"]
    for row in (result.get("providers") or [])[:5]:
        name = cell(row.get("name")).replace("[", "(").replace("]", ")")
        name = f"[{name}]({row['url']})" if row.get("url") else name
        name += unverified if row.get("from") == "narna" else ""
        lines.append(f"| {name} | {cell('; '.join((row.get('prices') or [])[:2])) or none} | {cell(', '.join(row.get('phones') or [])) or '-'} |")
    note = "Giá có thể đã cũ, anh/chị hỏi lại trước khi đặt nhé." if vietnamese else "Prices may be old. Confirm before you book."
    return "\n".join([*lines, "", note])


def results_text(result: dict[str, Any]) -> str:
    return json.dumps([{key: value for key, value in row.items() if key != "form"} for row in result.get("providers") or []], ensure_ascii=False)
