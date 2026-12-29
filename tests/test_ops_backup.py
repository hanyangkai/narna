"""ops/backup/narna-backup with a fake `docker`: what it keeps, what it deletes, and when it refuses."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ops" / "backup" / "narna-backup"

FAKE_DOCKER = """#!/usr/bin/env bash
case "$*" in
  *pg_dump*) printf 'DUMP'; [ -z "${FAKE_DUMP_FAILS:-}" ] || exit 1 ;;
  *pg_restore*) cat > /dev/null ;;
  "volume inspect"*) echo "$FAKE_VOLUME" ;;
  *) exit 9 ;;
esac
"""


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("flock"), "runs on the Linux server only")
class BackupScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.auto = self.dir / "backups" / "auto"
        self.auto.mkdir(parents=True)
        volume = self.dir / "volume"
        volume.mkdir()
        (volume / "org_1.json").write_text("{}")
        (self.dir / "env").write_text("KEY=1\n")
        docker = self.dir / "bin" / "docker"
        docker.parent.mkdir()
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{docker.parent}:{os.environ['PATH']}",
            "FAKE_VOLUME": str(volume),
            "NARNA_BACKUP_CONF": str(self.dir / "none"),
            "NARNA_BACKUP_DIR": str(self.dir / "backups"),
            "NARNA_BACKUP_ENV_FILE": str(self.dir / "env"),
            "NARNA_BACKUP_LOCK": str(self.dir / "lock"),
            "NARNA_BACKUP_MIN_FREE_MB": "1",
        }

    def call(self, command: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), command], env={**self.env, **env}, capture_output=True, text=True, timeout=60
        )

    def names(self) -> list[str]:
        return sorted(p.name for p in self.auto.iterdir())

    def test_backup_is_complete_and_private(self) -> None:
        result = self.call("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        (backup,) = self.auto.iterdir()
        self.assertEqual({p.name for p in backup.iterdir()}, {"db.dump", "tenants.tar.gz", "env", "SHA256SUMS"})
        self.assertEqual(backup.stat().st_mode & 0o077, 0)
        self.assertEqual((backup / "env").stat().st_mode & 0o077, 0)
        subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=backup, check=True)
        self.assertEqual(self.call("status").returncode, 0)

    def test_keeps_7_days_and_4_weeks_and_leaves_other_folders(self) -> None:
        for day in range(1, 29):
            (self.auto / f"202602{day:02d}T193000Z").mkdir()
        (self.auto / "manual-copy").mkdir()
        result = self.call("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        # 7 days: today and 23-28 Feb. 4 weeks: today's, 23-28 Feb, and those ending on Sunday 22 and 15 Feb.
        old = [n for n in self.names() if n.startswith("202602")]
        self.assertEqual([n[6:8] for n in old], ["15", "22", "23", "24", "25", "26", "27", "28"])
        self.assertIn("manual-copy", self.names())

    def test_failed_dump_keeps_old_backups_and_leaves_no_half_backup(self) -> None:
        for day in range(1, 20):
            (self.auto / f"202602{day:02d}T193000Z").mkdir()
        before = self.names()
        self.assertNotEqual(self.call("run", FAKE_DUMP_FAILS="1").returncode, 0)
        self.assertEqual(self.names(), before)

    def test_refuses_when_disk_is_nearly_full(self) -> None:
        result = self.call("run", NARNA_BACKUP_MIN_FREE_MB="999999999")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("free", result.stderr)
        self.assertEqual(self.names(), [])

    def test_status_fails_when_newest_is_old(self) -> None:
        (self.auto / "20260201T193000Z").mkdir()
        self.assertNotEqual(self.call("status").returncode, 0)

    def test_alert_keeps_the_token_out_of_the_process_list(self) -> None:
        curl = self.dir / "bin" / "curl"
        curl.write_text('#!/usr/bin/env bash\necho "$*" > "$FAKE_LOG.args"\ncat > "$FAKE_LOG.stdin"\n')
        curl.chmod(0o755)
        log = self.dir / "curl"
        result = self.call(
            "alert", FAKE_LOG=str(log), NARNA_BACKUP_TELEGRAM_TOKEN="1:secret", NARNA_BACKUP_TELEGRAM_CHAT_ID="42"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        args = Path(f"{log}.args").read_text()
        self.assertIn("chat_id=42", args)
        self.assertNotIn("secret", args)
        self.assertIn("/bot1:secret/sendMessage", Path(f"{log}.stdin").read_text())
        self.assertNotEqual(self.call("alert").returncode, 0)


if __name__ == "__main__":
    unittest.main()
