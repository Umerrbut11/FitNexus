"""Checklist 2027-01-02: daily database backups (scripts/backup_db.py). Docker is a fake runner here."""

import importlib.util
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

spec = importlib.util.spec_from_file_location("backup_db", Path(settings.BASE_DIR) / "scripts" / "backup_db.py")
backup_db = importlib.util.module_from_spec(spec)
sys.modules["backup_db"] = backup_db
spec.loader.exec_module(backup_db)

GOOD_DUMP = b"PGDMP" + b"\x00" * 2048


class FakeRunner:
    def __init__(self, output: bytes = GOOD_DUMP, code: int = 0):
        self.output, self.code, self.calls = output, code, []

    def __call__(self, cmd, out_path, env):
        self.calls.append((cmd, env))
        out_path.write_bytes(self.output)
        return self.code


class BackupTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = self.tmp / ".env"
        self.env.write_text("POSTGRES_USER=fitnexus\nPOSTGRES_PASSWORD=S3cret-Pw-2027\nPOSTGRES_DB=fitnexus\n")
        self.out = self.tmp / "backups"

    def run_backup(self, runner=None, keep=14, day=2, hour=3):
        return backup_db.backup(
            out_dir=self.out, env_path=self.env, compose_file=Path("docker-compose.yml"), keep=keep,
            runner=runner or FakeRunner(), now=datetime(2027, 1, day, hour, 4),
        )

    def test_a_dated_dump_with_the_password_only_in_the_environment(self):
        runner = FakeRunner()
        path = self.run_backup(runner)
        self.assertEqual(path.name, "fitnexus_20270102_0304.dump")
        cmd, env = runner.calls[0]
        self.assertEqual(cmd[:5], ["docker", "compose", "-f", "docker-compose.yml", "exec"])
        self.assertIn("-Fc", cmd)
        self.assertFalse(any("S3cret" in part for part in cmd))
        self.assertEqual(env["PGPASSWORD"], "S3cret-Pw-2027")

    def test_a_failed_empty_or_wrong_dump_is_not_kept(self):
        for runner in (FakeRunner(code=1), FakeRunner(output=b""), FakeRunner(output=b"not a dump" * 200)):
            with self.assertRaises(backup_db.BackupError):
                self.run_backup(runner)
        self.assertEqual(list(self.out.glob("*.dump")), [])

    def test_only_the_newest_are_kept_and_other_files_are_left_alone(self):
        for day in range(1, 6):
            self.run_backup(keep=3, day=day)
        (self.out / "notes.txt").write_text("keep me")
        self.run_backup(keep=3, day=6)
        names = sorted(p.name for p in self.out.glob("*.dump"))
        self.assertEqual(names, [f"fitnexus_2027010{d}_0304.dump" for d in (4, 5, 6)])
        self.assertTrue((self.out / "notes.txt").exists())

    def test_a_failed_backup_never_deletes_old_ones(self):
        self.run_backup(keep=1, day=1)
        with self.assertRaises(backup_db.BackupError):
            self.run_backup(FakeRunner(code=1), keep=1, day=2)
        self.assertEqual(len(list(self.out.glob("*.dump"))), 1)

    def test_missing_password_and_bad_keep_are_clear_errors(self):
        self.env.write_text("POSTGRES_USER=fitnexus\n")
        with self.assertRaisesRegex(backup_db.BackupError, "POSTGRES_PASSWORD"):
            self.run_backup()
        with self.assertRaises(ValueError):
            self.run_backup(keep=0)
