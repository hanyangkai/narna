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


def _on_store(call: ast.Call, method: str) -> bool:
    """ArtifactStore(...).<method>(...)"""
    func = call.func
    return (isinstance(func, ast.Attribute) and func.attr == method and isinstance(func.value, ast.Call)
            and getattr(func.value.func, "id", "") == "ArtifactStore")


def open_to_the_team(source: str) -> list[int]:
    """Lines that make a chat or file without its owner, or read a file without asking who may see it."""
    found = []
    for func in ast.walk(ast.parse(source)):
        if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = [node for node in ast.walk(func) if isinstance(node, ast.Call)]
        checked = any(getattr(call.func, "attr", "") == "can_see_file" for call in calls)
        for call in calls:
            owned = any(keyword.arg == "owner" for keyword in call.keywords)
            if (getattr(call.func, "attr", "") == "get_or_create" or _on_store(call, "save")) and not owned:
                found.append(call.lineno)
            elif _on_store(call, "get") and not checked:
                found.append(call.lineno)
    return sorted(set(found))


class RepoRules(unittest.TestCase):
    def test_chats_and_files_keep_their_owner(self) -> None:
        self.assertEqual(open_to_the_team("def f():\n    chats.get_or_create()\n    ArtifactStore(ws).save(title='a')\n    ArtifactStore(ws).get('b')"), [2, 3, 4])
        found = [
            f"{path.relative_to(REPO)}:{line}"
            for path in sorted((REPO / "web/backend/app").rglob("*.py"))
            for line in open_to_the_team(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(found, [], "Pass owner=principal, or check ChatAccess.can_see_file before using the file")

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
