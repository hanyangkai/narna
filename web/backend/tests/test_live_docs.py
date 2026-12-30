"""Documents and sheets edited in the browser: saving without losing work, versions, proposals, and files."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest

from uap.agent_artifacts import ArtifactStore

from app import live_docs_api, live_docs_export, live_docs_sheet, main
from app.live_docs_models import LiveDoc, LiveDocVersion
from app.tenants import tenant_workspace

CONTRACT = """# HỢP ĐỒNG DỊCH VỤ

**CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM**

Bên A: \\[......\\] trả 5 \\* 3 &lt; 20 <u>đúng hạn</u>, xem [trang](https://narna.org) hoặc [xấu](javascript:alert(1)) 🎉

1. Phạm vi

   - Chụp ảnh

- [x] Đã ký

| Việc | Giá |
| --- | ---: |
| Chụp **ảnh** | 1.200.000 |
"""


@pytest.fixture()
def docs(client, owner):
    class Docs:
        def call(self, method, path="", headers=None, **body):
            return client.request(method, f"/v1/docs{path}", headers=headers or owner["headers"], **({"json": body} if body or method in {"POST", "PATCH"} else {}))

        def new(self, **body):
            response = self.call("POST", **body)
            assert response.status_code == 200, response.text
            return response.json()["doc"]

        def save(self, doc, content, rev=None, **more):
            return self.call("PATCH", f"/{doc['id']}", content=content, rev=rev or doc["rev"], **more)

        def versions(self, doc):
            return self.call("GET", f"/{doc['id']}/versions").json()["versions"]

    return Docs()


def _sheet(cells, **more):
    return {"sheets": [{"name": "Bán hàng", "rows": 50, "cols": 10, "cells": cells, **more}]}


def test_only_the_owner_reaches_a_document(client, docs, other_owner):
    doc = docs.new(title="Hợp đồng", content="abc")
    path, theirs = f"/{doc['id']}", other_owner["headers"]
    version = f"{path}/versions"
    for method, where in (("GET", path), ("PATCH", path), ("DELETE", path), ("GET", version), ("POST", version), ("POST", f"{path}/ask"), ("POST", f"{path}/export")):
        assert docs.call(method, where, headers=theirs).status_code == 404, where
    assert docs.call("POST", headers=theirs, copyOf=doc["id"]).status_code == 404
    assert client.get(f"/v1/docs{path}").status_code == 401
    assert docs.call("GET", headers=theirs).json()["docs"] == []


def test_a_save_on_an_old_state_is_refused_with_the_new_one(docs):
    doc = docs.new(content="một")
    assert docs.save(doc, "một hai").json()["doc"]["rev"] == 2
    late = docs.save(doc, "một ba")
    assert late.status_code == 409 and late.json()["detail"]["doc"]["content"] == "một hai"
    assert docs.call("GET", f"/{doc['id']}").json()["doc"]["content"] == "một hai"
    assert "content" not in docs.call("GET", f"/{doc['id']}?rev=2").json()["doc"]


def test_versions_keep_the_state_before_a_change_and_can_come_back(docs):
    doc = docs.new(content="bản đầu")
    docs.save(doc, "bản hai")
    docs.save(doc, "bản ba", rev=2)  # within ten minutes: no second automatic version
    assert [row["reason"] for row in docs.versions(doc)] == ["auto"]
    docs.save(doc, "bản AI", rev=3, keep="ask")
    kept = docs.versions(doc)
    assert [row["reason"] for row in kept] == ["ask", "auto"]
    back = docs.call("POST", f"/{doc['id']}/versions/{kept[1]['id']}/restore").json()["doc"]
    assert back["content"] == "bản đầu" and back["rev"] == 5
    newest = docs.versions(doc)[0]
    assert newest["reason"] == "restore"
    assert docs.call("GET", f"/{doc['id']}/versions/{newest['id']}").json()["version"]["content"] == "bản AI"
    other = docs.new(content="khác")
    assert docs.call("GET", f"/{other['id']}/versions/{newest['id']}").status_code == 404


def test_a_named_version_outlives_the_automatic_ones(docs, monkeypatch):
    monkeypatch.setattr(live_docs_api, "MAX_VERSIONS", 3)
    doc = docs.new(content="gốc")
    docs.call("POST", f"/{doc['id']}/versions", name="Bản đã ký")
    for number in range(1, 7):
        docs.save(doc, f"sửa {number}", rev=number, keep="ask")
    kept = docs.versions(doc)
    assert len(kept) == 3 and kept[-1]["name"] == "Bản đã ký"


def test_trash_comes_first_and_deleting_takes_the_versions(docs, db):
    doc = docs.new(content="x")
    docs.save(doc, "y")
    path = f"/{doc['id']}"
    assert docs.call("DELETE", path).status_code == 409
    docs.call("PATCH", path, trashed=True)
    assert docs.call("GET").json()["docs"] == [] and docs.call("GET", "?trash=true").json()["docs"][0]["id"] == doc["id"]
    assert docs.save(doc, "z", rev=2).status_code == 409
    assert docs.call("DELETE", path).status_code == 200
    assert db.query(LiveDoc).count() == 0 and db.query(LiveDocVersion).count() == 0


def test_deleting_the_account_takes_its_documents(client, docs, owner, db):
    doc = docs.new(content="x")
    docs.save(doc, "y")
    assert client.request("DELETE", "/v1/auth/account", headers=owner["headers"], json={"confirm": "DELETE"}).status_code == 200
    assert db.query(LiveDoc).count() == 0 and db.query(LiveDocVersion).count() == 0


def test_a_chat_file_opens_once(docs, owner):
    store = ArtifactStore(tenant_workspace(owner["org_id"]))
    table = "| Món | Giá | SL | Tiền |\n|---|---|---|---|\n| Áo | 120.000 | 2 | =B2*C2 |\n| Quần | 200.000 | 1 | =B3*C3 |\n| Tổng | | | =SUM(D2:D9) |"
    made = store.save(title="Bảng giá", text=table, kind="xlsx")["artifactId"]
    first = docs.new(artifactId=made)
    cells = json.loads(first["content"])["sheets"][0]["cells"]
    assert first["kind"] == "sheet" and cells["D2"]["v"] == "=B2*C2" and cells["D4"]["v"] == "=SUM(D2:D3)"
    assert docs.new(artifactId=made)["id"] == first["id"]
    page = store.save(title="Trang", text="<html></html>", kind="html")["artifactId"]
    assert docs.call("POST", artifactId=page).status_code == 404


@pytest.mark.parametrize("bad", [
    "không phải json", "[]", {"sheets": []}, _sheet({"ZZZ1": {"v": "x"}}), _sheet({"A51": {"v": "x"}}), _sheet({"A1": "x"}), _sheet({"A1": {"v": "x" * 6000}}),
])
def test_a_broken_sheet_is_refused(docs, bad):
    assert docs.call("POST", kind="sheet", content=bad).status_code == 400


def test_a_document_that_is_too_large_is_refused(docs):
    assert docs.call("POST", content="ă" * 500_000).status_code == 413


# ------------------------------------------------------------------ files


def test_word_file_reads_like_the_document(docs):
    from docx import Document

    doc = docs.new(title="Hợp đồng", content=CONTRACT)
    response = docs.call("POST", f"/{doc['id']}/export", format="docx")
    assert "H%E1%BB%A3p" in response.headers["content-disposition"]
    word = Document(io.BytesIO(response.content))
    text = "\n".join(paragraph.text for paragraph in word.paragraphs)
    assert "Bên A: [......] trả 5 * 3 < 20 đúng hạn, xem trang" in text and "**" not in text
    assert "1.\tPhạm vi" in text and "•\tChụp ảnh" in text and "☑\tĐã ký" in text
    assert word.tables[0].cell(1, 1).text == "1.200.000"
    assert [rel.target_ref for rel in word.part.rels.values() if rel.is_external] == ["https://narna.org"]


def test_pdf_keeps_vietnamese_letters(docs):
    from pypdf import PdfReader

    doc = docs.new(title="Hợp đồng", content=CONTRACT + "\n\n" + "Điều khoản dài. " * 3000)
    data = docs.call("POST", f"/{doc['id']}/export", format="pdf").content
    pages = PdfReader(io.BytesIO(data)).pages
    assert len(pages) > 3 and "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM" in pages[0].extract_text()


def test_pdf_takes_a_table_row_longer_than_a_page():
    row = "| " + "rất dài " * 2500 + "| x |\n"
    assert live_docs_export.pdf("t", "| a | b |\n|---|---|\n" + row).startswith(b"%PDF")


def test_excel_file_has_formulas_formats_and_no_unsafe_call(docs):
    from openpyxl import load_workbook

    cells = {
        "A1": {"v": "Giá", "b": 1, "bg": "#d9f0ee"}, "A2": {"v": "1.200.000", "f": "vnd"}, "A3": {"v": "12,5%"}, "A4": {"v": "25/12/2026"}, "A5": {"v": "0901234567"},
        "B1": {"v": "=SUM(A2;A3)"}, "B2": {"v": '=IFS(A2>1;"a;b")'}, "B3": {"v": '=WEBSERVICE("http://x")'}, "B4": {"v": "='http://x/[a.xlsx]S'!A1"}, "B5": {"v": "=1+1", "f": "text"},
    }
    doc = docs.new(kind="sheet", title="Bảng", content=_sheet(cells))
    page = load_workbook(io.BytesIO(docs.call("POST", f"/{doc['id']}/export", format="xlsx").content))["Bán hàng"]
    assert page["A2"].value == 1_200_000 and "₫" in page["A2"].number_format and page["A3"].value == 0.125
    assert page["A4"].value.year == 2026 and page["A5"].value == "0901234567" and page["A1"].font.bold
    assert page["B1"].value == "=SUM(A2,A3)" and page["B2"].value == '=_xlfn.IFS(A2>1,"a;b")'
    assert [page[name].data_type for name in ("B1", "B3", "B4", "B5")] == ["f", "s", "s", "s"]


def test_sheet_pdf_prints_what_the_browser_computed(docs):
    from pypdf import PdfReader

    doc = docs.new(kind="sheet", title="Bảng")
    values = [{"name": "Bán hàng", "rows": [["Món", "Tiền"], ["Áo", "240.000 ₫"]], "right": [[False, True], [False, True]]}]
    data = docs.call("POST", f"/{doc['id']}/export", format="pdf", values=values).content
    assert "240.000 ₫" in PdfReader(io.BytesIO(data)).pages[0].extract_text()
    assert docs.call("POST", f"/{doc['id']}/export", format="pdf", values=[{"rows": [["x"] * 60] * 400}]).status_code == 400
    assert docs.call("POST", f"/{doc['id']}/export", format="docx").status_code == 400


# ------------------------------------------------------------------ asking NARNA


@pytest.fixture()
def model(monkeypatch):
    class Model:
        provider, answer, tokens, asked = "gemini", "", 10, None

        def complete(self, **kwargs):
            self.asked = kwargs
            return SimpleNamespace(content=self.answer, usage={"completionTokens": self.tokens, "promptTokens": 5}, model="m", provider="gemini")

    fake = Model()
    monkeypatch.setattr(main, "_router_for_org", lambda org, **_kw: fake)
    return fake


def test_a_proposal_does_not_change_the_document(docs, model, owner, db):
    from app.models import Organization

    doc = docs.new(content="Đoạn một.\n\nĐoạn hai.")
    model.answer = "```markdown\nĐoạn hai, ngắn.\n```"
    out = docs.call("POST", f"/{doc['id']}/ask", instruction="ngắn lại", mode="part", selection="Đoạn hai.")
    assert out.json()["text"] == "Đoạn hai, ngắn."
    assert docs.call("GET", f"/{doc['id']}").json()["doc"]["content"] == doc["content"]
    assert db.get(Organization, owner["org_id"]).agent_turns_in_period == 1


def test_a_cut_or_impossible_request_is_refused(docs, model):
    doc = docs.new(content="x" * 13_000)
    path = f"/{doc['id']}/ask"
    assert docs.call("POST", path, instruction="sửa", mode="all").status_code == 400
    assert docs.call("POST", path, instruction="sửa", mode="part").status_code == 400
    assert docs.call("POST", path, instruction="").status_code == 400
    model.answer, model.tokens = "nửa chừng", 8192
    assert docs.call("POST", path, instruction="viết thêm", mode="insert").status_code == 422
    model.provider = "mock"
    assert docs.call("POST", path, instruction="viết thêm", mode="insert").status_code == 503


def test_sheet_changes_are_checked(docs, model):
    doc = docs.new(kind="sheet", content=_sheet({"A1": {"v": "Giá"}, "A2": {"v": "100"}}))
    model.answer = 'Đây: {"note": "Thêm tổng", "title": " Thu  chi ", "cells": {"$b$2": "=A2*2", "ZZZ9": "x", "A3": null, "C1": 5}, "formats": {"B2:B9": "vnd", "C1": "lạ"}, "bold": ["C1"]}'
    changes = docs.call("POST", f"/{doc['id']}/ask", instruction="thêm tổng").json()["changes"]
    assert changes == {"sheet": "Bán hàng", "note": "Thêm tổng", "title": "Thu chi", "cells": {"B2": {"v": "=A2*2", "f": "vnd"}, "A3": {"v": ""}, "C1": {"v": "5", "b": 1}}}
    assert 'A2="100"' in model.asked["messages"][1]["content"]
    # The live model left every row name as [......] when this stood only in the system message.
    assert "write the usual labels" in model.asked["messages"][1]["content"].split("Request: thêm tổng")[1]
    assert "[......]" not in model.asked["messages"][0]["content"]
    model.answer = "xin lỗi"
    assert docs.call("POST", f"/{doc['id']}/ask", instruction="thêm").status_code == 422


def test_addresses():
    assert live_docs_sheet.position("AZ2000") == (1999, 51) and live_docs_sheet.column_name(51) == "AZ"
    assert live_docs_sheet.position("BA1") is None and live_docs_sheet.position("A2001") is None


def _invite(client, docs, owner, guest, doc, role):
    made = client.post(f"/v1/access/doc/{doc['id']}/people", headers=owner["headers"], json={"role": role, "label": "Hoa"}).json()
    joined = client.post("/v1/access/accept", headers=guest["headers"], json={"token": made["link"].split("#")[1]})
    assert joined.json()["path"] == f"/documents/{doc['id']}"
    return made["person"]["id"]


@pytest.mark.parametrize("role", ["view", "comment"])
def test_an_invited_reader_sees_but_does_not_change(client, docs, owner, other_owner, role):
    doc = docs.new(title="Báo giá", content="abc")
    _invite(client, docs, owner, other_owner, doc, role)
    path, theirs = f"/{doc['id']}", other_owner["headers"]
    seen = docs.call("GET", path, headers=theirs).json()["doc"]
    assert (seen["content"], seen["role"]) == ("abc", role)
    listed = docs.call("GET", headers=theirs).json()["docs"]
    assert [(row["id"], row["from"]) for row in listed] == [(doc["id"], "owner")]
    assert docs.call("POST", f"{path}/export", headers=theirs, format="md").status_code == 200
    assert docs.call("PATCH", path, headers=theirs, content="x", rev=1).status_code == 403
    assert docs.call("PATCH", path, headers=theirs, title="x").status_code == 403
    for method, where in (("GET", "/versions"), ("POST", "/versions"), ("POST", "/ask")):
        assert docs.call(method, path + where, headers=theirs, name="x").status_code == 403, where
    assert client.get(f"/v1/access/doc{path}/people", headers=theirs).status_code == 403
    noted = client.post(f"/v1/access/doc{path}/comments", headers=theirs, json={"text": "sai giá"})
    assert noted.status_code == (200 if role == "comment" else 403)


def test_an_invited_editor_changes_but_does_not_remove(client, docs, owner, other_owner):
    doc = docs.new(content="abc")
    person = _invite(client, docs, owner, other_owner, doc, "edit")
    path, theirs = f"/{doc['id']}", other_owner["headers"]
    assert docs.call("PATCH", path, headers=theirs, content="abcd", rev=1).json()["doc"]["role"] == "edit"
    late = docs.save(doc, "xyz")
    assert late.status_code == 409 and late.json()["detail"]["doc"]["role"] == "owner"
    assert docs.call("PATCH", path, headers=theirs, trashed=True).status_code == 403
    assert docs.call("DELETE", path, headers=theirs).status_code == 403
    client.delete(f"/v1/access/doc{path}/people/{person}", headers=owner["headers"])
    assert docs.call("GET", path, headers=theirs).status_code == 404
    assert docs.call("GET", headers=theirs).json()["docs"] == []


def test_the_trash_hides_a_document_from_guests_and_deleting_ends_the_access(client, docs, db, owner, other_owner):
    from app.shared_access import SharedAccess

    doc = docs.new(content="abc")
    _invite(client, docs, owner, other_owner, doc, "edit")
    path, theirs = f"/{doc['id']}", other_owner["headers"]
    docs.call("PATCH", path, trashed=True)
    assert docs.call("GET", path, headers=theirs).status_code == 404
    assert docs.call("GET", headers=theirs).json()["docs"] == []
    docs.call("PATCH", path, trashed=False)
    assert docs.call("GET", path, headers=theirs).status_code == 200
    docs.call("PATCH", path, trashed=True)
    docs.call("DELETE", path)
    assert db.query(SharedAccess).count() == 0
