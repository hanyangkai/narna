"""Bring customers or products in from an Excel or CSV file, without making the same one twice.

Two steps: `preview` reads the file, guesses which column is which and counts what would happen;
`run` does it with the columns the owner confirmed. The file is not kept.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from uap.file_maker import _number
from uap.text_fold import fold

from .crm.customers import loads_list
from .crm.identity import sync_shop
from .crm.models import CrmCustomer, CrmIdentity, CrmNote
from .crm.records import norm_phone
from .knowledge import load_knowledge, save_knowledge
from .textutil import parse_price

MAX_BYTES = 5 * 1024 * 1024
MAX_UNPACKED = 80 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 60
MAX_PRODUCTS = 2_000

# Field -> names people give the column, without accents. The first match wins, so narrow names come first.
FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "customers": {
        "phone": ("so dien thoai", "dien thoai", "sdt", "so dt", "dt", "di dong", "phone", "phone number", "mobile", "tel", "so phone"),
        "email": ("email", "e mail", "mail", "thu dien tu"),
        "name": ("ten khach hang", "ho va ten", "ho ten", "ten khach", "khach hang", "ten day du", "ten", "full name", "customer name", "customer", "name"),
        "address": ("dia chi", "address", "noi o", "dia chi giao hang"),
        "tags": ("nhom khach hang", "nhom khach", "phan loai", "nhom", "the", "tag", "tags", "loai khach", "group"),
        "note": ("ghi chu", "note", "notes", "mo ta"),
    },
    "products": {
        "cost": ("gia von", "gia nhap", "cost", "gia mua", "purchase price"),
        "old_price": ("gia cu", "gia goc", "gia niem yet", "compare at price"),
        "price": ("gia ban le", "gia ban", "don gia", "gia ban chung", "gia", "price", "unit price", "selling price"),
        "stock": ("ton kho", "so luong ton", "ton", "so luong", "stock", "quantity", "inventory"),
        "unit": ("don vi tinh", "dvt", "don vi", "unit"),
        "name": ("ten hang hoa", "ten san pham", "ten hang", "san pham", "hang hoa", "mat hang", "ten", "product name", "product", "item", "name", "title"),
        "note": ("ghi chu", "mo ta", "description", "note", "notes"),
    },
}


class ImportProblem(ValueError):
    """Shown to the owner as it is."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    if isinstance(value, (datetime, date)):
        return value.strftime("%d/%m/%Y")
    return " ".join(str(value).split())


def _sheets(name: str, data: bytes) -> list[list[list[Any]]]:
    if len(data) > MAX_BYTES:
        raise ImportProblem("File lớn hơn 5 MB. Hãy tách thành nhiều file.")
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ImportProblem("File này là Excel đời cũ (.xls) hoặc có đặt mật khẩu. Hãy lưu lại thành .xlsx không mật khẩu rồi chọn lại.")
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as box:
                if sum(part.file_size for part in box.infolist()) > MAX_UNPACKED:
                    raise ImportProblem("File quá lớn khi mở ra. Hãy tách thành nhiều file.")
            from openpyxl import load_workbook

            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            pages = []
            for sheet in book.worksheets[:20]:
                sheet.reset_dimensions()
                pages.append([list(row[:MAX_COLUMNS]) for row in sheet.iter_rows(max_row=MAX_ROWS + 20, values_only=True)])
            book.close()
            return pages
        except ImportProblem:
            raise
        except Exception as exc:  # noqa: BLE001 - a damaged file fails in many ways
            raise ImportProblem("Không mở được file Excel này. Hãy lưu lại thành .xlsx rồi thử lại.") from exc
    if b"\x00" in data[:2000] and data[:2] not in {b"\xff\xfe", b"\xfe\xff"}:
        raise ImportProblem("Chỉ nhận file Excel (.xlsx) hoặc CSV.")
    for encoding in ("utf-16" if data[:2] in {b"\xff\xfe", b"\xfe\xff"} else "utf-8-sig", "cp1258"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportProblem("Không đọc được chữ trong file. Hãy lưu lại dạng CSV UTF-8 hoặc .xlsx.")
    first = "\n".join(text.splitlines()[:5])
    split = max(",;\t|", key=first.count)
    rows = []
    for row in csv.reader(io.StringIO(text), delimiter=split):
        rows.append(row[:MAX_COLUMNS])
        if len(rows) > MAX_ROWS + 20:
            break
    return [rows]


def _title(value: Any) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\(.*?\)", " ", fold(_text(value)))).split())


def _guess(header: list[Any], kind: str) -> dict[str, int]:
    titles = [_title(cell) for cell in header]
    found: dict[str, int] = {}
    # An exact name first, then a column that only contains the name, such as "SĐT khách (Zalo)".
    for exact in (True, False):
        for field, names in FIELDS[kind].items():
            if field in found:
                continue
            for name in names:
                if not exact and len(name) < 3:
                    continue
                hit = next((i for i, title in enumerate(titles) if i not in found.values() and title and (title == name if exact else f" {name} " in f" {title} ")), None)
                if hit is not None:
                    found[field] = hit
                    break
    return found


def read(name: str, data: bytes, kind: str) -> tuple[list[str], list[list[Any]], dict[str, int], int]:
    """Column names, rows, guessed columns, and the number of the first data row, from the sheet that fits best."""
    if kind not in FIELDS:
        raise ImportProblem("Chỉ nhập được khách hàng hoặc sản phẩm.")
    best: tuple[int, int, list[list[Any]], dict[str, int]] | None = None
    for sheet in _sheets(name, data):
        # Shops often put a title and a date above the real header.
        for index, row in enumerate(sheet[:15]):
            guess = _guess(row, kind)
            if guess and (best is None or len(guess) > best[0]):
                best = (len(guess), index, sheet, guess)
    if best is None:
        raise ImportProblem("Không thấy dòng tiêu đề. Dòng đầu của bảng cần có tên cột, ví dụ: Tên khách, Số điện thoại." if kind == "customers" else "Không thấy dòng tiêu đề. Dòng đầu của bảng cần có tên cột, ví dụ: Tên hàng, Giá bán.")
    _count, index, sheet, guess = best
    header = [_text(cell) or f"Cột {number}" for number, cell in enumerate(sheet[index], start=1)]
    rows = sheet[index + 1 :]
    if sum(1 for row in rows if any(_text(cell) for cell in row)) > MAX_ROWS:
        raise ImportProblem(f"File có hơn {MAX_ROWS} dòng. Hãy tách thành nhiều file.")
    return header, rows, guess, index + 2


def _columns(raw: Any, header: list[str], kind: str, guess: dict[str, int]) -> dict[str, int]:
    if not isinstance(raw, dict):
        return guess
    return {field: int(raw[field]) for field in FIELDS[kind] if isinstance(raw.get(field), int) and 0 <= raw[field] < len(header)}


def phone_of(value: Any) -> str:
    """Excel drops the first 0 of a phone number that it takes for a number. Two numbers in one cell: the first counts."""
    for part in re.split(r"[/;,]|\s-\s|\n", _text(value)):
        digits = re.sub(r"\D", "", part)
        if len(digits) == 9 and digits[0] in "35789":
            digits = "0" + digits
        phone = norm_phone(digits)
        if phone.startswith("0"):
            return phone
    return ""


def _money(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    number = value if isinstance(value, (int, float)) else _number(_text(value))
    price = round(number) if number is not None else parse_price(_text(value))
    return price if price is not None and 0 <= price <= 10**11 else None


def _picker(columns: dict[str, int]):
    def pick(row: list[Any], field: str) -> Any:
        at = columns.get(field)
        return row[at] if at is not None and at < len(row) else None

    return pick


def _customers(db: Session, shop_id: int, rows: list[list[Any]], columns: dict[str, int], first: int, save: bool) -> dict[str, Any]:
    if "phone" not in columns and "email" not in columns:
        raise ImportProblem("Cần chọn cột số điện thoại hoặc email, để không tạo trùng khách.")
    pick, index = _picker(columns), sync_shop(db, shop_id)
    phones, emails = dict(index.phones), dict(index.emails)
    people = {c.id: c for c in db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop_id)}
    notes = {(n.customer_id, n.text) for n in db.query(CrmNote).filter(CrmNote.shop_id == shop_id)}
    problems: list[dict[str, Any]] = []
    fresh: set[int] = set()
    changed: set[int] = set()
    seen: set[int] = set()
    next_id = -1
    for number, row in enumerate(rows, start=first):
        if not any(_text(cell) for cell in row):
            continue
        phone, email = phone_of(pick(row, "phone")), _text(pick(row, "email")).lower()
        email = email if len(email) <= 128 and re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", email) else ""
        name = _text(pick(row, "name"))[:255]
        if not phone and not email:
            problems.append({"row": number, "name": name[:60], "reason": "Không có số điện thoại hoặc email đúng"})
            continue
        cid = phones.get(phone) if phone else None
        by_mail = emails.get(email) if email else None
        if cid and by_mail and cid != by_mail:
            problems.append({"row": number, "name": name[:60], "reason": "Số điện thoại và email thuộc hai khách khác nhau, chỉ dùng số điện thoại"})
            email = ""
        cid = cid or by_mail
        touched = False
        if cid is None:
            if save:
                person = CrmCustomer(shop_id=shop_id, display_name=name)
                db.add(person)
                db.flush()
                cid = person.id
            else:
                person, cid, next_id = CrmCustomer(display_name=name, tags_json="[]"), next_id, next_id - 1
            people[cid] = person
            fresh.add(cid)
        else:
            person = people[cid]
            if name and not person.display_name:
                touched = True
                if save:
                    person.display_name = name
        for kind, value, table in (("phone", phone, phones), ("email", email, emails)):
            if value and value not in table:
                table[value], touched = cid, True
                if save:
                    db.add(CrmIdentity(shop_id=shop_id, customer_id=cid, kind=kind, channel="", value=value))
        tags = loads_list(person.tags_json or "[]")
        extra = [tag for tag in dict.fromkeys(" ".join(t.split())[:40] for t in re.split(r"[,;|]", _text(pick(row, "tags")))) if tag and tag not in tags]
        if extra and len(tags) < 30:
            touched = True
            person.tags_json = json.dumps((tags + extra)[:30], ensure_ascii=False) if save or cid < 0 else person.tags_json
        address, note = _text(pick(row, "address"))[:400], _text(pick(row, "note"))[:1000]
        for text in (f"Địa chỉ: {address}" if address else "", note):
            if text and (cid, text) not in notes:
                notes.add((cid, text))
                touched = True
                if save:
                    db.add(CrmNote(shop_id=shop_id, customer_id=cid, text=text))
        seen.add(cid)
        if touched and cid not in fresh:
            changed.add(cid)
    if save:
        db.commit()
    else:
        db.rollback()
    return {"new": len(fresh), "updated": len(changed), "unchanged": len(seen - fresh - changed), "problems": problems[:50], "skipped": sum(1 for p in problems if p["reason"].startswith("Không có"))}


def _products(db: Session, shop_id: int, rows: list[list[Any]], columns: dict[str, int], first: int, save: bool) -> dict[str, Any]:
    if "name" not in columns:
        raise ImportProblem("Cần chọn cột tên hàng.")
    pick, knowledge = _picker(columns), load_knowledge(db, shop_id)
    products = [dict(p) for p in knowledge["products"]]
    known: dict[str, dict[str, Any]] = {}
    for product in products:
        for name in [product["name"], *product.get("aliases", [])]:
            known.setdefault(" ".join(fold(name).split()), product)
    made = 0
    changed: set[int] = set()
    fresh: set[int] = set()
    seen: set[int] = set()
    problems: list[dict[str, Any]] = []
    for number, row in enumerate(rows, start=first):
        if not any(_text(cell) for cell in row):
            continue
        name = _text(pick(row, "name"))[:200]
        if not name:
            problems.append({"row": number, "name": "", "reason": "Không có tên hàng"})
            continue
        values: dict[str, Any] = {}
        for field in ("price", "old_price", "cost"):
            raw = pick(row, field)
            if _text(raw):
                amount = _money(raw)
                if amount is None:
                    problems.append({"row": number, "name": name[:60], "reason": f"Không đọc được giá “{_text(raw)[:30]}”"})
                else:
                    values[field] = amount
        stock = _money(pick(row, "stock"))
        if stock is not None:
            values["stock"] = stock
        for field, limit in (("unit", 30), ("note", 500)):
            if _text(pick(row, field)):
                values[field] = _text(pick(row, field))[:limit]
        key = " ".join(fold(name).split())
        product = known.get(key)
        if product is None:
            if len(products) >= MAX_PRODUCTS:
                raise ImportProblem(f"Cửa hàng có tối đa {MAX_PRODUCTS} sản phẩm.")
            product = {"name": name, "aliases": [], "combos": []}
            products.append(product)
            known[key] = product
            fresh.add(id(product))
            made += 1
        elif any(product.get(field) != value for field, value in values.items()) and id(product) not in fresh:
            changed.add(id(product))
        seen.add(id(product))
        product.update(values)
    if save and (made or changed):
        save_knowledge(db, shop_id, {**knowledge, "products": products})
    return {"new": made, "updated": len(changed), "unchanged": len(seen - fresh - changed), "problems": problems[:50], "skipped": sum(1 for p in problems if p["reason"] == "Không có tên hàng")}


def _work(db: Session, shop_id: int, kind: str, name: str, data: bytes, chosen: Any, save: bool) -> dict[str, Any]:
    header, rows, guess, first = read(name, data, kind)
    columns = _columns(chosen, header, kind, guess)
    do = _customers if kind == "customers" else _products
    try:
        counts, reason = do(db, shop_id, rows, columns, first, save), ""
    except ImportProblem as exc:
        if save:
            db.rollback()
            raise
        counts, reason = {"new": 0, "updated": 0, "unchanged": 0, "skipped": 0, "problems": []}, str(exc)
    sample = [[_text(cell)[:80] for cell in row] for row in rows if any(_text(cell) for cell in row)][:5]
    return {"kind": kind, "columns": header, "mapping": columns, "sample": sample, "need": reason, **counts}


def preview(db: Session, shop_id: int, kind: str, name: str, data: bytes, chosen: Any = None) -> dict[str, Any]:
    return _work(db, shop_id, kind, name, data, chosen, False)


def run(db: Session, shop_id: int, kind: str, name: str, data: bytes, chosen: Any = None) -> dict[str, Any]:
    return _work(db, shop_id, kind, name, data, chosen, True)
