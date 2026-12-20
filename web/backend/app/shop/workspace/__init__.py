"""Application workspace module. Importing registers additive tables."""

from . import models  # noqa: F401
from .router import router
from .service import dispatch_automation

__all__ = ["router", "dispatch_automation"]
