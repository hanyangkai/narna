"""Filling a form on another site. The real-browser tests use a form on this machine and never contact a real business."""

from __future__ import annotations

import http.server
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from uap import form_fill, public_proxy
from uap.form_fill import FormProblem, clean_values, form_link, page_has_form, simple_values, suggest_values


def _field(field_id: str, label: str, kind: str = "text", options: list[str] | None = None) -> dict:
    return {"id": field_id, "label": label, "type": kind, "options": options or [], "required": False, "max": 0, "consent": False}


FIELDS = [
    _field("0", "Họ tên"), _field("1", "Số điện thoại", "tel"), _field("2", "Email", "email"),
    _field("3", "Dịch vụ", "select", ["Cắt tóc", "Gội đầu"]), _field("4", "Ngày", "date"), _field("5", "Ghi chú", "textarea"), _field("6", "Tôi đồng ý", "checkbox"),
]
DETAILS = "Lan, 0901 234 567, cắt tóc sáng thứ Bảy"


@pytest.mark.parametrize(("message", "url"), [
    ("Đặt lịch giúp anh ở https://salon.vn/dat-lich, sáng mai", "https://salon.vn/dat-lich"),
    ("điền giúp em form này https://a.vn/lien-he?x=1.", "https://a.vn/lien-he?x=1"),
    ("book a table here https://a.vn/book for 4", "https://a.vn/book"),
    ("tóm tắt bài này https://a.vn/dat-lich", ""),
    ("đặt lịch cắt tóc sáng mai", ""),
    ("điền form https://user:pw@a.vn/", ""),
])
def test_only_a_link_with_a_request_opens_a_form(message, url):
    assert form_link(message) == url


def test_page_with_a_contact_form_is_noticed():
    assert page_has_form('<form id="contact"><input name="ten"><input type="tel" name="p"></form>')
    assert not page_has_form('<form class="search-form"><input name="q"><input name="phone"></form>')
    assert not page_has_form('<form><input name="email"><input type="submit"></form>')
    assert not page_has_form('<form><input name="email"><input type="password"></form>')


def test_values_fit_their_field():
    assert clean_values(FIELDS, {"0": " Lan ", "3": "Nhuộm", "4": "mai", "5": "", "6": "yes", "9": "x"}) == {"0": "Lan"}
    assert clean_values(FIELDS, {"3": "Cắt tóc", "4": "2026-12-28", "6": True}) == {"3": "Cắt tóc", "4": "2026-12-28", "6": True}


def _router(text: str) -> SimpleNamespace:
    return SimpleNamespace(complete=lambda **_kwargs: SimpleNamespace(content=text))


def test_model_cannot_add_a_contact_or_a_consent():
    answer = '```json\n{"0": "Lan", "1": "0999888777", "2": "lan@gmail.com", "3": "Cắt tóc", "4": "2026-12-28", "5": "Cắt tóc sáng thứ Bảy", "6": true}\n```'
    assert suggest_values(FIELDS, DETAILS, _router(answer), "Saturday 2026-12-26") == {
        "0": "Lan", "1": "0901234567", "3": "Cắt tóc", "4": "2026-12-28", "5": "Cắt tóc sáng thứ Bảy",
    }


def test_a_failed_model_still_leaves_the_plain_values():
    assert suggest_values(FIELDS, DETAILS, _router("sorry"), "today") == simple_values(FIELDS, DETAILS) == {"1": "0901234567", "5": DETAILS}


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "::ffff:127.0.0.1", "0.0.0.0", "100.64.0.1"])
def test_internal_addresses_are_refused(host):
    with pytest.raises(ValueError):
        public_proxy.public_addresses(host, 80)


def test_a_name_with_one_internal_address_is_refused(monkeypatch):
    monkeypatch.setattr(public_proxy.socket, "getaddrinfo", lambda *_a, **_k: [(2, 1, 6, "", ("8.8.8.8", 80)), (2, 1, 6, "", ("127.0.0.1", 80))])
    with pytest.raises(ValueError):
        public_proxy.public_addresses("a.vn", 80)


PAGE = """<!doctype html><meta charset=utf-8><title>Salon</title><form role=search><input name=q><input name=r></form>
<form method=post action=/ok><label>Họ tên *<input name=ten required></label><label>Điện thoại<input type=tel name=phone required></label>
<label>Dịch vụ<select name=dv><option value="">Chọn</option><option value=1>Cắt tóc</option></select></label>
<p>Buổi</p><label><input type=radio name=buoi value=s>Sáng</label><label><input type=radio name=buoi value=c>Chiều</label>
<label><input type=checkbox name=ag required>Tôi đồng ý điều khoản</label><button type=button>Hủy</button><button>Đặt lịch</button></form><p id=e></p>"""
PAGES = {
    "/book": PAGE,
    "/pay": PAGE.replace("Đặt lịch", "Thanh toán"),
    "/robot": PAGE + "<div class=g-recaptcha></div>",
    "/password": PAGE.replace("name=ten", "type=password name=ten"),
    "/broken": PAGE.replace("/ok", "/bad"),
    "/full": PAGE.replace("method=post action=/ok", "onsubmit=\"event.preventDefault();e.textContent='Hết chỗ'\""),
    "/ajax": PAGE.replace("method=post action=/ok", "onsubmit=\"event.preventDefault();fetch('/ok',{method:'POST',body:new URLSearchParams(new FormData(this))}).then(()=>alert('Cảm ơn'))\""),
    "/none": "<p>Hi</p>",
}


class _Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        return

    def _answer(self, text: str, status: int = 200) -> None:
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._answer(PAGES.get(self.path, ""), 200 if self.path in PAGES else 404)

    def do_POST(self) -> None:
        self.server.received.append(parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self._answer("Đã nhận lịch" if self.path == "/ok" else "Lỗi", 200 if self.path == "/ok" else 500)


@pytest.fixture()
def site(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    server.received = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port, real = server.server_address[1], public_proxy.public_addresses
    monkeypatch.setattr(public_proxy, "PORTS", {port})
    monkeypatch.setattr(public_proxy, "public_addresses", lambda host, number: ["127.0.0.1"] if host == "site.test" else real(host, number))
    server.url = f"http://site.test:{port}"
    yield server
    server.shutdown()


def test_the_hosted_service_opens_public_names_only(site, monkeypatch):
    monkeypatch.setenv("UAP_TENANT_ROOT", "/tmp/t")
    monkeypatch.setenv("no_proxy", "127.0.0.1,169.254.169.254,localhost")  # must not open a way around the check
    assert "Salon" in public_proxy.open_url(f"{site.url}/book", 10).read().decode()
    for url in (f"http://127.0.0.1:{site.server_address[1]}/book", "http://169.254.169.254/latest", "http://site.test:22/"):
        with pytest.raises(OSError):
            public_proxy.open_url(url, 10)


@pytest.fixture()
def browser(monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    path = "/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None
    with playwright.sync_playwright() as probe:
        if not path and not Path(probe.chromium.executable_path).exists():
            pytest.skip("no browser on this machine")
    monkeypatch.setattr(form_fill, "_launch", lambda pw: pw.chromium.launch(executable_path=path, args=public_proxy.proxy_args()))


VALUES = {"0": "Lan", "1": "0901234567", "2": "Cắt tóc", "3": "Sáng", "4": True}


def test_browser_reads_then_sends_what_the_person_saw(site, browser):
    found = form_fill.read_form(f"{site.url}/book")
    assert [row["label"] for row in found["fields"]] == ["Họ tên *", "Điện thoại", "Dịch vụ", "Buổi", "Tôi đồng ý điều khoản"]
    assert (found["title"], found["button"], found["blocked"], site.received) == ("Salon", "Đặt lịch", "", [])
    with pytest.raises(FormProblem) as missing:
        form_fill.send_form(f"{site.url}/book", found["fields"], {**VALUES, "4": ""}, found["signature"])
    assert missing.value.code == "missing" and site.received == []
    done = form_fill.send_form(f"{site.url}/book", found["fields"], VALUES, found["signature"])
    assert (done["state"], done["reply"], bool(done["shot"])) == ("sent", "Đã nhận lịch", True)
    assert site.received == [{"ten": ["Lan"], "phone": ["0901234567"], "dv": ["1"], "buoi": ["s"], "ag": ["on"]}]


def test_browser_reports_what_the_site_did(site, browser):
    fields = form_fill.read_form(f"{site.url}/book")
    send = lambda path: form_fill.send_form(site.url + path, fields["fields"], VALUES, fields["signature"])  # noqa: E731
    assert send("/broken")["state"] == "unsure"
    assert (send("/ajax")["reply"], len(site.received)) == ("Cảm ơn", 2)
    with pytest.raises(FormProblem) as full:
        send("/full")
    assert (full.value.code, full.value.detail, len(site.received)) == ("not_sent", "Hết chỗ", 2)


def test_browser_leaves_money_secrets_and_robot_checks_to_the_person(site, browser):
    assert [form_fill.read_form(site.url + path)["blocked"] for path in ("/pay", "/robot", "/password")] == ["payment", "robot", "secret"]
    found = form_fill.read_form(f"{site.url}/pay")
    with pytest.raises(FormProblem):
        form_fill.send_form(f"{site.url}/pay", found["fields"], VALUES, found["signature"])
    for url in (f"{site.url}/none", f"http://127.0.0.1:{site.server_address[1]}/book"):
        with pytest.raises(FormProblem):
            form_fill.read_form(url)
    assert site.received == []
