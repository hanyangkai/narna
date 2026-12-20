"""Conversation list, search, rename, and delete for agent sessions."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.agent_session import AgentSessionStore, valid_session_id


class AgentSessionStoreTests(unittest.TestCase):
    def test_list_search_rename_delete(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = AgentSessionStore(td)
            first = store.get_or_create(channel="web")
            store.append(first["sessionId"], role="user", content="Plan the Monday campaign")
            store.append(first["sessionId"], role="assistant", content="Here is a draft plan.")
            second = store.get_or_create(channel="desktop")
            store.append(second["sessionId"], role="user", content="Check the budget")

            listed = store.list_sessions()
            self.assertEqual(len(listed), 2)
            self.assertEqual(listed[0]["title"], "Check the budget")

            found = store.list_sessions(query="monday")
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["sessionId"], first["sessionId"])

            renamed = store.rename(first["sessionId"], "Campaign plan")
            self.assertEqual(renamed["title"], "Campaign plan")
            self.assertEqual(store.list_sessions(query="campaign")[0]["title"], "Campaign plan")

            self.assertTrue(store.delete(first["sessionId"]))
            self.assertIsNone(store.get(first["sessionId"]))
            self.assertEqual(len(store.list_sessions()), 1)

    def test_hides_delegate_sessions_and_rejects_path_ids(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = AgentSessionStore(td)
            parent = store.get_or_create(channel="web")
            child = store.get_or_create("sub_abc123", channel="delegate")
            child["parentSessionId"] = parent["sessionId"]
            store._write(child)
            self.assertEqual(len(store.list_sessions()), 1)
            self.assertFalse(valid_session_id("../secret"))
            self.assertIsNone(store.get("../secret"))
            with self.assertRaises(ValueError):
                store.get_or_create("../secret")


if __name__ == "__main__":
    unittest.main()
