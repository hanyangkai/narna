"""Mistakes that came back more than once, turned into checks. The list and the reasons are in AGENTS.md."""

from __future__ import annotations

import ast
import unittest
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# How many `except Exception: pass` each part had on 2026-12-30. Lower a number after you remove some; never raise it.
SILENT = {"src": 74, "web/backend/app": 27}


def _swallows(node: ast.AST) -> bool:
    if not isinstance(node, ast.ExceptHandler) or len(node.body) != 1 or not isinstance(node.body[0], ast.Pass):
        return False
    return node.type is None or getattr(node.type, "id", "") in ("Exception", "BaseException")


class RepoRules(unittest.TestCase):
    def test_no_new_silent_failures(self) -> None:
        for root, allowed in SILENT.items():
            found = []
            for path in sorted((REPO / root).rglob("*.py")):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                found += [f"{path.relative_to(REPO)}:{n.lineno}" for n in ast.walk(tree) if _swallows(n)]
            self.assertLessEqual(
                len(found), allowed,
                f"{root} hides {len(found)} errors, {allowed} allowed. Log the new one, or catch the exact error:\n"
                + "\n".join(found),
            )


if __name__ == "__main__":
    unittest.main()
