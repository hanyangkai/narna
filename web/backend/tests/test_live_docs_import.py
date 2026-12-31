"""A Word, Excel, CSV or text file from the computer becomes a document or sheet, and a hostile file does not harm the server."""

from __future__ import annotations

import datetime
import io
import json
import zipfile
from urllib.parse import quote

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from app import live_docs_api, live_docs_import
from app.live_docs_import import ImportProblem, read_file
from uap import knowledge_files


def _bytes(file) -> bytes:
    out = io.BytesIO()
    file.save(out)
    return out.getvalue()


def _contract() -> bytes:
    word = Document()
    for text in ("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", "HỢP ĐỒNG DỊCH VỤ"):
        line = word.add_paragraph()
        line.alignment = WD_ALIGN_PARAGRAPH.CENTER
        line.add_run(text).bold = True
    line = word.add_paragraph("1. Bên A: ")
    line.add_run("Công ty ").bold = True
    both = line.add_run("ABC")
    both.bold = both.italic = True
    line.add_run(" * [x] <b>")
    line = word.add_paragraph("Giá ")
    line.add_run("5.000.000 đ, ").bold = True
    line.add_run("trả trước").underline = True
    word.add_heading("Điều 1. Phạm vi", 2)
    word.add_paragraph("Chụp ảnh", style="List Bullet")
    word.add_paragraph("Ảnh mẫu", style="List Bullet 2")
    word.add_paragraph("Ký", style="List Number")
    word.add_paragraph("Trả tiền", style="List Number")
    table = word.add_table(3, 2)
    for row, words in zip(table.rows, (("Việc", "Giá"), ("a|b", "1"), ("Tổng", ""))):
        for cell, text in zip(row.cells, words):
            cell.text = text
    table.cell(1, 0).add_paragraph("thêm")
    table.cell(2, 0).merge(table.cell(2, 1))
    return _bytes(word)


# markdown.test.ts opens the same text in the editor.
CONTRACT = """**CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM**

# HỢP ĐỒNG DỊCH VỤ

1\\. Bên A: **Công ty** ***ABC*** \\* \\[x\\] &lt;b&gt;

Giá **5.000.000 đ**, <u>trả trước</u>

## Điều 1. Phạm vi

- Chụp ảnh
  - Ảnh mẫu
1. Ký
2. Trả tiền

| Việc | Giá |
| --- | --- |
| a\\|b<br>thêm | 1 |
| Tổng |  |"""


def _cells(raw: bytes, name: str = "a.xlsx"):
    made = read_file(name, raw)
    return json.loads(made["content"])["sheets"], made["left"]


@pytest.fixture()
def send(client, owner):
    def post(name: str, raw: bytes, headers=None):
        return client.post("/v1/docs/import", content=raw, headers={**(owner["headers"] if headers is None else headers), "X-File-Name": quote(name), "Content-Type": "application/octet-stream"})

    return post


def test_word_keeps_headings_marks_lists_and_tables():
    assert read_file("x.docx", _contract())["content"] == CONTRACT


def test_word_numbers_that_word_draws_become_text():
    word = Document()
    root = word.part.numbering_part.element
    level = next(root.iter(live_docs_import._W + "abstractNum")).find(live_docs_import._W + "lvl")
    level.find(live_docs_import._W + "numFmt").set(live_docs_import._W + "val", "decimal")
    level.find(live_docs_import._W + "lvlText").set(live_docs_import._W + "val", "Điều %1.")
    key = next(root.iter(live_docs_import._W + "abstractNum")).get(live_docs_import._W + "abstractNumId")
    number = next(item for item in root.iter(live_docs_import._W + "num") if item.find(live_docs_import._W + "abstractNumId").get(live_docs_import._W + "val") == key)
    for text in ("Phạm vi", "Thanh toán"):
        setting = word.add_paragraph(text)._p.get_or_add_pPr().get_or_add_numPr()
        setting.get_or_add_numId().val = int(number.get(live_docs_import._W + "numId"))
        setting.get_or_add_ilvl().val = 0
    assert read_file("x.docx", _bytes(word))["content"] == "Điều 1. Phạm vi\n\nĐiều 2. Thanh toán"


def test_excel_keeps_values_formulas_formats_and_looks():
    book = Workbook()
    page = book.active
    page.title = "Thu chi"
    page.append(["Ngày", "Khoản", "Tiền", "Thuế", "Mã"])
    page["A1"].font, page["A1"].fill = Font(bold=True), PatternFill("solid", fgColor="1F4E78")
    page.append([datetime.datetime(2026, 12, 1), "Nhà", 12000000, 0.125, "1.200.000"])
    page.append([None, "Tổng", "=SUM(C2:C2)", 0.125, "0912345678"])
    page["C2"].number_format, page["D2"].number_format = '#,##0\\ "₫"', "0.0%"
    book.create_sheet("Năm")["A1"] = "='Thu chi'!C3*2"
    sheets, left = _cells(_bytes(book))
    cells = sheets[0]["cells"]
    assert cells["A1"]["b"] == 1 and int(cells["A1"]["bg"][1:3], 16) > 150  # the dark fill became light
    assert cells["A2"] == {"v": "01/12/2026", "f": "date"} and cells["C2"] == {"v": "12000000", "f": "vnd"} and cells["D2"] == {"v": "12.5%", "f": "percent"}
    assert cells["E2"] == {"v": "1.200.000", "f": "text"} and cells["E3"] == {"v": "0912345678"}
    assert cells["C3"]["v"] == "=SUM(C2:C2)" and cells["D3"]["v"] == "0.1250"  # 0.125 would read as 125
    assert sheets[0]["widths"]["2"] >= 120  # "12.000.000 ₫" is not cut
    assert sheets[1]["name"] == "Năm" and sheets[1]["cells"]["A1"]["v"] == "='Thu chi'!C3*2" and left == {"pictures": 0, "rows": 0, "values": 0}


def test_only_formulas_that_the_browser_computes_stay():
    can = live_docs_import._can_compute
    for formula in ('=IF(A1>1,"SỐ [1]","")', "=SUM($A$1:B9)+1e5", "='Thu chi'!A1", "=SUM(A:A)", "=ROUND(A1*10%,0)"):
        assert can(formula, {"thu chi"}, False), formula
    for formula in ("=OFFSET(A1,1,1)", "=SUM(Bang[Cot])", "=Khác!A1", "=A99999", "=ThueSuat*2", "=[1]S!A1"):
        assert not can(formula, {"thu chi"}, False), formula
    assert not can("='Thu chi'!A1", {"thu chi"}, True)


def test_rows_past_the_limit_are_counted():
    book = Workbook(write_only=True)
    page = book.create_sheet("S")
    for row in range(2003):
        page.append([row])
    sheets, left = _cells(_bytes(book))
    assert len(sheets[0]["cells"]) == 2000 and left["rows"] >= 1


def test_csv_reads_either_way_to_write_numbers():
    cells = _cells("Tên;Giá\nÁo;1.234,50\nLạ;=1+1\n".encode(), "ds.csv")[0][0]["cells"]
    assert cells["B2"]["v"] == "1234.5" and cells["B3"] == {"v": "=1+1", "f": "text"}
    assert _cells('a,"1,234.50"\n'.encode("utf-16"), "ds.csv")[0][0]["cells"]["B1"]["v"] == "1234.5"


def test_plain_text_stays_plain():
    assert read_file("ghi chú.txt", "# một\n1. hai *ba*".encode())["content"] == "\\# một\n\n1\\. hai \\*ba\\*"


def _zip(**parts: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name + ".xml", data)
    return out.getvalue()


@pytest.mark.parametrize(("name", "raw", "words"), [
    ("a.doc", b"x", "old or locked"), ("a.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"x" * 99, "old or locked"), ("a.exe", b"MZ", "unknown kind"),
    ("a.docx", b"not a zip", "could not be read"), ("a.xlsx", _zip(a=b"<a/>"), "could not be read"),
    ("a.xlsx", _zip(a=b'<!DOCTYPE a [<!ENTITY b "c">]><a/>'), "could not be read"), ("a.docx", _zip(a='<!DOCTYPE a><a/>'.encode("utf-16")), "could not be read"),
    ("a.docx", _zip(a=b"\0" * (knowledge_files.MAX_UNPACKED + 1)), "too large"),
], ids=["old-word", "locked", "unknown-kind", "not-a-zip", "empty-sheet", "entity", "utf16-doctype", "zip-bomb"])  # zip bytes hold the time, so a name made from them differs between workers
def test_a_file_that_cannot_be_used_says_why(name, raw, words):
    with pytest.raises(ImportProblem, match=words):
        read_file(name, raw)


def test_a_file_opens_as_a_document_of_the_account(client, send, other_owner):
    made = send("Hợp đồng.docx", _contract())
    assert made.status_code == 200, made.text
    doc = made.json()["doc"]
    assert (doc["title"], doc["kind"], doc["content"]) == ("Hợp đồng", "doc", CONTRACT)
    assert client.get(f"/v1/docs/{doc['id']}", headers=other_owner["headers"]).status_code == 404


def test_the_route_refuses_strangers_large_files_and_a_full_account(send, monkeypatch):
    assert send("a.txt", b"x", headers={}).status_code == 401
    assert send("a.doc", b"x").status_code == 400
    monkeypatch.setattr(live_docs_import, "MAX_FILE", 10)
    assert send("a.txt", b"x" * 11).status_code == 413
    monkeypatch.setattr(live_docs_api, "MAX_DOCS", 0)
    assert send("a.txt", b"x").status_code == 400
