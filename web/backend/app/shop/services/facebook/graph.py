"""Facebook Graph / Marketing API adapter.

Two implementations share one interface and one set of safety guards:

* `MockGraph`  - default. Records every call, returns canned data, never touches the network.
* `LiveGraph`  - real HTTPS calls, only when NANA_SHOP_MODE=live.

Ads guardrail: every write that creates a campaign / ad set / ad is forced to
`status=PAUSED` and rejected otherwise. Nothing in this module can activate an ad.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import urlencode

from ... import config
from ...http import Transport, urllib_transport

logger = logging.getLogger("nana-shop")


class GuardrailViolation(RuntimeError):
    """Raised when code tries to do something the shop module must never do."""


class GraphError(RuntimeError):
    """Graph / Marketing API failure. May carry Meta error code/subcode when known."""

    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        subcode: int | None = None,
        http_status: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.subcode = subcode
        self.http_status = http_status
        # Aliases used by log_graph_failure
        self.graph_code = code
        self.graph_subcode = subcode
        self.graph_message = message

    @property
    def is_token_invalid(self) -> bool:
        from .graph_errors import is_token_invalid

        return is_token_invalid(self.code, str(self))


def assert_paused(params: dict[str, Any]) -> dict[str, Any]:
    status = str(params.get("status", "PAUSED")).upper()
    if status != "PAUSED":
        raise GuardrailViolation(f"ads must be created PAUSED, got status={status}")
    return {**params, "status": "PAUSED"}


def _norm_act(ad_account_id: str) -> str:
    a = str(ad_account_id).strip()
    return a if a.startswith("act_") else f"act_{a}"


class FacebookGraph(ABC):
    # ---- Messenger / Page -------------------------------------------------
    @abstractmethod
    def send_message(self, token: str, psid: str, text: str) -> dict[str, Any]: ...

    def send_buttons(self, token: str, psid: str, text: str, style: str, buttons: list[dict[str, Any]]) -> dict[str, Any]:
        """Reply with buttons. `style`: quick | template; `buttons`: ready Graph objects."""
        raise GraphError("send_buttons is not supported")

    def set_messenger_profile(self, token: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Changes what the Page shows in Messenger: only ever called when the owner asks for it."""
        raise GraphError("messenger_profile is not supported")

    def delete_messenger_profile(self, token: str, fields: list[str]) -> dict[str, Any]:
        raise GraphError("messenger_profile is not supported")

    @abstractmethod
    def private_reply(self, token: str, page_id: str, comment_id: str, text: str) -> dict[str, Any]: ...

    @abstractmethod
    def reply_comment(self, token: str, comment_id: str, text: str) -> dict[str, Any]: ...

    def hide_comment(self, token: str, comment_id: str) -> dict[str, Any]:
        """Hide a comment from everyone but its author and their friends."""
        raise GraphError("hide_comment is not supported")

    @abstractmethod
    def publish_post(
        self, token: str, page_id: str, message: str, scheduled_unix: int | None = None
    ) -> dict[str, Any]: ...

    def publish_video(self, token: str, page_id: str, file_url: str, description: str) -> dict[str, Any]:
        raise GraphError("publish_video is not supported")

    def video_status(self, token: str, video_id: str) -> str:
        """`processing` | `ready` | `error`."""
        raise GraphError("video_status is not supported")

    @abstractmethod
    def is_post_published(self, token: str, post_id: str) -> bool: ...

    @abstractmethod
    def get_page(self, token: str, page_id: str) -> dict[str, Any]: ...

    def page_about(self, token: str, page_id: str) -> dict[str, Any]:
        """What the Page says about itself. Empty when a client cannot read it."""
        return {}

    def page_posts(self, token: str, page_id: str) -> list[str]:
        """Text of the Page's recent posts, newest first."""
        return []

    @abstractmethod
    def subscribe_page(self, token: str, page_id: str, fields: list[str]) -> dict[str, Any]: ...

    def list_conversations(self, token: str, page_id: str, platform: str = "messenger") -> list[dict[str, Any]]:
        """Official Page conversations. Default empty so a partial test double stays usable."""
        return []

    # ---- Marketing API (read) ---------------------------------------------
    @abstractmethod
    def ads_account_info(self, token: str, ad_account_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def ads_insights(
        self, token: str, ad_account_id: str, level: str, date_preset: str
    ) -> list[dict[str, Any]]: ...

    # ---- Marketing API (write, PAUSED only) ---------------------------------
    def create_campaign(self, token: str, ad_account_id: str, params: dict[str, Any]) -> dict[str, Any]:
        return self._create_campaign(token, ad_account_id, assert_paused(params))

    def create_adset(self, token: str, ad_account_id: str, params: dict[str, Any]) -> dict[str, Any]:
        return self._create_adset(token, ad_account_id, assert_paused(params))

    def create_ad(self, token: str, ad_account_id: str, params: dict[str, Any]) -> dict[str, Any]:
        return self._create_ad(token, ad_account_id, assert_paused(params))

    @abstractmethod
    def _create_campaign(self, token: str, ad_account_id: str, params: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def _create_adset(self, token: str, ad_account_id: str, params: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def _create_ad(self, token: str, ad_account_id: str, params: dict[str, Any]) -> dict[str, Any]: ...


class MockGraph(FacebookGraph):
    """In-memory Graph used for local dev, CI and dry-runs."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_next: str | None = None
        self.fail_with: GraphError | None = None  # the error `fail_next` raises, when it matters
        self.fail_code: int | None = None
        self.insights: dict[str, list[dict[str, Any]]] = {}
        self.commenters: dict[str, str] = {}
        self.conversations: list[dict[str, Any]] = []
        self.about: dict[str, Any] = {}
        self.posts: list[str] = []
        self._seq = 0

    def _rec(self, op: str, **kw: Any) -> None:
        if self.fail_next == op:
            self.fail_next = None
            raise self.fail_with or GraphError(f"mock failure for {op}", code=self.fail_code)
        kw.pop("token", None)
        self.calls.append({"op": op, **kw})

    def _id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    def of(self, op: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["op"] == op]

    def send_message(self, token, psid, text):
        self._rec("send_message", psid=psid, text=text)
        return {"recipient_id": psid, "message_id": self._id("m")}

    def send_buttons(self, token, psid, text, style, buttons):
        self._rec("send_buttons", psid=psid, text=text, style=style, buttons=buttons)
        return {"recipient_id": psid, "message_id": self._id("m")}

    def set_messenger_profile(self, token, fields):
        self._rec("set_messenger_profile", fields=fields)
        return {"result": "success"}

    def delete_messenger_profile(self, token, fields):
        self._rec("delete_messenger_profile", fields=fields)
        return {"result": "success"}

    def private_reply(self, token, page_id, comment_id, text):
        self._rec("private_reply", page_id=page_id, comment_id=comment_id, text=text)
        out = {"id": self._id("m")}
        if comment_id in self.commenters:
            out["recipient_id"] = self.commenters[comment_id]
        return out

    def reply_comment(self, token, comment_id, text):
        self._rec("reply_comment", comment_id=comment_id, text=text)
        return {"id": self._id("c")}

    def hide_comment(self, token, comment_id):
        self._rec("hide_comment", comment_id=comment_id)
        return {"success": True}

    def publish_post(self, token, page_id, message, scheduled_unix=None):
        self._rec("publish_post", page_id=page_id, message=message, scheduled_unix=scheduled_unix)
        return {"id": f"{page_id}_{self._id('p')}"}

    def publish_video(self, token, page_id, file_url, description):
        self._rec("publish_video", page_id=page_id, file_url=file_url, description=description)
        return {"id": self._id("v")}

    def video_status(self, token, video_id):
        self._rec("video_status", video_id=video_id)
        return "ready"

    def is_post_published(self, token, post_id):
        self._rec("is_post_published", post_id=post_id)
        return True

    def get_page(self, token, page_id):
        self._rec("get_page", page_id=page_id)
        return {"id": page_id, "name": f"Page {page_id}", "category": "Business"}

    def page_about(self, token, page_id):
        self._rec("page_about", page_id=page_id)
        return dict(self.about)

    def page_posts(self, token, page_id):
        self._rec("page_posts", page_id=page_id)
        return list(self.posts)

    def subscribe_page(self, token, page_id, fields):
        self._rec("subscribe_page", page_id=page_id, fields=fields)
        return {"success": True}

    def list_conversations(self, token, page_id, platform="messenger"):
        self._rec("list_conversations", page_id=page_id, platform=platform)
        return list(self.conversations)

    def ads_account_info(self, token, ad_account_id):
        self._rec("ads_account_info", ad_account_id=ad_account_id)
        return {"id": _norm_act(ad_account_id), "name": "Mock Ad Account", "currency": "VND"}

    def ads_insights(self, token, ad_account_id, level, date_preset):
        self._rec("ads_insights", ad_account_id=ad_account_id, level=level, date_preset=date_preset)
        return list(self.insights.get(level, []))

    def _create_campaign(self, token, ad_account_id, params):
        self._rec("create_campaign", ad_account_id=ad_account_id, params=params)
        return {"id": self._id("camp")}

    def _create_adset(self, token, ad_account_id, params):
        self._rec("create_adset", ad_account_id=ad_account_id, params=params)
        return {"id": self._id("adset")}

    def _create_ad(self, token, ad_account_id, params):
        self._rec("create_ad", ad_account_id=ad_account_id, params=params)
        return {"id": self._id("ad")}


class LiveGraph(FacebookGraph):
    """Real Graph API client. Access tokens travel in the Authorization header, never in URLs."""

    def __init__(self, transport: Transport | None = None) -> None:
        self._t = transport or urllib_transport

    @property
    def _base(self) -> str:
        return f"https://graph.facebook.com/{config.graph_version()}"

    def _call(self, method: str, path: str, token: str, payload: dict | None = None,
              query: dict[str, Any] | None = None) -> dict[str, Any]:
        from ...http import HttpError
        from .graph_errors import parse_graph_error_body, redact

        url = f"{self._base}/{path.lstrip('/')}"
        if query:
            url += "?" + urlencode(query)
        try:
            return self._t(method, url, payload, {"Authorization": f"Bearer {token}"})
        except HttpError as e:
            info = parse_graph_error_body(e.body)
            msg = info.get("message") or redact(str(e))[:300]
            raise GraphError(
                msg,
                code=info.get("code"),
                subcode=info.get("subcode"),
                http_status=e.status,
            ) from e
        except Exception as e:  # noqa: BLE001
            raise GraphError(redact(str(e))[:300]) from e

    def send_message(self, token, psid, text):
        return self._call("POST", "me/messages", token, {
            "recipient": {"id": psid}, "message": {"text": text[:2000]}, "messaging_type": "RESPONSE",
        })

    def send_buttons(self, token, psid, text, style, buttons):
        message = {"text": text[:2000], "quick_replies": buttons} if style == "quick" else {
            "attachment": {"type": "template", "payload": {"template_type": "button", "text": text, "buttons": buttons}}}
        return self._call("POST", "me/messages", token, {
            "recipient": {"id": psid}, "message": message, "messaging_type": "RESPONSE"})

    def set_messenger_profile(self, token, fields):
        return self._call("POST", "me/messenger_profile", token, fields)

    def delete_messenger_profile(self, token, fields):
        return self._call("DELETE", "me/messenger_profile", token, {"fields": fields})

    def private_reply(self, token, page_id, comment_id, text):
        # The older POST /{comment-id}/private_replies is deprecated. One message per comment, within 7 days, and with
        # Standard Access to pages_messaging only to people who have a role in the Meta app.
        # https://developers.facebook.com/documentation/business-messaging/messenger-platform/discovery/private-replies
        return self._call("POST", f"{page_id}/messages", token, {
            "recipient": {"comment_id": comment_id}, "message": {"text": text[:2000]},
        })

    def reply_comment(self, token, comment_id, text):
        return self._call("POST", f"{comment_id}/comments", token, {"message": text[:8000]})

    def hide_comment(self, token, comment_id):
        return self._call("POST", comment_id, token, {"is_hidden": True})

    def publish_post(self, token, page_id, message, scheduled_unix=None):
        payload: dict[str, Any] = {"message": message}
        if scheduled_unix is not None:
            payload.update({"published": False, "scheduled_publish_time": int(scheduled_unix)})
        return self._call("POST", f"{page_id}/feed", token, payload)

    def publish_video(self, token, page_id, file_url, description):
        # Facebook downloads the file itself, so nothing large passes through this request.
        return self._call("POST", f"{page_id}/videos", token, {"file_url": file_url, "description": description[:5000]})

    def video_status(self, token, video_id):
        out = self._call("GET", video_id, token, query={"fields": "status"})
        return str((out.get("status") or {}).get("video_status") or "processing")

    def is_post_published(self, token, post_id):
        out = self._call("GET", post_id, token, query={"fields": "is_published"})
        return bool(out.get("is_published"))

    def get_page(self, token, page_id):
        return self._call("GET", page_id, token, query={"fields": "id,name,category"})

    def page_about(self, token, page_id):
        return self._call("GET", page_id, token, query={
            "fields": "about,description,phone,website,single_line_address,hours"})

    def page_posts(self, token, page_id):
        out = self._call("GET", f"{page_id}/posts", token, query={"fields": "message", "limit": 25})
        return [str(p["message"]) for p in out.get("data") or [] if p.get("message")]

    def subscribe_page(self, token, page_id, fields):
        return self._call("POST", f"{page_id}/subscribed_apps", token, {"subscribed_fields": ",".join(fields)})

    def list_conversations(self, token, page_id, platform="messenger"):
        out = self._call("GET", f"{page_id}/conversations", token, query={
            "platform": platform,
            "limit": 25,
            "fields": "participants,messages.limit(10){id,message,from,created_time}",
        })
        return list(out.get("data") or [])

    def ads_account_info(self, token, ad_account_id):
        return self._call("GET", _norm_act(ad_account_id), token, query={"fields": "id,name,currency"})

    def ads_insights(self, token, ad_account_id, level, date_preset):
        out = self._call("GET", f"{_norm_act(ad_account_id)}/insights", token, query={
            "level": level, "date_preset": date_preset, "limit": 100,
            "fields": "campaign_name,adset_name,ad_name,spend,impressions,clicks,actions",
        })
        return list(out.get("data") or [])

    def _create_campaign(self, token, ad_account_id, params):
        return self._call("POST", f"{_norm_act(ad_account_id)}/campaigns", token, params)

    def _create_adset(self, token, ad_account_id, params):
        return self._call("POST", f"{_norm_act(ad_account_id)}/adsets", token, params)

    def _create_ad(self, token, ad_account_id, params):
        return self._call("POST", f"{_norm_act(ad_account_id)}/ads", token, params)


_graph: FacebookGraph | None = None


def get_graph() -> FacebookGraph:
    global _graph
    if _graph is None:
        _graph = LiveGraph() if config.is_live() else MockGraph()
    return _graph


def set_graph(graph: FacebookGraph | None) -> None:
    """Override (tests) or reset (None) the process-wide Graph client."""
    global _graph
    _graph = graph
