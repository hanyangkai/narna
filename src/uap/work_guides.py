"""How to do the jobs shop owners and founders ask for most.

Each guide is a short working method. Only the ones that fit the message go to the model, so any model
gets the method without paying for all of them on every turn.
"""

from __future__ import annotations

import re

from .text_fold import fold

MAX_GUIDES = 2

_SPACE = (
    "Page inside NARNA: the person wants a place of their own to open, use and manage here (an office, tasks, stock, customers, money, or anything else). "
    "Return one complete HTML file in a single html code block, from <!doctype html> to </html>, with its CSS and JavaScript inside and no pictures from other sites. "
    'In the head put a <title> with the name of the page, <meta name="viewport" content="width=device-width, initial-scale=1">, '
    '<meta name="narna-space" content="🗄️"> with one emoji that fits (write content="new 🗄️" when a page is already open or was made in this chat and this is a different one), '
    'and <meta name="narna-data" content="viec:team, lich:team"> with the lists it keeps, each written as its name in plain letters, a colon, and one of the words team, private or shared. Never put a title or column names after the colon. team is seen only inside NARNA. private is what visitors send in when the person later shares the page by link. '
    "shared is open to everyone with that link. "
    "Rows: await narna.data.list('viec') gives the newest first, each {id, data, at}; await narna.data.add('viec', {'Tên việc': name, 'Hạn': '2026-01-31'}); "
    "await narna.data.update('viec', id, {'Xong': true}) changes only the fields it names; await narna.data.remove('viec', id). Keep everything there and nothing in localStorage. "
    "Set narna.onchange = load, so that the page draws again after you change rows from the chat. "
    "The real work of the business, to read only: await narna.read('tasks') ({title, status, due, assignee}), 'approvals' ({title}), 'schedules' ({title, next}), 'goals' ({title, target, status}), "
    "'sales' ({available, orders, revenue, currency, days}), 'orders' ({customer, phone, total, status, at}), 'quotes' ({code, customer, total, owed, status, dueOn}), 'cash' (the cash book this month: {month, entries, moneyIn, moneyOut, left, latest: [{date, kind: 'in' or 'out', amount, group, note}]}, amounts are text ready to show). All but sales and cash are lists. "
    "These already exist in NARNA. When the page shows approvals, orders, sales, quotes, income and expenses, routines or goals, read them this way and never keep a list of its own with a form for them: "
    "the person would type everything twice. Put a button that opens the screen where they are handled, /runs for approvals, named in the words of the person and never by its path. "
    "It fails once the page is shared outside: catch that and show a short line there. "
    "narna.tell('...') puts a request to you in the chat box for the person to send, for buttons such as Giao việc. "
    "narna.go('/runs') opens a NARNA screen: /runs (progress and approvals), /workflows, /money, /social-business, /documents. "
    "Design: a calm working screen that fits 360 px wide and a desktop, white background, system font, the few numbers that matter on top, then the lists, tabs when there is more than one area, "
    "a short form to add, and a way to edit, finish and delete each row. Do not make up rows, names or numbers: an empty list says what to do first. "
    "Put what people typed into the page with textContent. Show a failure in words and keep what was typed. Confirm before deleting. Never ask for passwords, one-time codes, or card numbers. "
    "The page opens by itself next to the chat, so never call it a file or say to open it. "
    "After the code, say in one or two sentences what the page does and one useful thing to ask you to add. Do not explain the code."
)

# Words are compared without tone marks. The first match that fits best comes first.
_GUIDES: tuple[tuple[str, str], ...] = (
    (
        r"(?:lam|tao|viet|dung|xay|mo|lap|build|make|create|set up)(?: \w+){0,6} (?:(?<!thue )van phong(?! pham)|khong gian|workspace|office|trang (?:quan ly|theo doi|lam viec|tong quan)|"
        r"bang dieu khien|control panel|crm|so (?:kho|quy|khach hang|thu chi|cong no)|"
        r"(?:app|ung dung|cong cu|phan mem|page|tool)(?: \w+){0,3} (?:quan ly|theo doi|ghi chep|noi bo|manage|manager|track|tracker))|"
        r"(?:lam|tao|lap|dung|xay|make|create)(?: \w+){0,3} trang (?:danh sach|viec|cong viec|cham cong|giao viec|phan cong|diem danh|lich|ghi|bao cao|kho|don hang|khach hang)",
        _SPACE,
    ),
    (
        r"(?:lam|tao|viet|dung|xay|build|make|create)(?: \w+){0,6} (?:mini app|app|ung dung|cong cu|form|quiz|trac nghiem|tro choi|khao sat|binh chon|game|tool)",
        "Small app for other people to open by a link: return one complete HTML file in a single html code block, from <!doctype html> to </html>, for phones first, with its CSS and JavaScript inside "
        "and no pictures from other sites. It must work as it is: leave out what the person did not give, with no placeholders. "
        "Do not make up staff names, phone numbers, addresses, reviews, or results: use a free text field, or say after the code what is missing. The person shares it as a link with the button under the answer. "
        "Keep what one visitor saves in localStorage, so that it is still there after a reload. "
        "When visitors send something to the owner or to each other (orders, bookings, sign-ups, votes, scores), put "
        '<meta name="narna-data" content="orders:private, votes:shared"> in the head, with only the lists the app needs: private is seen by the sender and the owner, shared by everyone. '
        "Then use await narna.data.add('orders', {'Tên': name}), await narna.data.list('votes') (newest first, each {id, data, at, mine}), and await narna.data.remove('orders', id). "
        "For a picture from a visitor, use a file input with accept image/*, and in a private list only: const ref = await narna.data.photo('orders', file), "
        "put ref in a field of the row, and show it with img.src = await narna.data.photoUrl(ref). "
        "To give the visitor a file, such as a csv or a picture, call await narna.save(blob, 'name.csv'); download links do not work in the shared link. "
        "Only when the person wants visitors to ask an AI: const answer = await narna.ask(question) gives plain text. Show it with textContent under a label that says AI, show a failure in words, and "
        "tell the person to turn it on in Cài đặt, App đã chia sẻ, Kết nối, where they write what the AI may say. "
        "When add fails, say that it was not sent, show the error, and keep what was typed. Never save it on the device instead, because the owner would not get it. "
        "Use the person's language for the field names, because the owner reads them in a table. For an order or a booking use exactly these names where they fit: "
        "Tên, Số điện thoại, Địa chỉ, Sản phẩm (or Dịch vụ), Số lượng, Tổng tiền (a number, in dong); NARNA then turns it into an order for the shop. These calls work only in the shared link: when window.narna is missing, show a line that says to open the app by its link. "
        "Never ask for passwords, one-time codes, or card numbers. After the code, say in one or two sentences what the app does and where the owner sees the data (Cài đặt, App đã chia sẻ, Dữ liệu nhận được). Do not explain the code.",
    ),
    (
        r"phan tich|so lieu|doanh thu|bao cao ban hang|du lieu ban|analy[sz]e|dataset",
        "Data analysis: use the computed totals as they are. Lead with the one finding that matters for the money. "
        "Give a small table with the ranking. Say what drives the result (volume, price, or margin). "
        "End with two or three actions, each tied to a number. Say what the data cannot show.",
    ),
    (
        r"hoa von|loi nhuan|gia ban|dinh gia|gia von|lai bao nhieu|break.?even|pricing",
        "Pricing and profit: list the numbers given, then compute one step per line, each step using the result before it. Give the answer in bold after the last step, never before it. "
        "Round up when counting units to sell, to the next whole number only (41.2 becomes 42). Add one line with the monthly profit or loss at 20 percent fewer units, and show it: units x profit per unit - fixed costs. "
        "Name any cost the person did not mention (platform fee, shipping, returns, spoilage) without making up its size.",
    ),
    (
        r"hop dong|bao gia|thoa thuan|bien ban|quyet dinh|noi quy|contract|quotation|proposal",
        "Business document: write the whole document now, ready to sign or send. Put [......] where a detail is missing "
        "instead of asking first. For a contract in Vietnam include: the parties, scope, price or commission and how it is paid, "
        "each side's duties, term, ending it early, confidentiality, disputes, signatures. "
        "After it, list the blanks to fill in and one or two clauses worth having a lawyer check.",
    ),
    (
        r"slides?|powerpoint|thuyet trinh|pitch|goi von",
        "Slides: one idea per slide, a title that states the point, three to five short lines, a number where one exists. "
        "For raising money cover: the problem, the product, proof of sales, the market, how the money is spent, the ask and what the investor gets. "
        "Leave [số liệu của shop] where the person must add a real number. Never make up sales or market figures, customer quotes, or reviews.",
    ),
    (
        r"nghien cuu|(?<!theo )doi thu|so sanh|thi truong|research|competitor|compare",
        "Research: search the web with short queries, one for each thing compared. Read the best page before quoting a number. "
        "Answer first, then a table with a source link in each row and the date of the source when it is known. "
        "Prefer the official page over blogs. Say plainly what could not be confirmed.",
    ),
    (
        r"ke hoach|lo trinh|bat dau tu dau|khoi nghiep|chien luoc|roadmap|business plan",
        "Plan: start with the goal and the number that shows it worked. Split the money so that the parts add up exactly to the budget. "
        "Give weeks with concrete tasks and what should be finished at the end of each. Test demand before spending on stock or branding. "
        "Name the permits or registrations the business needs, the biggest risk, a stop rule, and the first task for today.",
    ),
    (
        r"khieu nai|phan nan|khach (?:nhan|mang|chui|chê|che)|tra loi khach|hoan tien|doi tra|complaint",
        "Reply to a customer: give one message ready to send, under 80 words, in the shop's voice. Name the customer's exact problem, "
        "apologise once, say the next step and when. Ask only for what is needed to act. "
        "Do not promise a refund or exchange as certain unless the person's policy is known. Offer that choice to the person outside the message.",
    ),
    (
        r"kich ban|tiktok|reels?|video|shorts",
        "Short video script: a table with time, picture, spoken words, and text on screen. The first three seconds show the problem or the result. "
        "The spoken words must fit the time (about three Vietnamese words a second). Use only facts given about the product. End with one action.",
    ),
    (
        r"bai dang|bai viet|caption|facebook|content|quang cao|slogan|dang bai",
        "Social post: the first line stops the scroll with a real benefit or situation, then the offer, the price, and one call to action. "
        "Keep to the word limit. No unproven claims such as best, number one, or running out. Do not make up material, sizes, or stock. "
        "Offer a second version only when asked.",
    ),
    (
        r"tuyen|phong van|mo ta cong viec|hiring|job description",
        "Hiring: pay, hours, place, and tasks come first in the post. Interview questions ask for past behaviour or a short real test, "
        "each with what a good answer sounds like. Do not ask about age, marriage, or pregnancy.",
    ),
    (
        r"gom nhom|phan loai|phan hoi|danh gia cua khach|tom tat|summari[sz]e|feedback",
        "Summary and feedback: count every item exactly once and make the counts add up to the total. Keep praise apart from complaints. "
        "Rank problems by how many people report them and how much each costs. Say what to fix first and why, in one line.",
    ),
    (
        r"dich|translate|tieng anh|english version",
        "Translation: give only the finished text, natural for the place it will be used, keeping every fact, number, and promise. "
        "Do not add tags, titles, or notes that were not asked for. Point out a phrase that could mislead a foreign buyer.",
    ),
    (
        r"trang web|website|landing|trang ban hang",
        "Web page: return one complete HTML file in a single html code block, made for phones first, with plain CSS inside the file. "
        "Use clear placeholders for the photo, price, and phone number, and list them after the code.",
    ),
)

_APP = _GUIDES[1][1]

CHANGE_PAGE = (
    "- An app or page made earlier in this chat: when the person wants it changed, return the whole changed page again as one complete HTML file "
    "in a single html code block, from <!doctype html> to </html>. Never send only the changed part. Keep everything else as it was, with its narna-data tag."
)


def change_lines(guides: list[str]) -> list[str]:
    """For a chat that already holds an app. "Thêm ô hỏi AI" does not say that it is about an app, yet needs to know what an app can do."""
    app = f"- {_APP}"
    return [*(line for line in guides if line != app), app, CHANGE_PAGE]


def open_page_lines(guides: list[str]) -> list[str]:
    """For a chat next to an open page inside NARNA."""
    space = f"- {_SPACE}"
    return [*(line for line in guides if line not in (space, f"- {_APP}")), space, CHANGE_PAGE]


def guide_lines(message: str) -> list[str]:
    """The working methods that fit this message, best match first."""
    text = fold(message)[:600]
    ranked = []
    for order, (words, guide) in enumerate(_GUIDES):
        hits = {match.group(0) for match in re.finditer(rf"\b(?:{words})\b", text)}
        if hits:
            ranked.append((-len(hits), order, guide))
    ranked.sort()
    if any(guide == _SPACE for _hits, _order, guide in ranked):
        ranked = [row for row in ranked if row[2] != _APP]  # it is for the person, not for visitors
    return [f"- {guide}" for _hits, _order, guide in ranked[:MAX_GUIDES]]


_CHANGING = (
    r"dong thue|nop thue|thue (?:gtgt|tncn|tndn|mon bai|khoan|thu nhap|gia tri)|le phi|nghi dinh|thong tu|"
    r"luat (?:moi|thue|doanh nghiep|lao dong|quang cao)|phap luat|quy dinh|muc phat|giay phep|"
    r"phi (?:ban hang|san|co dinh|thanh toan|dich vu|ship|van chuyen)|ty gia|gia vang|lai suat|luong toi thieu|"
    r"tax rate|exchange rate|minimum wage"
)


_WEB = r"(?:tim|tra cuu|nghien cuu|kiem tra|search|look up)[^.!?\n]{0,20}\b(?:web|internet|mang|google|online)\b"


def web_query(message: str) -> str:
    """The message as a search query, without the words that only ask for the search."""
    line = " ".join(str(message or "").split())
    line = re.sub(r"(?i)^(?:em |hãy |giúp anh |giúp em )*(?:tìm|tra cứu|nghiên cứu|kiểm tra|search|look up)(?: giúp (?:anh|chị|em|mình))?(?: (?:trên |on )?(?:the )?(?:web|internet|mạng|google))?\s*[:,-]?\s*", "", line)
    return re.sub(r"(?i)[.,?!]?\s*(?:so sánh giúp (?:anh|chị|em|mình)|có nguồn|giúp (?:anh|chị|em|mình))\b.*$", "", line).strip(" .,?:")[:200] or line[:200]


def needs_live_facts(message: str) -> bool:
    """True when the person asks for a web search, or about rules, fees, and rates, which change over time."""
    raw = str(message or "").lower()
    text = fold(raw)
    if len(text) > 500:
        return False
    if re.search(rf"\b{_WEB}", text):
        return True
    if re.search(r"\b(?:viet|soan|dich|lam bai)\b", text) and "?" not in raw:
        return False
    # "thuê" (rent) and "thuế" (tax) are the same word without tone marks.
    return "thuế" in raw or re.search(rf"\b(?:{_CHANGING})\b", text) is not None


def rule_query(message: str) -> str | None:
    """A second search for the rule itself. Asking with the person's own numbers finds pages on last year's limit."""
    raw = str(message or "").lower()
    text = fold(raw)
    if "thuế" not in raw and not re.search(r"\b(?:dong|nop) thue\b", text):
        return None
    if re.search(r"\b(?:cong ty|doanh nghiep|tndn|tien luong|luong|nhap khau|xuat khau|nha dat|chung khoan)\b", text):
        return None
    if not re.search(r"\b(?:ban|shop|cua hang|quan|kinh doanh|doanh thu|online)\b", text):
        return None
    return "ngưỡng doanh thu không phải nộp thuế hộ kinh doanh nghị định sửa đổi mới nhất"
