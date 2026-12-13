"""Facebook Services Registry. Import order = order in the capability manifest."""

from .registry import registry, WebhookContext  # noqa: F401
from . import messenger, feed, pages, ads, planned  # noqa: F401  (registration side effects)
