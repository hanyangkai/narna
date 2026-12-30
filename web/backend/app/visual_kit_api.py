"""The kit for animations and 3D, for a page that names it by address, such as the preview in the chat."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response

from uap.artifact_export import visual_kit

router = APIRouter()


@router.get("/v1/visual-kit.js", include_in_schema=False)
def visual_kit_script() -> Response:
    return Response(
        visual_kit(), media_type="text/javascript; charset=utf-8",
        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "cross-origin"},
    )
