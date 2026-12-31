"""Files sent in chat: what the person sees in Excel, Word, PDF or a photo is what NARNA gets to read, and nobody else."""

from __future__ import annotations

import io

import pytest
from fpdf import FPDF
from openpyxl import Workbook
from PIL import Image
from test_customer_quotes import _signup

from app import main
from uap.knowledge_files import MAX_TEXT, extract_text
from uap.model_router import RouterResult, _anthropic_parts
from uap.table_facts import table_facts


def _xlsx(rows, title="BÁO CÁO THÁNG 12"):
    book, out = Workbook(), io.BytesIO()
    book.active.append([title])
    for row in rows:
        book.active.append(row)
    book.save(out)
    return out.getvalue()


def _pdf(lines=(), picture=None):
    page = FPDF()
    page.add_page()
    page.set_font("helvetica", size=12)
    for line in lines:
        page.cell(0, 10, line, new_x="LMARGIN", new_y="NEXT")
    if picture:
        page.image(io.BytesIO(picture), w=180)
    return bytes(page.output())


def _picture(kind="PNG"):
    out = io.BytesIO()
    Image.new("RGB", (900, 1200), "white").save(out, kind)
    return out.getvalue()


SALES = [["Ngày", "Sản phẩm", "Doanh thu"], ["01/12/2026", "Áo thun", 1500000], ["02/12/2026", "Quần jean", 2500000.0], ["03/12/2026", "Áo khoác", 900000]]


class Seeing:
    provider = "gemini"

    def __init__(self):
        self.asked, self.answer = [], "HÓA ĐƠN | Tổng: 1.250.000đ"

    def capabilities(self, _task="reason"):
        return {"contextChars": 48000, "tools": False, "thinking": False}

    def complete(self, **kw):
        self.asked.append(kw["messages"])
        return RouterResult(content=self.answer, model="m", provider="gemini", task="reason", usage={})

    complete_mode = complete


@pytest.fixture
def owner(client):
    return _signup(client, "files-owner@example.com")


@pytest.fixture
def model(monkeypatch):
    made = Seeing()
    monkeypatch.setattr(main, "_router_for_org", lambda *a, **k: made)
    return made


def _send(client, headers, name, raw):
    return client.post("/v1/agent/files/read", content=raw, headers={**headers, "X-File-Name": name, "Content-Type": "application/octet-stream"})


def test_a_compressed_pdf_gives_its_words():
    text = extract_text("hop-dong.pdf", _pdf(["Hop dong mua ban so 15 giua hai cong ty", "Gia tri hop dong: 45.000.000 dong"]))["text"]
    assert "Gia tri hop dong: 45.000.000 dong" in text


def test_an_excel_table_keeps_its_rows_and_adds_up():
    text = extract_text("a.xlsx", _xlsx(SALES))["text"]
    assert "02/12/2026 | Quần jean | 2500000" in text
    assert "Doanh thu: total 4.900.000" in table_facts("", [{"name": "a.xlsx", "text": text}])


def test_a_long_table_carries_the_totals_of_every_row():
    rows = [["Mã hàng", "Tên", "Doanh thu"]] + [[f"SP{n}", f"Sản phẩm số {n} loại thường", 1000] for n in range(3000)]
    text = extract_text("dai.xlsx", _xlsx(rows))["text"]
    assert len(text) <= MAX_TEXT and "Doanh thu: total 3.000.000" in text
    assert table_facts("", [{"name": "dai.xlsx", "text": text}]) == ""  # no second total over the rows that are left


def test_the_file_reaches_the_answer_and_the_next_question(client, owner, model):
    sent = _send(client, owner, "B%C3%A1o%20c%C3%A1o.xlsx", _xlsx(SALES))
    assert sent.status_code == 200, sent.text
    file = sent.json()["file"]
    assert file["name"] == "Báo cáo.xlsx" and not model.asked
    first = client.post("/v1/agent/ask", json={"message": "Doanh thu bao nhiêu?", "files": [file]}, headers=owner).json()
    asked = str(model.asked[-1])
    assert "Quần jean | 2500000" in asked and "total 4.900.000" in asked
    client.post("/v1/agent/ask", json={"message": "Món nào thấp nhất?", "sessionId": first["sessionId"]}, headers=owner)
    assert "Áo khoác | 900000" in str(model.asked[-1]) and "attached earlier" in str(model.asked[-1])
    client.post("/v1/agent/ask", json={"message": "Món nào thấp nhất?"}, headers=owner)
    assert "attached earlier" not in str(model.asked[-1])  # a new chat starts without it
    kept = client.get(f"/v1/agent/sessions/{first['sessionId']}", headers=owner).json()
    assert "Báo cáo.xlsx" in str(kept)


def test_a_colleague_cannot_get_at_the_file(client, owner, model):
    file = _send(client, owner, "luong.xlsx", _xlsx(SALES)).json()["file"]
    staff = _signup(client, "files-staff@example.com")
    token = client.post("/v1/agent/members/invites", json={"role": "member"}, headers=owner).json()["invite"]["token"]
    assert client.post("/v1/agent/members/join", json={"token": token}, headers=staff).status_code == 200
    # Only the number of the file, without its text, is not a way in.
    first = client.post("/v1/agent/ask", json={"message": "Doanh thu quần jean?", "files": [{"docId": file["docId"], "name": "x", "text": "x"}]}, headers=staff)
    assert first.status_code == 200, first.text
    client.post("/v1/agent/ask", json={"message": "Còn gì trong tệp?", "sessionId": first.json()["sessionId"]}, headers=staff)
    assert "2500000" not in str(model.asked)


@pytest.mark.parametrize(("name", "raw"), [("hoa-don.jpg", _picture("JPEG")), ("quet.pdf", _pdf(picture=_picture()))], ids=["photo", "scan"])
def test_a_photo_or_a_scan_is_read_by_the_model(client, owner, model, name, raw):
    out = _send(client, owner, name, raw)
    assert out.status_code == 200, out.text
    assert "1.250.000đ" in out.json()["file"]["text"]
    parts = model.asked[-1][0]["content"]
    assert [part["type"] for part in parts] == ["text", "image_url"]
    assert _anthropic_parts(parts)[1]["source"]["media_type"] == "image/jpeg"


@pytest.mark.parametrize(("name", "raw", "status", "why"), [
    ("a.exe", b"MZ", 400, "unknown kind of file"),
    ("a.doc", b"x", 400, "old or locked file"),
    ("a.xlsx", b"not a zip", 400, "the file could not be read"),
    ("a.pdf", b"%PDF-1.4 broken", 400, "the file could not be read"),
    ("a.jpg", b"not a picture", 400, "the file could not be read"),
    ("a.txt", b"   ", 400, "no text in the file"),
], ids=["program", "old-word", "excel", "pdf", "photo", "empty"])
def test_a_file_that_cannot_be_read_says_why(client, owner, model, name, raw, status, why):
    out = _send(client, owner, name, raw)
    assert (out.status_code, out.json()["detail"]) == (status, why)


def test_a_failing_model_and_a_stranger_get_a_plain_answer(client, owner, monkeypatch):
    class Down(Seeing):
        def complete(self, **_kw):
            raise RuntimeError("router HTTP 500: gemini secret words")

    monkeypatch.setattr(main, "_router_for_org", lambda *a, **k: Down())
    out = _send(client, owner, "a.png", _picture())
    assert (out.status_code, out.json()["detail"]) == (502, "the model is busy")
    assert _send(client, {}, "a.png", _picture()).status_code == 401
    monkeypatch.undo()


def test_two_pictures_with_one_name_and_a_company_document_stay_apart(client, owner, model):
    client.post("/v1/agent/knowledge/upload", json={"filename": "image.png.txt", "title": "image.png", "text": "Bảng giá chung"}, headers=owner)
    first = _send(client, owner, "image.png", _picture()).json()["file"]
    model.answer = "Ảnh thứ hai"
    second = _send(client, owner, "image.png", _picture()).json()["file"]
    assert first["docId"] != second["docId"]
    shared = [row for row in client.get("/v1/agent/knowledge/documents", headers=owner).json()["documents"] if row["visibility"] == "tenant"]
    assert any(row["title"] == "image.png" for row in shared)
