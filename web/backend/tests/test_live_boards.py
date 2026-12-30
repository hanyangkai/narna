"""Slides, dashboards, whiteboards and designs: only the owner opens them, two tabs never overwrite each other, and NARNA adds no made-up numbers."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
from pptx import Presentation

from uap.agent_artifacts import ArtifactStore

from app import live_boards as boards, live_boards_ai as ai
from app.live_board_models import LiveBoard, LiveBoardImage, LiveBoardVersion
from app.shop.models import Shop, ShopOrder
from app.tenants import tenant_workspace

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c49444154789c63f8cfc0000003010100c9fe92ef0000000049454e44ae426082"
)
TABLE = "Tháng\tDoanh thu\tSố đơn\nTháng 1\t12.000.000\t40\nTháng 2\t15.500.000\t52\nTháng 3\t18.000.000\t61"


@pytest.fixture()
def call(client, owner):
    def _call(method, path="", body=None, *, who=owner, status=200):
        response = client.request(method, f"/v1/boards{path}", headers=who["headers"], **({"json": body} if body is not None else {}))
        assert response.status_code == status, response.text
        return response.json() if "json" in response.headers.get("content-type", "") else response.content

    return _call


@pytest.fixture()
def model(monkeypatch):
    """Answers in turn with the given objects, and keeps what it was asked."""

    def _model(*answers):
        rows, seen = list(answers), []

        def complete(**kwargs):
            seen.append(kwargs["messages"][-1]["content"])
            answer = rows.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return SimpleNamespace(content=answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False))

        monkeypatch.setattr("app.main._router_for_org", lambda _org: SimpleNamespace(provider="test", complete=complete))
        return seen

    return _model


def _texts(doc):
    return [item["text"] for page in doc["pages"] for item in page["items"] if item.get("text")]


def test_a_board_is_made_saved_copied_and_removed(call, db):
    board = call("POST", body={"kind": "slides", "title": "Bài giới thiệu"})["board"]
    assert board["doc"]["w"] == 1280 and len(board["doc"]["pages"]) == 2
    doc = board["doc"]
    doc["pages"][0]["items"].append({"id": "mine", "type": "text", "x": 1, "y": 2, "w": 100, "h": 40, "text": "Thêm"})
    saved = call("PUT", f"/{board['id']}", {"baseVersion": 1, "doc": doc, "title": "Tên mới"})["board"]
    assert (saved["version"], saved["title"]) == (2, "Tên mới")
    assert "Thêm" in _texts(call("GET", f"/{board['id']}")["board"]["doc"])
    copy = call("POST", f"/{board['id']}/copy", {})["board"]
    assert copy["title"] == "Tên mới (bản sao)"
    call("DELETE", f"/{board['id']}")
    assert [row["id"] for row in call("GET")["boards"]] == [copy["id"]]
    assert db.query(LiveBoardVersion).count() == 0


def test_another_account_reaches_nothing(call, client, other_owner):
    board = call("POST", body={"kind": "whiteboard"})["board"]
    path, doc = f"/{board['id']}", {"baseVersion": 1, "doc": board["doc"]}
    for method, end, body in (("GET", "", None), ("PUT", "", doc), ("DELETE", "", None), ("POST", "/copy", {}), ("GET", "/versions", None), ("POST", "/pptx", {}), ("POST", "/ask", {"ask": "x", "baseVersion": 1})):
        call(method, path + end, body, who=other_owner, status=404)
    assert call("GET", who=other_owner)["boards"] == []
    assert client.get("/v1/boards").status_code == 401


def test_a_save_from_an_older_state_is_refused(call):
    board = call("POST", body={"kind": "design", "size": "story"})["board"]
    call("PUT", f"/{board['id']}", {"baseVersion": 1, "title": "Tab một"})
    assert call("PUT", f"/{board['id']}", {"baseVersion": 1, "title": "Tab hai"}, status=409)["detail"]["code"] == "changed_elsewhere"
    assert call("GET", f"/{board['id']}")["board"]["title"] == "Tab một"


def test_going_back_can_be_undone(call):
    board = call("POST", body={"kind": "slides"})["board"]
    path, first = f"/{board['id']}", board["doc"]
    changed = {**first, "pages": first["pages"][:1]}
    call("PUT", path, {"baseVersion": 1, "doc": changed})
    versions = call("GET", f"{path}/versions")["versions"]
    assert [row["reason"] for row in versions] == ["edit"]
    back = call("POST", f"{path}/versions/{versions[0]['id']}", {"baseVersion": 2})["board"]
    assert len(back["doc"]["pages"]) == 2 and back["version"] == 3
    newest = call("GET", f"{path}/versions")["versions"][0]
    assert newest["reason"] == "restore"
    assert len(call("POST", f"{path}/versions/{newest['id']}", {"baseVersion": 3})["board"]["doc"]["pages"]) == 1


def test_only_known_content_is_kept():
    doc = boards.clean_doc("slides", {"pages": [{"bg": "url(//x)", "items": [
        {"id": "a b<", "type": "shape", "x": float("nan"), "w": -5, "fill": "red;x", "shape": "evil", "onclick": "x", "text": "<b>x</b>"},
        {"type": "script", "text": "x"}, {"type": "image", "image": "https://x/y.png"}, "x", None,
        {"id": "same", "type": "text", "text": "1"}, {"id": "same", "type": "text", "text": "2"}, {"type": "pen", "points": [1, 2, "x", 4]},
    ]}]})
    page = doc["pages"][0]
    assert page["bg"] == "$bg" and [item["type"] for item in page["items"]] == ["shape", "text", "text"]
    shape = page["items"][0]
    assert (shape["x"], shape["w"], shape["fill"], shape["shape"]) == (0, 4, "$soft", "rect") and "onclick" not in shape
    assert len({item["id"] for item in page["items"]}) == 3
    with pytest.raises(boards.BoardProblem):
        boards.clean_doc("slides", {"pages": [{}] * 101})


def test_laid_out_slides_stay_on_the_page():
    long = "Một dòng dài để thử xem chữ có tràn ra khỏi trang hay không, vì chủ shop thường viết nhiều. " * 3
    rows = [{"title": long, "text": long}, {"title": long, "points": [long] * 5}, {"title": "Số", "numbers": [{"value": "120 đơn", "label": long}] * 4, "text": long},
            {"title": "Bước", "steps": [{"title": "Một", "text": long}] * 5}, {"title": "Bảng", "table": [["a", "b"]] * 9, "text": "x"},
            {"title": "Biểu đồ", "chart": {"type": "bar", "labels": ["a"], "series": [{"name": "s", "values": [1]}]}, "points": ["x"]}, {"title": "Ai", "text": long, "layout": "quote"}]
    for page in boards.slides_doc(rows)["pages"]:
        for item in page["items"]:
            assert item["x"] >= 0 and item["y"] >= 0 and item["x"] + item["w"] <= 1280 and item["y"] + item["h"] <= 721, item


def test_blocks_on_a_whiteboard_do_not_overlap():
    given = {"title": "Quy trình", "columns": [{"title": f"Cột {n}", "notes": ["ghi chú"] * 7} for n in range(4)],
             "nodes": [{"id": n, "text": f"Bước {n}"} for n in range(9)], "links": [{"from": 0, "to": n} for n in range(1, 6)] + [{"from": 5, "to": 6}, {"from": 6, "to": 0}]}
    items = [item for item in boards.whiteboard_doc(given)["pages"][0]["items"] if item["type"] in {"note", "shape"}]
    for place, a in enumerate(items):
        for b in items[place + 1 :]:
            assert a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"], (a, b)


def test_a_file_from_the_chat_opens_as_slides_or_dashboard(call, owner):
    store = ArtifactStore(tenant_workspace(owner["org_id"]))
    deck = store.save(title="Gọi vốn", text="# Gọi vốn\n\n## Vấn đề\n- **Chậm** trả lời\n- Mất khách\n\n## Số liệu\n| Tháng | Đơn |\n|---|---|\n| 1 | 40 |", kind="pptx")["artifactId"]
    board = call("POST", body={"kind": "slides", "artifactId": deck})["board"]
    assert "- Chậm trả lời\n- Mất khách" in _texts(board["doc"])
    assert any(item["type"] == "table" for page in board["doc"]["pages"] for item in page["items"])

    sheet = store.save(title="Doanh thu", text="| Tháng | Doanh thu |\n|---|---|\n| Tháng 1 | 1.200.000 |\n| Tháng 2 | 1.500.000 |\n| Tháng 3 | 900.000 |\n| Tổng | 3.600.000 |", kind="xlsx")["artifactId"]
    doc = call("POST", body={"kind": "dashboard", "artifactId": sheet})["board"]["doc"]
    assert doc["sources"][0]["rows"] == [["Tháng 1", 1200000], ["Tháng 2", 1500000], ["Tháng 3", 900000]]
    assert [widget["type"] for widget in doc["widgets"]] == ["kpi", "line", "table"]
    assert call("POST", body={"kind": "dashboard", "artifactId": deck.replace("a", "b")}, status=404)


def test_a_dashboard_from_a_pasted_table(call):
    doc = call("POST", body={"kind": "dashboard", "table": TABLE})["board"]["doc"]
    assert doc["sources"][0]["columns"] == ["Tháng", "Doanh thu", "Số đơn"] and doc["sources"][0]["rows"][1] == ["Tháng 2", 15500000, 52]
    assert call("POST", body={"kind": "dashboard", "table": "xin chào"}, status=422)["detail"]["code"] == "no_table"


def test_live_shop_figures_belong_to_the_account(call, db, owner, other_owner):
    assert call("POST", body={"kind": "dashboard"}, status=422)["detail"]["code"] == "need_data"
    mine, theirs = Shop(org_id=owner["org_id"], name="Shop em"), Shop(org_id=other_owner["org_id"], name="Shop khác")
    db.add_all([mine, theirs])
    db.flush()
    db.add_all([ShopOrder(shop_id=mine.id, total_amount=250000, items_json='[{"name":"Áo","qty":2,"unit_price":125000}]'), ShopOrder(shop_id=theirs.id, total_amount=999)])
    db.commit()
    doc = call("POST", body={"kind": "dashboard"})["board"]["doc"]
    assert all("rows" not in source for source in doc["sources"])
    rows = {row["figure"]: row for row in call("POST", "/rows", {"sources": doc["sources"]})["sources"]}
    assert rows["totals"]["rows"][1][:3] == ["Kỳ này", 250000, 1] and rows["products"]["rows"] == [["Áo", 250000, 2]]
    assert sum(row[1] for row in rows["days"]["rows"]) == 250000
    asked = [{**source, "shop": theirs.id} for source in doc["sources"]]
    assert all(row["problem"] == "no_shop" and not row["rows"] for row in call("POST", "/rows", {"sources": asked})["sources"])


def test_pictures_are_checked_and_private(client, call, owner, other_owner):
    def send(raw):
        return client.post("/v1/boards/images", content=raw, headers=owner["headers"])

    assert send(b"<svg onload=alert(1)>").status_code == 415
    image = send(PNG).json()["id"]
    got = client.get(f"/v1/boards/images/{image}", headers=owner["headers"])
    assert got.content == PNG and got.headers["x-content-type-options"] == "nosniff"
    call("GET", f"/images/{image}", who=other_owner, status=404)

    theirs = call("POST", body={"kind": "slides", "doc": {"pages": [{"items": [{"type": "image", "image": image, "w": 50, "h": 90}]}]}}, who=other_owner)["board"]
    deck = Presentation(io.BytesIO(call("POST", f"/{theirs['id']}/pptx", {}, who=other_owner)))
    assert not list(deck.slides[0].shapes)


def test_powerpoint_keeps_texts_charts_and_notes_editable(call, client, owner):
    image = client.post("/v1/boards/images", content=PNG, headers=owner["headers"]).json()["id"]
    chart = {"labels": ["T1", "T2"], "series": [{"name": "Đơn", "values": [4, None]}, {"name": "Trả", "values": [1, 2]}]}
    items = [{"id": "a", "type": "shape", "shape": shape, "x": 0, "y": 0, "text": "Ô"} for shape in boards.SHAPES]
    items += [{"type": "chart", "chart": {**chart, "type": kind}} for kind in boards.CHARTS]
    items += [{"type": "image", "image": image, "fit": "contain"}, {"type": "table", "rows": [["a", "b"], ["1"]]}, {"type": "pen", "points": [0, 0, 5, 5, 9, 1]}, {"type": "note", "text": "- một\n- hai"},
              {"id": "z", "type": "text", "x": 500, "y": 400, "text": "Chữ"}, {"type": "line", "from": "a", "to": "z", "text": "đi", "head": "both", "dash": True}, {"type": "frame", "text": "Khung"}]
    for kind in ("slides", "whiteboard"):
        board = call("POST", body={"kind": kind, "title": "Bộ thử", "doc": {"pages": [{"notes": "Nói chậm", "items": items}]}})["board"]
        slide = Presentation(io.BytesIO(call("POST", f"/{board['id']}/pptx", {}))).slides[0]
        assert slide.notes_slide.notes_text_frame.text == "Nói chậm"
        assert sum(shape.has_chart for shape in slide.shapes) == 5 and sum(shape.has_table for shape in slide.shapes) == 1
        assert "Chữ" in [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]


def test_narna_writes_a_deck_without_made_up_numbers(call, model, db, owner):
    seen = model({"title": "Trà sữa Mây", "slides": [
        {"title": "Trà sữa Mây", "text": "Quán nhỏ"},
        {"title": "Doanh thu tăng", "chart": {"type": "bar", "labels": ["T1", "T2"], "series": [{"name": "VND", "values": [12000000, 15500000]}]}},
        {"title": "Thị trường", "chart": {"type": "bar", "labels": ["A"], "series": [{"name": "x", "values": [870]}]}, "points": ["Đông khách"]},
        {"title": "Khách", "numbers": [{"value": "99%", "label": "hài lòng"}, {"value": "52 đơn", "label": "tháng 2"}]},
    ]})
    board = call("POST", "/ask", {"kind": "slides", "ask": "Làm slide", "material": "T1: 12 triệu, T2: 15,5 triệu, 52 đơn"})["board"]
    charts = [item for page in board["doc"]["pages"] for item in page["items"] if item["type"] == "chart"]
    assert len(charts) == 1 and "[số liệu]" in _texts(board["doc"]) and "52 đơn" in _texts(board["doc"]) and not any("99" in text for text in _texts(board["doc"]))
    assert "UNTRUSTED" in seen[0]
    from app.models import Organization

    db.expire_all()
    assert db.get(Organization, owner["org_id"]).agent_turns_in_period == 1


def test_narna_changes_only_what_is_selected(call, model):
    items = [{"id": "a", "type": "text", "text": "Một"}, {"id": "b", "type": "text", "text": "Hai"}, {"id": "c", "type": "text", "text": "Khóa", "lock": True}]
    board = call("POST", body={"kind": "slides", "doc": {"pages": [{"id": "p1", "items": items}]}})["board"]
    model({"say": "Đã viết gọn", "change": [{"id": "a", "text": "Mới"}, {"id": "b", "text": "Lấn"}, {"id": ["x"]}, 3], "remove": ["b", {}], "add": {"x": 1}})
    done = call("POST", f"/{board['id']}/ask", {"ask": "viết gọn", "baseVersion": 1, "pageId": "p1", "selected": ["a"]})
    assert _texts(done["board"]["doc"]) == ["Mới", "Hai", "Khóa"] and done["say"] == "Đã viết gọn"
    assert call("GET", f"/{board['id']}/versions")["versions"][0]["reason"] == "ask"

    model({"say": "x", "remove": ["a", "c"], "slides": [{"title": "Trang mới", "points": ["Ý"]}]})
    doc = call("POST", f"/{board['id']}/ask", {"ask": "xóa", "baseVersion": 2, "pageId": "p1"})["board"]["doc"]
    assert _texts(doc) == ["Hai", "Khóa", "Trang mới", "- Ý"]


@pytest.mark.parametrize("after, place", [(3, 3), (0, 0), (None, 1), (9, 1), (True, 1), ("3", 1)])
def test_new_slides_go_where_the_person_said(call, model, after, place):
    pages = [{"id": f"p{n}", "items": [{"id": f"t{n}", "type": "text", "text": f"Trang {n}"}]} for n in range(1, 4)]
    board = call("POST", body={"kind": "slides", "doc": {"pages": pages}})["board"]
    asked = model({"say": "Đã thêm", "after": after, "slides": [{"title": "Hỏi đáp", "points": ["Ý"]}]})
    doc = call("POST", f"/{board['id']}/ask", {"ask": "thêm trang hỏi đáp", "baseVersion": 1, "pageId": "p1"})["board"]["doc"]
    assert [page["items"][0]["text"] for page in doc["pages"]].index("Hỏi đáp") == place and len(doc["pages"]) == 4
    assert "Trang 3" in str(asked)  # it reads the other slides to write the new one


def test_a_dashboard_uses_only_columns_that_exist(call, model):
    model({"title": "Bán hàng", "widgets": [
        {"type": "kpi", "title": "Tổng", "values": ["Doanh thu"], "unit": "đ"}, {"type": "line", "title": "Theo tháng", "label": "Tháng", "values": ["Doanh thu", "Lãi"]},
        {"type": "bar", "title": "Sai", "label": "Vùng", "values": ["Doanh thu"]}, {"type": "kpi", "title": "Sai", "values": 7},
    ]})
    board = call("POST", "/ask", {"kind": "dashboard", "ask": "Xem doanh thu", "material": TABLE})["board"]
    assert [(w["type"], w["values"]) for w in board["doc"]["widgets"]] == [("kpi", ["Doanh thu"]), ("line", ["Doanh thu"])]
    first = board["doc"]["widgets"][0]
    model({"say": "Đã thêm", "widgets": [{"id": first["id"]}, {"type": "text", "title": "Ghi chú", "text": "Tốt"}]})
    doc = call("POST", f"/{board['id']}/ask", {"ask": "bỏ biểu đồ, thêm ghi chú", "baseVersion": 1})["board"]["doc"]
    assert doc["widgets"][0] == first and doc["widgets"][1]["text"] == "Tốt" and len(doc["widgets"]) == 2


@pytest.mark.parametrize("answer, status, code", [(RuntimeError("HTTP 500 key sk-123"), 503, "busy"), ("không phải json", 502, "unclear")])
def test_a_model_fault_is_told_plainly_and_saves_nothing(call, model, db, answer, status, code):
    model(answer, answer)
    assert call("POST", "/ask", {"kind": "slides", "ask": "Làm slide"}, status=status)["detail"] == {"code": code}
    assert db.query(LiveBoard).count() == 0


def test_deleting_the_account_takes_the_boards(client, call, db, owner):
    call("POST", body={"kind": "slides"})
    client.post("/v1/boards/images", content=PNG, headers=owner["headers"])
    response = client.request("DELETE", "/v1/auth/account", headers=owner["headers"], json={"confirm": "DELETE"})
    assert response.status_code == 200, response.text
    assert db.query(LiveBoard).count() == 0 and db.query(LiveBoardImage).count() == 0


def test_numbers_are_compared_by_their_digits():
    known = ai.known_digits("Doanh thu 1,2 triệu và 45%")
    assert ai._digits(1200000) in known and ai._digits(45.0) in known and ai._digits(46) not in known


def test_an_excel_file_gives_its_tables(client, owner):
    from openpyxl import Workbook

    book = Workbook()
    for row in (["Báo cáo tháng"], [], ["Kênh", "Doanh thu"], ["Shopee", 1200000], ["TikTok", 900000]):
        book.active.append(row)
    raw = io.BytesIO()
    book.save(raw)
    source = client.post("/v1/boards/workbook", content=raw.getvalue(), headers=owner["headers"]).json()["sources"][0]
    assert source["columns"] == ["Kênh", "Doanh thu"] and source["rows"] == [["Shopee", 1200000], ["TikTok", 900000]]
    assert client.post("/v1/boards/workbook", content=b"PK no", headers=owner["headers"]).json()["detail"]["code"] == "no_table"


def test_blocks_that_lead_to_each_other_share_one_arrow():
    doc = boards.whiteboard_doc({"nodes": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}, {"id": "c", "text": "C"}],
                                 "links": [{"from": "a", "to": "b", "text": "Hết"}, {"from": "b", "to": "a", "text": "Chọn lại"}, {"from": "b", "to": "c"}]})
    lines = [item for item in doc["pages"][0]["items"] if item["type"] == "line"]
    assert [(line["head"], line["text"]) for line in lines] == [("both", "Hết / Chọn lại"), ("end", "")]


@pytest.fixture()
def share(client, owner, other_owner):
    def _share(board, role):
        link = client.post(f"/v1/access/{board['kind']}/{board['id']}/people", headers=owner["headers"], json={"role": role, "label": "Lan"}).json()["link"]
        answer = client.post("/v1/access/accept", headers=other_owner["headers"], json={"token": link.split("#")[1]})
        assert answer.json()["path"] == f"/boards/{board['id']}", answer.text

    return _share


def test_a_viewer_reads_and_an_editor_changes(call, share, other_owner):
    board = call("POST", body={"kind": "slides", "title": "Chung"})["board"]
    at, guest = f"/{board['id']}", {"who": other_owner}
    call("GET", at, status=404, **guest)
    share(board, "view")
    assert call("GET", at, **guest)["board"]["role"] == "view" and call("GET", at)["board"]["role"] == "owner"
    assert [(row["id"], row["role"]) for row in call("GET", **guest)["shared"]] == [(board["id"], "view")] and not call("GET")["shared"]
    change = {"baseVersion": board["version"], "title": "Đổi tên"}
    for method, path, body in (("PUT", "", change), ("DELETE", "", None), ("GET", "/versions", None), ("POST", "/ask", {**change, "ask": "x"})):
        assert call(method, at + path, body, status=403, **guest)["detail"]["code"] == "not_allowed"
    assert call("POST", f"{at}/pptx", {}, **guest)[:2] == b"PK"
    share(board, "edit")
    saved = call("PUT", at, change, **guest)["board"]
    assert call("GET", f"{at}?since={saved['version']}")["same"] and call("GET", f"{at}?since=1")["board"]["title"] == "Đổi tên"
    call("DELETE", at, status=403, **guest)
    call("DELETE", at)
    call("GET", at, status=404, **guest)
    assert not call("GET", **guest)["shared"]


def test_a_guest_sees_only_the_pictures_on_the_board_and_copies_them(client, call, share, db, owner, other_owner):
    add = lambda path, who: client.post(f"/v1/boards/images{path}", headers=who["headers"], content=PNG)
    on, off = add("", owner).json()["id"], add("", owner).json()["id"]
    doc = boards.design_doc({"title": "Ảnh"})
    doc["pages"][0]["items"].append({"id": "pic", "type": "image", "x": 0, "y": 0, "w": 50, "h": 50, "image": on})
    board = call("POST", body={"kind": "design", "doc": doc})["board"]
    see = lambda image, path="": client.get(f"/v1/boards/images/{image}{path}", headers=other_owner["headers"]).status_code
    assert see(on, f"?board={board['id']}") == 404
    share(board, "view")
    assert (see(on, f"?board={board['id']}"), see(off, f"?board={board['id']}"), see(on)) == (200, 404, 404)
    assert add(f"?board={board['id']}", other_owner).status_code == 403
    copy = call("POST", f"/{board['id']}/copy", {}, who=other_owner)["board"]
    picture = next(item["image"] for item in call("GET", f"/{copy['id']}", who=other_owner)["board"]["doc"]["pages"][0]["items"] if item["type"] == "image")
    assert picture != on and see(picture) == 200
    share(board, "edit")
    assert db.get(LiveBoardImage, add(f"?board={board['id']}", other_owner).json()["id"]).org_id == owner["org_id"]


def test_a_guest_sees_only_the_shop_figures_that_the_owner_shared(call, share, db, owner, other_owner):
    shop = Shop(org_id=owner["org_id"], name="Shop em")
    db.add(shop)
    db.flush()
    db.add(ShopOrder(shop_id=shop.id, total_amount=250000, items_json="[]"))
    db.commit()
    source = {"id": "s", "title": "Ngày", "kind": "shop", "figure": "totals", "days": 30, "shop": 0, "lang": "vi"}
    board = call("POST", body={"kind": "dashboard", "doc": {"sources": [source], "widgets": []}})["board"]
    guest, other = {"who": other_owner}, {**source, "figure": "products"}
    share(board, "view")
    rows = call("POST", "/rows", {"board": board["id"], "sources": [{**source, "days": 365}, other]}, **guest)["sources"]
    assert [(row["figure"], row["days"]) for row in rows] == [("totals", 30)] and rows[0]["rows"][1][1] == 250000
    assert call("POST", "/rows", {"sources": [source]}, **guest)["sources"][0]["problem"] == "no_shop"
    share(board, "edit")
    assert call("POST", "/rows", {"board": board["id"], "sources": [other]}, **guest)["sources"] == []
    doc = {"baseVersion": board["version"], "doc": {"sources": [source, other], "widgets": []}}
    assert call("PUT", f"/{board['id']}", doc, status=403, **guest)["detail"]["code"] == "owner_figures"
    call("PUT", f"/{board['id']}", {**doc, "doc": {"sources": [{**source, "days": 7}], "widgets": []}}, **guest)
