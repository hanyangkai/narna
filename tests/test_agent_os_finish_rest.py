"""Finish the remaining implementable workspace spec gaps."""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from uap.agent_control import AgentControlStore
from uap.agent_skills import SkillStore
from uap.artifact_export import export_artifact
from uap.connector_settings import ConnectorSettingsStore
from uap.connector_sync import sync_connector
from uap.knowledge_docs import KnowledgeDocStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.oauth_connectors import OAuthTokenStore


class _JsonHandler(BaseHTTPRequestHandler):
    payload = {"embedding": [0.2, 0.4, 0.4]}

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = json.dumps(self.payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        body = json.dumps({"displayName": "Narna Team", "title": "Ke hoach"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


class FinishRestTests(unittest.TestCase):
    def test_disabled_agent_cannot_run(self):
        with tempfile.TemporaryDirectory() as td:
            skill = SkillStore(td).save(name="Ops", body="Lam viec van hanh")
            skill_id = str(skill["skillId"])
            AgentControlStore(td).update(skill_id, disabled=True)
            self.assertTrue(AgentControlStore(td).is_disabled(skill_id))
            with self.assertRaises(ValueError):
                NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(
                    "xin chao",
                    skill_id=skill_id,
                    capture_skill=False,
                )

    def test_provider_embedding_is_used_when_endpoint_returns_a_vector(self):
        server = HTTPServer(("127.0.0.1", 0), _JsonHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        previous_url = os.environ.get("UAP_EMBEDDING_URL")
        previous_key = os.environ.get("UAP_EMBEDDING_KEY")
        os.environ["UAP_EMBEDDING_URL"] = f"http://127.0.0.1:{server.server_address[1]}/embed"
        os.environ["UAP_EMBEDDING_KEY"] = "test-key"
        try:
            with tempfile.TemporaryDirectory() as td:
                row = KnowledgeDocStore(td).ingest(title="Bao cao", text="doanh thu thang ba tang")
                self.assertEqual(row.get("embeddingMode"), "provider")
                self.assertNotIn("providerVector", row)
                hits = KnowledgeDocStore(td).search("doanh thu", principal="owner")
                self.assertEqual(hits[0]["embeddingMode"], "provider")
        finally:
            if previous_url is None:
                os.environ.pop("UAP_EMBEDDING_URL", None)
            else:
                os.environ["UAP_EMBEDDING_URL"] = previous_url
            if previous_key is None:
                os.environ.pop("UAP_EMBEDDING_KEY", None)
            else:
                os.environ["UAP_EMBEDDING_KEY"] = previous_key
            server.shutdown()
            server.server_close()

    def test_local_hash_remains_when_no_embedding_endpoint(self):
        os.environ.pop("UAP_EMBEDDING_URL", None)
        with tempfile.TemporaryDirectory() as td:
            row = KnowledgeDocStore(td).ingest(title="Ghi chu", text="noi dung noi bo")
            self.assertEqual(row.get("embeddingMode"), "local-hash")

    def test_sheets_sync_requires_spreadsheet_id_and_teams_sync_reads_snapshot(self):
        server = HTTPServer(("127.0.0.1", 0), _JsonHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        previous = os.environ.get("UAP_CONNECTOR_API_BASE")
        try:
            with tempfile.TemporaryDirectory() as td:
                OAuthTokenStore(td).save("sheets", "tok")
                with self.assertRaises(ValueError):
                    sync_connector(td, "sheets")
                ConnectorSettingsStore(td).save("sheets", {"spreadsheetId": "sheet-1"})
                os.environ["UAP_CONNECTOR_API_BASE"] = f"http://127.0.0.1:{server.server_address[1]}"
                sheet = sync_connector(td, "sheets")
                self.assertEqual(sheet["status"], "synced")
                OAuthTokenStore(td).save("teams", "tok")
                teams = sync_connector(td, "teams")
                self.assertEqual(teams["status"], "synced")
                self.assertIn("Narna Team", str(teams.get("summary") or ""))
        finally:
            if previous is None:
                os.environ.pop("UAP_CONNECTOR_API_BASE", None)
            else:
                os.environ["UAP_CONNECTOR_API_BASE"] = previous
            server.shutdown()
            server.server_close()

    def test_pptx_has_cover_layout_and_bullets(self):
        with tempfile.TemporaryDirectory() as td:
            payload, _mime, name = export_artifact(
                {"title": "Ke hoach", "text": "Muc tieu\nTang doanh thu\nGiu khach"},
                "pptx",
            )
            self.assertTrue(name.endswith(".pptx"))
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                presentation = archive.read("ppt/presentation.xml").decode("utf-8")
                cover = archive.read("ppt/slides/slide1.xml").decode("utf-8")
                body = archive.read("ppt/slides/slide2.xml").decode("utf-8")
            self.assertIn("sldSz", presentation)
            self.assertIn("a:off", cover)
            self.assertIn("Ke hoach", cover)
            self.assertIn("buChar", body)


if __name__ == "__main__":
    unittest.main()
