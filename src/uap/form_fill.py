"""Fill a booking or contact form on another site for a person, and send it only when they say so.

Reading and sending are two separate visits. The first one lists the fields. The person checks and edits every value.
The second one opens the page again, checks that the form is the same, types exactly those values, and presses the
form's button once. Forms that take money, passwords, or card numbers, and pages with a robot check, are never sent.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from typing import Any
from urllib.parse import unquote_plus, urlparse

from .text_fold import fold
from .untrusted import fence_untrusted

MAX_FIELDS = 40
_browsers = threading.BoundedSemaphore(2)

_PAYS = re.compile(
    r"\b(?:thanh toan|dat coc|chuyen khoan|mua ngay|dat hang|so the|the tin dung|ngay het han the|cvv|cvc|card number|credit card|"
    r"checkout|place order|pay(?:ment)?|purchase|buy now)\b"
)
_SECRET = re.compile(r"\b(?:mat khau|password|otp|ma xac (?:thuc|minh)|ma pin|so tai khoan|bank account|cccd|cmnd|can cuoc|ho chieu|passport)\b")
_CONSENT = re.compile(r"\b(?:dong y|chap nhan|dieu khoan|chinh sach|agree|accept|terms|privacy|consent)\b")

# Marks the best form on the page and describes it. Everything it returns is the site's own text.
_READ = r"""
() => {
  const seen = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const tidy = (text) => (text || '').replace(/\s+/g, ' ').trim().slice(0, 160);
  const skip = new Set(['hidden', 'submit', 'button', 'image', 'reset']);
  const controls = (form) => [...form.elements].filter((el) => /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && !skip.has(el.type) && !el.disabled);
  // A site may draw its own box over the real select, checkbox, or radio.
  const shown = (el) => seen(el) || (/^(select-one|checkbox|radio)$/.test(el.type) && el.parentElement && seen(el.parentElement));
  const caption = (el) => {
    const own = [...(el.labels || [])].map((l) => { const c = l.cloneNode(true); c.querySelectorAll('select,textarea,option').forEach((x) => x.remove()); return c.textContent; }).join(' ');
    if (tidy(own)) return tidy(own);
    const by = (el.getAttribute('aria-labelledby') || '').split(/\s+/).map((id) => id && document.getElementById(id)?.textContent || '').join(' ');
    return tidy(el.getAttribute('aria-label') || by || el.placeholder || el.title);
  };
  const near = (el) => {
    for (let node = el, i = 0; node && node.tagName !== 'FORM' && i < 4; node = node.parentElement, i += 1) {
      for (let prev = node.previousSibling; prev; prev = prev.previousSibling) {
        if (prev.nodeType === 1 && (prev.matches('input,select,textarea') || prev.querySelector('input,select,textarea'))) return '';
        if (tidy(prev.textContent)) return tidy(prev.textContent);
      }
    }
    return '';
  };
  const forms = [...document.forms].filter((f) => f.getAttribute('role') !== 'search' && !/comment|search|newsletter|login/i.test(`${f.id} ${f.className?.baseVal ?? f.className}`))
    .map((form) => ({ form, fields: controls(form).filter(shown) })).filter((row) => row.fields.length > 1)
    .sort((a, b) => b.fields.length - a.fields.length);
  if (!forms.length) return null;
  const { form, fields } = forms[0];
  document.querySelectorAll('[data-narna]').forEach((el) => el.removeAttribute('data-narna'));
  form.setAttribute('data-narna', 'form');
  const out = [], groups = {};
  fields.forEach((el) => {
    if (el.type === 'radio') {
      const key = el.name || 'radio';
      if (!groups[key]) { groups[key] = { type: 'radio', name: key, label: near(el) || key, required: false, options: [] }; out.push(groups[key]); }
      const id = out.indexOf(groups[key]);
      el.setAttribute('data-narna', `${id}-${groups[key].options.length}`);
      groups[key].options.push(caption(el) || el.value);
      groups[key].required = groups[key].required || el.required;
      return;
    }
    el.setAttribute('data-narna', String(out.length));
    out.push({
      type: el.tagName === 'TEXTAREA' ? 'textarea' : el.tagName === 'SELECT' ? (el.multiple ? 'multiple' : 'select') : el.type,
      name: el.name || el.id || '', auto: el.autocomplete || '', label: caption(el) || near(el) || el.name || '',
      required: el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(caption(el)), max: el.maxLength > 0 ? el.maxLength : 0,
      options: el.tagName === 'SELECT' ? [...el.options].filter((o) => o.value !== '' && !o.disabled).map((o) => tidy(o.textContent)).slice(0, 80) : [],
    });
  });
  const button = [...form.querySelectorAll('button,input[type=submit],input[type=image]')].filter((b) => (b.tagName === 'BUTTON' ? b.type === 'submit' : true) && seen(b))[0]
    || [...form.querySelectorAll('button,[role=button]')].filter(seen).pop();
  if (button) button.setAttribute('data-narna', 'send');
  const robot = document.querySelector('iframe[src*="recaptcha"],iframe[src*="hcaptcha"],iframe[src*="challenges.cloudflare"],.g-recaptcha,.h-captcha,.cf-turnstile,script[src*="recaptcha/"],script[src*="hcaptcha.com"],script[src*="turnstile"]')
    || form.querySelector('img[src*="captcha"],input[name*="captcha" i]');
  return { fields: out, button: button ? tidy(button.textContent || button.value || button.getAttribute('aria-label')) : '', hasButton: !!button, robot: !!robot };
}
"""
_INVALID = "() => { const f = document.querySelector('form[data-narna=form]'); return f ? [...f.elements].filter((e) => e.willValidate && !e.validity.valid).map((e) => (e.labels?.[0]?.textContent || e.placeholder || e.name || '').trim().slice(0, 80)) : []; }"
_SET_SELECT = "(el, text) => { const o = [...el.options].find((x) => x.textContent.replace(/\\s+/g, ' ').trim().slice(0, 160) === text); if (!o) return false; el.value = o.value; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }"


class FormProblem(RuntimeError):
    """A reason the person can act on. code is one of: busy, no_browser, no_page, no_form, changed, missing, not_sent."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


def valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not parsed.username and len(url) <= 600
    except ValueError:
        return False


def form_link(message: str) -> str:
    """The link in a message that asks to fill in a form or book on that page, or an empty string."""
    found = re.search(r"https?://[^\s<>\"']+", str(message or ""))
    if not found or len(message) > 2000:
        return ""
    text = fold(str(message).replace(found[0], " "))
    asks = re.search(r"\b(?:dien (?:giup |ho |cho |vao )*(?:anh |chi |em |minh |toi )?(?:form|mau|don|phieu)|dat (?:lich|cho|ban|phong|hen)|gui form|fill (?:in|out)|book|reserve)\b", text)
    url = found[0].rstrip(".,;:!?)")
    return url if asks and valid_url(url) else ""


def form_details(message: str, url: str) -> str:
    """The message without the link, and without the "at" that led to it."""
    return " ".join(re.sub(rf"(?i)(?:\b(?:ở|tại|trên|vào|này|at|on|here)[\s:]*)?{re.escape(url)}[\s,.]*", " ", message).split())[:1500]


def page_has_form(page: str) -> bool:
    """Whether the page's own HTML holds a form that asks how to reach the visitor."""
    for form in re.findall(r"(?is)<form\b.*?</form>", page or ""):
        head = form[: form.find(">") + 1]
        if re.search(r"(?i)comment|search|login|newsletter|cart|checkout", head) or re.search(r"(?i)type=[\"']?password", form):
            continue
        inputs = re.findall(r"(?i)<(?:textarea|select)\b|<input\b(?![^>]*type=[\"']?(?:hidden|submit|button|image|search))", form)
        if len(inputs) > 1 and re.search(r"(?i)type=[\"']?(?:tel|email)|phone|sdt|dien-?thoai|điện thoại|email", form):
            return True
    return False


def _signature(found: dict[str, Any]) -> str:
    shape = [[row["type"], row["name"], row["label"], row["options"]] for row in found["fields"]]
    return hashlib.sha256(json.dumps([shape, found["button"]], ensure_ascii=False).encode()).hexdigest()


def _blocked(found: dict[str, Any]) -> str:
    """Why NARNA may not send this form, or an empty string."""
    words = [fold(f"{row['label']} {row['name']}".replace("_", " ").replace("-", " ")) for row in found["fields"]]
    if _PAYS.search(fold(found["button"])) or any(_PAYS.search(text) for text in words) or any(str(row.get("auto")).startswith("cc-") for row in found["fields"]):
        return "payment"
    if any(row["type"] == "password" for row in found["fields"]) or any(_SECRET.search(text) for text in words):
        return "secret"
    if found["robot"]:
        return "robot"
    if any(row["type"] == "file" and row["required"] for row in found["fields"]):
        return "file"
    if not found["hasButton"] or len(found["fields"]) > MAX_FIELDS:
        return "unusual"
    return ""


def _launch(playwright: Any) -> Any:
    from .public_proxy import proxy_args

    return playwright.chromium.launch(headless=True, args=proxy_args())


class _Visit:
    """One page in a new browser that remembers nothing from other visits."""

    def __init__(self, url: str) -> None:
        self.url = url

    def __enter__(self) -> Any:
        if not _browsers.acquire(timeout=20):
            raise FormProblem("busy")
        self._pw = self._browser = None
        try:
            try:
                from playwright.sync_api import sync_playwright  # type: ignore

                self._pw = sync_playwright().start()
                self._browser = _launch(self._pw)
            except Exception as exc:
                raise FormProblem("no_browser") from exc
            page = self._browser.new_context(locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh", viewport={"width": 1100, "height": 900}).new_page()
            page.set_default_timeout(8000)
            try:
                answer = page.goto(self.url, timeout=20000, wait_until="domcontentloaded")
                if answer is not None and answer.status >= 400:
                    raise FormProblem("no_page")
                page.wait_for_timeout(1500)  # forms drawn by a script need a moment
            except FormProblem:
                raise
            except Exception as exc:
                raise FormProblem("no_page") from exc
            return page
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_args: object) -> None:
        for close in (self._browser and self._browser.close, self._pw and self._pw.stop):
            try:
                if close:
                    close()
            except Exception:  # noqa: BLE001 - the browser may be gone already
                pass
        _browsers.release()


def _find(page: Any) -> dict[str, Any]:
    found = page.evaluate(_READ)
    if not found or not found["fields"]:
        raise FormProblem("no_form")
    return found


def read_form(url: str) -> dict[str, Any]:
    """The form on the page: its fields, and why it may not be sent. Changes nothing on the site."""
    with _Visit(url) as page:
        found = _find(page)
        fields = [
            {
                "id": str(index), "type": row["type"], "label": row["label"], "required": bool(row["required"]), "options": row["options"],
                "max": int(row.get("max") or 0), "consent": row["type"] == "checkbox" and bool(_CONSENT.search(fold(row["label"]))),
            }
            for index, row in enumerate(found["fields"])
        ]
        return {"title": str(page.title())[:200], "url": page.url[:600], "fields": fields, "button": found["button"], "blocked": _blocked(found), "signature": _signature(found)}


def clean_values(fields: list[dict[str, Any]], values: dict[str, Any]) -> dict[str, Any]:
    """Only values that fit their field. An option must be one the site offers."""
    kept: dict[str, Any] = {}
    for field in fields:
        value = values.get(field["id"])
        if field["type"] == "checkbox":
            if value is True:
                kept[field["id"]] = True
            continue
        text = str(value if value is not None else "").strip()
        if not text or field["type"] in {"file", "password", "multiple"}:
            continue
        if field["type"] in {"select", "radio"}:
            if text in field["options"]:
                kept[field["id"]] = text
            continue
        shape = {"date": r"\d{4}-\d\d-\d\d", "time": r"\d\d:\d\d", "datetime-local": r"\d{4}-\d\d-\d\dT\d\d:\d\d", "month": r"\d{4}-\d\d", "number": r"-?\d+(?:\.\d+)?"}.get(field["type"])
        if shape and not re.fullmatch(shape, text):
            continue
        kept[field["id"]] = text[: min(field.get("max") or 2000, 2000)]
    return kept


def simple_values(fields: list[dict[str, Any]], details: str) -> dict[str, Any]:
    """What can be placed without a model: email, phone number, and the whole request in the message box."""
    mail = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", details)
    phone = re.search(r"(?<!\d)(?:\+84|0)(?:[ .\-]?\d){9}(?!\d)", details)
    values: dict[str, Any] = {}
    boxes = [field["id"] for field in fields if field["type"] == "textarea"]
    if boxes:
        values[boxes[0]] = details
    for field in fields:
        label = fold(field["label"])
        if mail and (field["type"] == "email" or "email" in label):
            values.setdefault(field["id"], mail[0])
        elif phone and (field["type"] == "tel" or re.search(r"\b(?:dien thoai|sdt|so dt|phone|hotline)\b", label)):
            values.setdefault(field["id"], re.sub(r"[ .\-]", "", phone[0]))
    return clean_values(fields, values)


def suggest_values(fields: list[dict[str, Any]], details: str, router: Any, today: str) -> dict[str, Any]:
    """A value for each field that the person's own words answer. The rest stays blank for them to fill in."""
    values = simple_values(fields, details)
    asked = [{key: field[key] for key in ("id", "label", "type", "options", "required")} for field in fields if field["type"] not in {"checkbox", "file", "password", "multiple"}]
    prompt = (
        f"Today is {today}. A person wants to send this form. Fill it from their details only.\n\n"
        f"Their details:\n{details}\n\n{fence_untrusted('fields of the form on the site', json.dumps(asked, ensure_ascii=False))}\n\n"
        "Return one JSON object from field id to value. For select and radio copy one of the options exactly. "
        "Dates as YYYY-MM-DD, times as HH:MM, unless the label shows another format. In a message box write their request briefly, in their language. "
        "Leave out every field that the details do not answer. Never guess a name, number, address, or email."
    )
    try:
        text = router.complete(messages=[{"role": "user", "content": prompt}], task="reason", max_tokens=900, response_format="json").content
        given = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except Exception:  # noqa: BLE001 - the person can fill in the rest
        return values
    digits, words = re.sub(r"\D", "", details), details.casefold()
    for key, value in clean_values(fields, given if isinstance(given, dict) else {}).items():
        text = str(value)
        numbers = [re.sub(r"\D", "", run) for run in re.findall(r"\+?\d(?:[ .\-]?\d){7,}", text) if not re.match(r"20\d\d-\d\d-\d\d", run)]
        mails = re.findall(r"[\w.+-]+@[\w.-]+\w", text)
        if value is True or any(run.removeprefix("84").lstrip("0") not in digits for run in numbers) or any(mail.casefold() not in words for mail in mails):
            continue  # a contact the person never gave
        values[key] = value
    return values


def _carries(text: str, needles: list[str]) -> bool:
    plain = unquote_plus(text)
    return any(needle in plain or json.dumps(needle)[1:-1] in plain for needle in needles)


def send_form(url: str, fields: list[dict[str, Any]], values: dict[str, Any], signature: str) -> dict[str, Any]:
    """Type the values and press the form's button once. state is sent, or unsure when the site did not clearly take it."""
    values = clean_values(fields, values)
    with _Visit(url) as page:
        found = _find(page)
        if _signature(found) != signature or _blocked(found):
            raise FormProblem("changed")
        dialogs: list[str] = []
        page.on("dialog", lambda box: (dialogs.append(str(box.message)[:300]), box.accept()))
        try:
            for field in fields:
                if field["id"] not in values:
                    continue
                value, spot = values[field["id"]], page.locator(f'[data-narna="{field["id"]}"]')
                if field["type"] == "select":
                    if not spot.evaluate(_SET_SELECT, value):
                        raise FormProblem("changed")
                elif field["type"] == "radio":
                    page.locator(f'[data-narna="{field["id"]}-{field["options"].index(value)}"]').check(force=True)
                elif field["type"] == "checkbox":
                    spot.check(force=True)
                else:
                    spot.fill(str(value))
        except FormProblem:
            raise
        except Exception as exc:
            raise FormProblem("changed") from exc
        missing = page.evaluate(_INVALID)
        if missing:
            raise FormProblem("missing", ", ".join(filter(None, missing))[:300])
        before = set(page.inner_text("body").splitlines())
        needles = [str(value) for value in values.values() if value is not True and len(str(value)) > 3]
        carried: list[Any] = []

        def watch(request: Any) -> None:
            try:
                body = (request.post_data_buffer or b"").decode("utf-8", errors="ignore")
            except Exception:  # noqa: BLE001 - a body that cannot be read is not the form
                body = ""
            if _carries(body, needles) or (request.is_navigation_request() and _carries(request.url, needles)):
                carried.append(request)

        page.on("request", watch)
        try:
            page.locator('[data-narna="send"]').click(no_wait_after=True)
        except Exception as exc:
            if not carried:
                raise FormProblem("not_sent") from exc
        page.wait_for_timeout(1000)
        for _ in range(12):
            if carried and _status(carried[0]):
                break
            page.wait_for_timeout(500)
        if not carried:
            # Nothing left the page, so the site stopped it: its own check, or a further step.
            raise FormProblem("not_sent", _news(page, before, dialogs))
        page.wait_for_timeout(1500)
        status = _status(carried[0])
        try:
            shot = base64.b64encode(page.screenshot(type="jpeg", quality=55, timeout=8000)).decode("ascii")
        except Exception:  # noqa: BLE001 - the words are enough
            shot = ""
        return {"state": "sent" if 200 <= status < 400 else "unsure", "reply": _news(page, before, dialogs), "shot": shot}


def _status(request: Any) -> int:
    try:
        if request.failure:
            return -1
        answer = request.response() if request.timing.get("responseStart", -1) >= 0 else None
        return int(answer.status) if answer else 0
    except Exception:  # noqa: BLE001 - no answer yet
        return 0


def _news(page: Any, before: set[str], dialogs: list[str]) -> str:
    """The words that appeared after the button was pressed."""
    try:
        page.wait_for_load_state("domcontentloaded", timeout=5000)
        new = [line.strip() for line in page.inner_text("body").splitlines() if line.strip() and line not in before]
    except Exception:  # noqa: BLE001 - the page is still changing
        new = []
    return "\n".join([*dialogs, *new])[:800]
