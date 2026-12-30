"""An app with script that cannot run is written again, and never handed over broken."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.app_templates import TEMPLATES
from uap.narna_agent import NarnaAgent
from uap.page_check import script_error


def page(script: str) -> str:
    return f"Đây ạ:\n```html\n<!doctype html>\n<html><head><title>Tiệm</title></head><body><script>\n{script}\n</script></body></html>\n```\nXong."


GOOD, BAD = "const a=list['x'].value;", "const a=1;\nconst b=list['x'].value];"


class Router:
    provider = "fake"
    model = "fake"

    def __init__(self, *answers: str) -> None:
        self.answers, self.sent = list(answers), []

    def complete(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(content=self.answers.pop(0), model="fake", provider="fake", tool_calls=None, usage={}, latency_ms=1, raw={})


def test_the_wrong_line_is_named_and_good_pages_pass():
    assert script_error(page(BAD)) == "const b=list['x'].value];"
    assert script_error(page("const a = b?.c ?? 1; const t = `x${a}`; for await (const r of f()) { /[/]]/.test(r) }\nasync function f(){}")) == ""
    assert script_error('<script type="application/json">{"a":1}</script><script src="x.js"></script>') == ""
    assert [script_error(row["page"]) for row in TEMPLATES.values()] == [""] * len(TEMPLATES)


def test_only_the_wrong_line_is_asked_for(tmp_path):
    router = Router(page(BAD), "```js\nconst b=list['x'].value;\n```")
    out = NarnaAgent(workspace=tmp_path, router=router).ask("Làm app đặt bánh cho khách")
    assert len(router.sent) == 2 and len(router.sent[1]["messages"]) == 1
    assert out["files"] and "const a=1;\nconst b=list['x'].value;\n" in out["answer"] and BAD not in out["answer"]


@pytest.mark.parametrize("line", ["Dòng này thiếu ngoặc.", "", BAD.split("\n")[1], "const b=1;"])
def test_a_line_that_does_not_help_leads_to_the_whole_page(tmp_path, line):
    router = Router(page(BAD), line, page(GOOD))
    out = NarnaAgent(workspace=tmp_path, router=router).ask("Làm app đặt bánh cho khách")
    assert "const b=list['x'].value];" in router.sent[2]["messages"][-1]["content"]
    assert out["files"] and GOOD in out["answer"] and BAD not in out["answer"]


@pytest.mark.parametrize("last", [page(BAD), "Dạ em chịu."])
def test_a_page_that_stays_broken_is_not_handed_over(tmp_path, last):
    out = NarnaAgent(workspace=tmp_path, router=Router(page(BAD), "", last)).ask("Làm app đặt bánh cho khách")
    assert not out["files"] and "chưa dùng được" in out["answer"] and "<script>" not in out["answer"]


def test_any_change_to_an_app_knows_what_an_app_can_do(tmp_path):
    router = Router(page(GOOD), page(GOOD))
    agent = NarnaAgent(workspace=tmp_path, router=router)
    first = agent.ask("Làm app đặt bánh cho khách")
    agent.ask("Thêm ô để khách hỏi AI về tiệm", session_id=first["sessionId"])
    asked = router.sent[1]["messages"][-1]["content"]
    assert "narna.ask" in asked and "whole changed page" in asked
