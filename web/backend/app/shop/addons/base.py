"""Add-on plug-in interface. Core Facebook features never import a concrete add-on."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

EVENTS = ("new_order", "comment_order", "handoff", "quota_warning", "quota_exhausted", "lead_captured")


class Addon(ABC):
    key: str = ""
    title: str = ""
    description: str = ""
    implemented: bool = True
    # plan feature required to use this add-on; None = available on every plan
    plan_feature: str | None = "addons"
    events: tuple[str, ...] = EVENTS
    # [{name, label, secret}] - drives both validation and the owner UI form
    config_fields: tuple[dict[str, Any], ...] = ()

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in self.config_fields:
            v = str(config.get(f["name"], "") or "").strip()
            if f.get("required", True) and not v:
                raise ValueError(f"{f['label']} là bắt buộc")
            out[f["name"]] = v
        return out

    @abstractmethod
    def dispatch(self, config: dict[str, Any], event: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Deliver an event. Must raise on failure; the registry isolates errors."""

    def describe(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "description": self.description,
            "implemented": self.implemented,
            "plan_feature": self.plan_feature,
            "events": list(self.events),
            "config_fields": [dict(f) for f in self.config_fields],
        }
