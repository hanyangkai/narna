"""Internal quality summary. Hidden unless NARNA_QUALITY_TOKEN is configured."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException

router = APIRouter()

RESULTS_PATH = Path(__file__).resolve().parents[3] / "docs" / "audit" / "results.json"


@router.get("/v1/quality/summary")
def quality_summary(x_narna_quality_token: str | None = Header(default=None)) -> dict:
    expected = os.environ.get("NARNA_QUALITY_TOKEN", "").strip()
    given = (x_narna_quality_token or "").strip()
    if not expected or given != expected:
        raise HTTPException(status_code=404, detail="not found")
    if not RESULTS_PATH.is_file():
        raise HTTPException(status_code=404, detail="audit results not found")
    return json.loads(RESULTS_PATH.read_text())
