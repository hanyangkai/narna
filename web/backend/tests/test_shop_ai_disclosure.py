"""Customers are told they are talking to an AI, once, and get a true answer when they ask."""

import json

import pytest

from conftest import comment_event, fb_post, msg_event

from app.shop import disclosure
from app.shop.knowledge import build_system_prompt, load_knowledge
from app.shop.llm import LLMProvider, ReplyResult, set_provider
from app.shop.models import ShopConversation, ShopMessage
from app.shop.reply_check import reply_problem

PAGE = "100069381623482"
INTRO = "[Mình là trợ lý AI của BEBE STORE"


class Spy(LLMProvider):
    name = "spy"

    def __init__(self, reply="Dạ em nghe ạ"):
        self.reply, self.requests = reply, []

    def generate_reply(self, req):
        self.requests.append(req)
        return ReplyResult(reply_text=self.reply, intent="faq")


@pytest.fixture()
def bebe(make_shop):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    return shop


def say(client, text, psid="lan"):
    return fb_post(client, msg_event(PAGE, psid, text)).json()["results"][0]


def bot_texts(db):
    db.expire_all()
    return [m.text for m in db.query(ShopMessage).filter_by(role="bot").order_by(ShopMessage.id)]


def test_first_reply_says_it_is_an_ai_and_later_ones_do_not(client, bebe, db, graph):
    spy = Spy()
    set_provider(spy)
    say(client, "shop có tã nào êm")
    say(client, "loại đó cho bé mấy ký")
    first, second = bot_texts(db)
    assert first.startswith(INTRO) and "gặp nhân viên" in first and first.endswith("\nDạ em nghe ạ")
    assert second == "Dạ em nghe ạ"
    assert INTRO not in json.dumps(spy.requests[1].history, ensure_ascii=False)
    say(client, "shop có tã nào êm", psid="hoa")  # same opening question, answered from the cache
    assert len(spy.requests) == 2
    assert bot_texts(db)[-1].count(INTRO) == 1
    assert bebe.get("/conversations").json()["conversations"][0]["last_text"] == "Dạ em nghe ạ"


def test_it_says_so_again_after_a_person_has_written(client, bebe, db, graph):
    set_provider(Spy())
    say(client, "shop có tã nào êm")
    conv = db.query(ShopConversation).one()
    db.add(ShopMessage(conversation_id=conv.id, role="owner", text="Chào bạn, mình là Mai", meta_json="{}"))
    db.commit()
    say(client, "loại đó cho bé mấy ký")
    say(client, "có mùi không shop")
    assert [t.startswith(INTRO) for t in bot_texts(db)] == [True, True, False]


def test_a_failed_send_does_not_count_as_told(client, bebe, db, graph, monkeypatch):
    set_provider(Spy())

    def down(*_a, **_kw):
        raise RuntimeError("down")

    with monkeypatch.context() as m:
        m.setattr(graph, "send_message", down)
        assert say(client, "shop có tã nào êm")["status"] == "send_failed"
    say(client, "loại đó cho bé mấy ký")
    assert graph.of("send_message")[-1]["text"].startswith(INTRO)


def test_comment_dm_says_it_is_an_ai_and_the_chat_after_it_does_not_repeat_it(client, bebe, db, graph):
    set_provider(Spy())
    graph.commenters["c1"] = "lan"
    fb_post(client, comment_event(PAGE, "c1", "lan", "ib giá"))
    assert graph.of("private_reply")[0]["text"].startswith(INTRO)
    say(client, "loại đó cho bé mấy ký")
    assert bot_texts(db)[-1] == "Dạ em nghe ạ"


def test_handoff_message_is_marked_too(client, bebe, db):
    assert say(client, "cho mình gặp nhân viên")["status"] == "handoff"
    assert bot_texts(db)[0].startswith("[Tin tự động từ trợ lý AI của BEBE STORE]\n")


@pytest.mark.parametrize("text", [
    "Bạn là AI hay người thật?", "bot à", "shop là bot ak", "đang chat với bot à", "ban la ai",
    "bạn có phải người thật không?", "nhân viên hay bot vậy", "Tôi đang nói chuyện với người thật hay máy vậy?",
    "shop trả lời bằng máy à", "có phải bot không", "Are you a bot?",
])
def test_asking_gets_a_true_answer_without_model_or_handoff(client, bebe, db, text):
    spy = Spy()
    set_provider(spy)
    res = say(client, text)
    assert res["status"] == "replied" and res["reason"] == "ai_disclosure" and spy.requests == []
    assert "trợ lý AI của BEBE STORE, không phải người thật" in bot_texts(db)[0]
    assert INTRO not in bot_texts(db)[0]
    say(client, "shop có tã nào êm")
    assert bot_texts(db)[1] == "Dạ em nghe ạ"


@pytest.mark.parametrize("text", [
    "cho gặp người thật", "cho mình nói chuyện với người thật, không nói với bot", "lừa đảo à, bot hay người đấy",
    "đây là bột gì", "shop bớt không", "ai là chủ shop", "sản phẩm này dành cho ai", "máy hay người làm",
    "ảnh này người thật mặc không",
])
def test_other_questions_keep_their_own_path(text):
    assert not disclosure.asks_if_ai(text)


def test_model_may_not_claim_to_be_a_person(client, bebe, db):
    k = load_knowledge(db, bebe.id)
    for bad in ("Dạ em là nhân viên của shop ạ", "Em là người thật ạ", "Mình không phải bot đâu ạ"):
        assert reply_problem(k, bad) == "claims_human", bad
    for ok in ("Dạ em là trợ lý AI, không phải người thật ạ", "Dạ không phải ai cũng hợp mẫu này ạ",
               "Nhân viên sẽ nhắn mình xác nhận ạ"):
        assert reply_problem(k, ok) is None, ok
    assert "KHÔNG bao giờ nhận mình là người thật" in build_system_prompt(k)
