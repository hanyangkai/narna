"""TikTok Shop channel for the Nana shop assistant (Vietnam market).

Self-contained: nothing outside this package imports from it except the one-line mount in
`app/main.py`. Importing the package registers its tables on the shared SQLAlchemy `Base`.

Docs: docs/channels/TIKTOK-SHOP.md
"""

from __future__ import annotations

from . import models  # noqa: F401  (table registration)
from .adapter import ChannelAdapter, InboundMessage, SendResult, SyncResult, TikTokShopAdapter  # noqa: F401
from .client import LiveTikTokClient, MockTikTokClient, TikTokClient, get_client, set_client  # noqa: F401
from .models import CHANNEL  # noqa: F401
from .router import install_tiktok_shop  # noqa: F401
