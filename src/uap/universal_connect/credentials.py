"""Verify and store API-key connections. A failed provider call stores nothing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import provider_api
from .audit import record
from .business_api import TOKEN_IDENTITY, whatsapp_identity
from .manifests import CONNECTORS
from .vault import ConnectVault


def connect_credentials(workspace: Path, connector_id: str, body: dict[str, Any]) -> dict[str, Any]:
    spec = CONNECTORS.get(connector_id)
    if not spec or not spec.get("implemented") or not (spec["authType"] == "api_key" or spec.get("ownToken")):
        raise ValueError("this connector does not accept pasted credentials")
    vault = ConnectVault(workspace)
    if connector_id == "trello":
        token = str(body.get("token") or "").strip()
        api_key = str(body.get("apiKey") or "").strip()
        if not token:
            raise ValueError("Trello token is required")
        identity = provider_api.trello_identity(token, api_key)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=token,
            refresh_token=str(identity.get("apiKey") or api_key),
            expires_at="",
            scopes=["trello.read", "trello.write"],
            access="read_write",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
        )
    elif connector_id in TOKEN_IDENTITY:
        token = str(body.get("token") or "").strip()
        if not token:
            raise ValueError(f"{spec['name']} token is required")
        identity = TOKEN_IDENTITY[connector_id](token)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=token,
            refresh_token="",
            expires_at="",
            scopes=[*spec["readScopes"], *spec["writeScopes"]],
            access="read_write",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
            meta={"ownToken": True},
        )
    elif connector_id == "whatsapp":
        token = str(body.get("token") or "").strip()
        meta = {key: str(body.get(key) or "").strip() for key in ("phoneNumberId", "businessAccountId")}
        if not token or not all(meta.values()):
            raise ValueError("Token, phone number ID, and WhatsApp Business Account ID are required")
        identity = whatsapp_identity(token, meta)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=token,
            refresh_token="",
            expires_at="",
            scopes=[*spec["readScopes"], *spec["writeScopes"]],
            access="read_write",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
            meta=meta,
        )
    elif connector_id == "shopify":
        shop = str(body.get("shop") or "").strip()
        token = str(body.get("token") or "").strip()
        if not shop or not token:
            raise ValueError("Shop domain and Admin API token are required")
        identity = provider_api.shopify_identity(shop, token)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=token,
            refresh_token="",
            expires_at="",
            scopes=["shopify.read"],
            access="read",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
            meta={"shop": identity.get("shop") or shop},
        )
    elif connector_id == "telegram":
        token = str(body.get("token") or "").strip()
        if not token:
            raise ValueError("Telegram bot token is required")
        identity = provider_api.telegram_identity(token)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=token,
            refresh_token="",
            expires_at="",
            scopes=["telegram.read", "telegram.write"],
            access="write",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
        )
    elif connector_id == "stripe":
        secret = str(body.get("secretKey") or body.get("token") or "").strip()
        if not secret:
            raise ValueError("Stripe secret key is required")
        identity = provider_api.stripe_identity(secret)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=secret,
            refresh_token="",
            expires_at="",
            scopes=["stripe.read"],
            access="read",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
        )
    elif connector_id == "discord":
        token = str(body.get("token") or "").strip()
        if not token:
            raise ValueError("Discord bot token is required")
        identity = provider_api.discord_identity(token)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=token,
            refresh_token="",
            expires_at="",
            scopes=["discord.read", "discord.write"],
            access="write",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
        )
    elif connector_id == "woocommerce":
        store = str(body.get("storeUrl") or "").strip()
        key = str(body.get("consumerKey") or "").strip()
        secret = str(body.get("consumerSecret") or "").strip()
        if not store or not key or not secret:
            raise ValueError("Store URL, consumer key, and consumer secret are required")
        identity = provider_api.woocommerce_identity(store, key, secret)
        if not identity.get("ok"):
            record(workspace, "credentials.rejected", {"connectorId": connector_id})
            return identity
        account = vault.save(
            connector_id,
            access_token=key,
            refresh_token=secret,
            expires_at="",
            scopes=["woocommerce.read"],
            access="read",
            account_id=str(identity.get("accountId") or ""),
            account_label=str(identity.get("accountLabel") or ""),
            meta={"storeUrl": identity.get("storeUrl") or store},
        )
    else:
        raise ValueError("unsupported credential connector")
    record(workspace, "credentials.connected", {"connectorId": connector_id, "accountLabel": account.get("accountLabel")})
    return {"ok": True, "account": account}
