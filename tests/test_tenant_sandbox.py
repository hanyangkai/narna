"""Tenant sandbox path checks, container spec, and hosted Gemini job routing."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class TenantPathTests(unittest.TestCase):
    def test_workspace_stays_inside_one_tenant(self):
        from uap.tenant_sandbox import SandboxError, workspace_for_path

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            org = root / "org_7" / ".uap" / "agent-workspace"
            org.mkdir(parents=True)
            guest = root / "guest" / "abc123"
            guest.mkdir(parents=True)
            self.assertEqual(workspace_for_path(org, root=root), (root / "org_7").resolve())
            self.assertEqual(workspace_for_path(guest, root=root), guest.resolve())
            with self.assertRaises(SandboxError):
                workspace_for_path(root / "guest", root=root)
            with self.assertRaises(SandboxError):
                workspace_for_path(root.parent, root=root)

    def test_container_mounts_only_that_workspace(self):
        from uap.tenant_sandbox import container_spec

        spec = container_spec(
            image="narna-vps-api",
            host_workspace="/var/lib/docker/volumes/narna_tenants/_data/org_7",
            command=["python", "-m", "uap.sandbox_worker"],
            env=["UAP_SHELL_BACKEND=local"],
            network="bridge",
        )
        binds = spec["HostConfig"]["Binds"]
        self.assertEqual(binds, ["/var/lib/docker/volumes/narna_tenants/_data/org_7:/work"])
        self.assertEqual(spec["HostConfig"]["Memory"], 512 * 1024 * 1024)
        self.assertNotIn("docker.sock", json.dumps(spec))
        self.assertEqual(spec["HostConfig"]["NetworkMode"], "bridge")
        self.assertIn("ALL", spec["HostConfig"]["CapDrop"])


class SandboxJobTests(unittest.TestCase):
    def test_docker_mode_without_broker_does_not_run_locally(self):
        from uap.tenant_sandbox import SandboxError, run_workspace_job

        with tempfile.TemporaryDirectory() as td:
            workspace = Path(td) / "org_1"
            workspace.mkdir()
            with mock.patch.dict(
                os.environ,
                {"UAP_TENANT_SANDBOX": "docker", "UAP_SANDBOX_SOCK": str(Path(td) / "missing.sock")},
                clear=False,
            ):
                with self.assertRaises(SandboxError):
                    run_workspace_job(workspace, "job1", {"kind": "company"})

    def test_local_company_job_uses_hosted_gemini_router(self):
        from uap.sandbox_worker import job_router

        with mock.patch.dict(
            os.environ,
            {"NANA_GEMINI_API_KEY": "free-gemini", "NANA_OPENROUTER_API_KEY": "", "UAP_JOB_LLM_KEY": ""},
            clear=False,
        ):
            router = job_router()
        self.assertEqual(router.provider, "gemini")
        self.assertTrue(getattr(router, "hosted_free", False))
        self.assertEqual(router.api_key, "free-gemini")

    def test_shell_in_docker_sandbox_mode_uses_broker(self):
        from uap.agent_tools import tool_shell_exec

        with tempfile.TemporaryDirectory() as td:
            cwd = Path(td)
            with mock.patch.dict(os.environ, {"UAP_TENANT_SANDBOX": "docker"}, clear=False):
                with mock.patch(
                    "uap.tenant_sandbox.run_shell_in_sandbox",
                    return_value={"ok": True, "backend": "sandbox", "stdout": "ok"},
                ) as run:
                    out = tool_shell_exec({"command": "ls"}, cwd=cwd)
            self.assertEqual(out.get("backend"), "sandbox")
            run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
