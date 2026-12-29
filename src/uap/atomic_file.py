"""Write a file in one step, so a reader never sees it empty or half written."""

from __future__ import annotations

import os
import uuid
from pathlib import Path


def write_text_atomic(path: str | Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write next to the target and swap it in. Several requests of one account can share these files."""
    target = Path(path)
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(text, encoding=encoding)
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
