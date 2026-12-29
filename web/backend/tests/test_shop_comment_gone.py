"""A comment or post that was deleted, or that the Page can no longer read, is skipped and never shown as a Graph error."""

import pytest
from channel_helpers import *  # noqa: F401,F403
from channel_helpers import connect_threads
from conftest import comment_event, fb_post
from test_shop_threads import OWNER, th_hook

from app.shop import wording
from app.shop.channels import comments, fixtures
from app.shop.channels.base import ChannelError
from app.shop.comment_orders import CommentOrder
from app.shop.http import HttpError
from app.shop.models import ShopComment
from app.shop.services.facebook.graph import GraphError
from app.shop.services.facebook.graph_errors import is_gone

PAGE = "100069381623482"
RAW = ("Unsupported post request. Object with ID '{}' does not exist, cannot be loaded due to missing permissions, "
       "or does not support this operation. Please read the Graph API documentation at https://developers.facebook.com/docs/graph-api")
GONE_VI = "Bình luận hoặc bài viết đã bị xóa, hoặc Page không còn xem được."


def gone(object_id=f"{PAGE}_c1"):
    return GraphError(RAW.format(object_id), code=100, subcode=33)


@pytest.fixture()
def shop(make_shop, graph):
    s = make_shop("bebe")
    s.pk = s.connect_page(PAGE)["id"]
    return s


@pytest.fixture()
def fail(graph, monkeypatch):
    """Make a Graph call fail every time; returns the attempts made."""
    def _fail(**errors):
        tried = []
        for op, error in errors.items():
            def call(*_a, _op=op, _e=error, **_k):
                tried.append(_op)
                raise _e
            monkeypatch.setattr(graph, op, call)
        return tried
    return _fail


def comment(client, text="Tã quần XXL giá bao nhiêu shop", cid="c1"):
    return fb_post(client, comment_event(PAGE, f"{PAGE}_{cid}", "u1", text)).json()["results"][0]


def shown(shop):
    return shop.get("/comments").json()["comments"]


def no_graph_text(payload):
    blob = str(payload)
    return not any(w in blob for w in ("Unsupported", "Object with ID", "permissions", "reply_failed", "code=", "HTTP 4"))


def test_deleted_comment_is_skipped_not_an_error(client, shop, db, fail, caplog):
    tried = fail(private_reply=gone(), reply_comment=gone())
    with caplog.at_level("WARNING", logger="nana-shop"):
        out = comment(client)
    assert (out["status"], out["reason"]) == ("skipped_gone", "comment_gone")
    row = db.query(ShopComment).one()
    assert (row.status, row.dm_sent, row.dm_text, row.reply_text) == ("skipped_gone", False, "", "")
    [c] = shown(shop)
    assert (c["status"], c["note"]) == ("skipped_gone", GONE_VI) and "deleted" in c["note_en"]
    assert no_graph_text(c) and "Object with ID" not in row.note
    assert "Object with ID" in caplog.text  # support still has Meta's own words
    # Facebook delivers the webhook again: nothing is retried
    assert comment(client)["status"] == "duplicate"
    assert tried == ["private_reply", "reply_comment"]


def test_other_failures_stay_errors_without_graph_text(client, shop, graph, fail):
    fail(private_reply=GraphError("(#10) This message is sent outside of allowed window.", code=10, subcode=2018278))
    assert comment(client)["status"] == "error"
    [c] = shown(shop)
    assert (c["status"], c["note"]) == ("error", "Không gửi được tin nhắn riêng.") and no_graph_text(c)
    [public] = graph.of("reply_comment")
    assert not wording.claims_dm(public["text"])


def test_comment_that_still_takes_a_public_reply_is_not_called_deleted(client, shop, graph, fail):
    """Meta also answers 100/33 when only a permission is missing."""
    fail(private_reply=gone())
    assert comment(client)["status"] == "error"
    [public] = graph.of("reply_comment")
    assert not wording.claims_dm(public["text"]) and "inbox" not in public["text"].lower()
    assert shown(shop)[0]["status"] == "error"


def test_keyword_rule_never_posts_its_inbox_line_when_the_private_reply_failed(client, shop, graph, fail):
    r = shop.post("/care/rules", {"name": "Giá", "source": "comment", "keywords": ["giá"], "public_text": "Shop đã inbox bạn rồi nhé",
                                  "dm_text": "Bảng giá đây"})
    assert r.status_code == 200, r.text
    fail(private_reply=gone())
    comment(client)
    assert all("đã inbox" not in c["text"] for c in graph.of("reply_comment"))
    fail(private_reply=gone(f"{PAGE}_c2"), reply_comment=gone(f"{PAGE}_c2"))
    comment(client, cid="c2")
    assert shown(shop)[0]["status"] == "skipped_gone" and shown(shop)[0]["note"] == GONE_VI


def test_order_in_a_deleted_comment_is_kept_for_a_person(client, shop, db, fail):
    assert shop.patch(f"/pages/{shop.pk}/comment-settings", {"order_public_reply": True}).status_code == 200
    tried = fail(private_reply=gone(), reply_comment=gone())
    comment(client, "chốt 2 bịch tã quần size XXL 0912345678")
    lead = db.query(CommentOrder).one()
    assert (lead.status, lead.reason) == ("needs_human", "comment_gone")
    assert tried == ["private_reply"] and shown(shop)[0]["status"] == "skipped_gone"


def test_threads_reply_to_a_deleted_post_is_skipped(client, make_shop, th, monkeypatch):
    shop = make_shop("bebe")
    connect_threads(client, shop)

    def refuse(*_a, **_k):
        body = '{"error":{"message":"%s","code":100,"error_subcode":33}}' % RAW.format("r1")
        try:
            raise HttpError(400, body)
        except HttpError as e:
            raise ChannelError(str(e)) from e

    monkeypatch.setattr(th, "create_container", refuse)
    th_hook(client, fixtures.threads_reply(OWNER, "r1", "khach1", "Tã quần XXL giá bao nhiêu shop?"))
    [c] = shown(shop)
    assert (c["status"], c["note"], c["reply_text"]) == ("skipped_gone", GONE_VI, "") and no_graph_text(c)


@pytest.mark.parametrize("status,note,reply,expected", [
    ("error", f"private_reply_failed: {RAW.format(f'{PAGE}_c1')}"[:255], "", "skipped_gone"),
    ("error", f"private_reply_failed: code=100 subcode=33 {RAW.format(f'{PAGE}_c1')}"[:180], "", "skipped_gone"),
    ("error", "rule:3; private_reply_failed: code=100 subcode=33 Unsupported post request.; public_reply_failed: code=100", "x", "skipped_gone"),
    ("error", "private_reply_failed: code=100 subcode=33 Unsupported post request.", "Dạ chào bạn", "error"),
    ("error", "private_reply_failed: code=200 (#200) Requires pages_messaging permissions", "", "error"),
    ("needs_human", "no_knowledge_match; private_reply_failed: code=10 Unsupported", "", "needs_human"),
])
def test_rows_saved_before_this_change_are_cleaned_too(status, note, reply, expected):
    row = ShopComment(comment_id=f"{PAGE}_c1", post_id=f"{PAGE}_post1", status=status, note=note, reply_text=reply)
    out = comments.owner_result(row)
    assert out["status"] == expected and out["note"] and no_graph_text(out)


def test_which_errors_mean_the_comment_is_gone():
    ids = (f"{PAGE}_c1", f"{PAGE}_post1")
    assert is_gone(gone(), *ids) and is_gone(gone(f"{PAGE}_post1"), *ids) and is_gone(gone("post1_c1"), *ids)
    assert is_gone(GraphError("(#803) Some of the aliases you requested do not exist: c1", code=803), *ids)
    assert is_gone(GraphError(RAW.format(f"{PAGE}_c1")), *ids)  # no code on the error
    assert not is_gone(gone(PAGE), *ids)  # the Page itself: a connection problem
    assert not is_gone(GraphError("Invalid parameter", code=100), *ids)
    assert not is_gone(GraphError("Error validating access token", code=190), *ids)
    assert not is_gone(RuntimeError("timed out"), *ids)
