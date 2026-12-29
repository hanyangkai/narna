"""Keep tool calls out of the text a person watches while the answer is written."""

from __future__ import annotations

from typing import Callable

_MARKERS = ("```json", "```tool", '{"tool"', '{ "tool"', "{\n", "NARNA_TOOL:")


class StreamGate:
    """Pass text through, but hold back anything that may turn out to be a tool call."""

    def __init__(self, emit: Callable[[str], None]) -> None:
        self._emit = emit
        self._pending = ""
        self._holding = False
        self.shown = ""

    def _show(self, text: str) -> None:
        if text:
            self.shown += text
            self._emit(text)

    def feed(self, piece: str) -> None:
        self._pending += piece
        if self._holding:
            return
        starts = [index for index in (self._pending.find(marker) for marker in _MARKERS) if index >= 0]
        if starts:
            cut = min(starts)
            self._show(self._pending[:cut])
            self._pending = self._pending[cut:]
            self._holding = True
            return
        # Keep a tail that could be the start of a marker split across two pieces.
        keep = 0
        for marker in _MARKERS:
            for size in range(min(len(marker) - 1, len(self._pending)), 0, -1):
                if self._pending.endswith(marker[:size]):
                    keep = max(keep, size)
                    break
        cut = len(self._pending) - keep
        self._show(self._pending[:cut])
        self._pending = self._pending[cut:]

    def flush(self) -> None:
        """The held text was not a tool call, so show it."""
        held, self._pending, self._holding = self._pending, "", False
        self._show(held)
