"""Finds script that cannot run in a page the model wrote. One wrong bracket stops every button on the page."""

from __future__ import annotations

import re

_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S | re.I)
_NOT_CODE = re.compile(r"""\btype\s*=\s*["']?(?!module\b|text/javascript\b|application/javascript\b)[\w/+.-]+""", re.I)


def script_error(page: str) -> str:
    """The first line of script that is not valid JavaScript, or an empty text. Without the parser installed nothing is checked."""
    try:
        import tree_sitter_javascript
        from tree_sitter import Language, Parser
    except ImportError:
        return ""
    parser = Parser(Language(tree_sitter_javascript.language()))
    for attributes, code in _SCRIPT.findall(page):
        if _NOT_CODE.search(attributes) or not code.strip():
            continue
        node = parser.parse(code.encode()).root_node
        if not node.has_error:
            continue
        while not (node.is_error or node.is_missing):
            inner = next((child for child in node.children if child.has_error or child.is_missing), None)
            if inner is None:
                break
            node = inner
        return code.split("\n")[node.start_point[0]].strip()[:400] or "(empty line)"
    return ""
