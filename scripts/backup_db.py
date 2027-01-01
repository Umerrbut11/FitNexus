"""Automatic PostgreSQL backup for FitNexus (gyms, members, payments, bookings). Checklist 2027-01-02.

Runs pg_dump inside the database container and keeps the newest N dumps:

    python scripts\\backup_db.py                       # docker-compose.yml + .env
    python scripts\\backup_db.py --keep 30 --out D:\\fitnexus-backups

scripts\\backup_db.bat runs it from Windows Task Scheduler (README, "Automatic backups").
Files: backups\\fitnexus_YYYYMMDD_HHMM.dump (pg_dump custom format: compressed, restored with pg_restore).
The folder is git-ignored; the dumps contain members' personal data. Copy them off the laptop too (USB / cloud drive).

Safety rules:
- the password is read from the .env file and passed in the environment, never on the command line;
- a dump is kept only if pg_dump succeeded and the file starts with the PGDMP header;
- old dumps are deleted only after a good new one exists, and only files named fitnexus_*.dump.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STACKS = {"local": (Path("docker-compose.yml"), Path(".env"))}
PREFIX = "fitnexus_"
MIN_BYTES = 512
Runner = Callable[[list[str], Path, dict[str, str]], int]


class BackupError(RuntimeError):
    pass


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def docker_runner(cmd: list[str], out_path: Path, env: dict[str, str]) -> int:
    with out_path.open("wb") as fh:
        return subprocess.run(
            cmd, stdout=fh, env={**os.environ, **env}, check=False, cwd=ROOT
        ).returncode


def _prune(out_dir: Path, keep: int) -> list[Path]:
    dumps = sorted(out_dir.glob(f"{PREFIX}*.dump"))
    removed = dumps[:-keep] if len(dumps) > keep else []
    for p in removed:
        p.unlink()
    return removed


def backup(
    *,
    out_dir: Path,
    env_path: Path,
    compose_file: Path,
    keep: int,
    runner: Runner = docker_runner,
    now: datetime | None = None,
) -> Path:
    if keep < 1:
        raise ValueError("keep must be at least 1")
    env = read_env(env_path)
    user, password = (
        env.get("POSTGRES_USER", "fitnexus"),
        env.get("POSTGRES_PASSWORD", ""),
    )
    database = env.get("POSTGRES_DB", "fitnexus")
    if not password:
        raise BackupError(f"POSTGRES_PASSWORD is not set in {env_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M")
    final = out_dir / f"{PREFIX}{stamp}.dump"
    partial = final.with_suffix(".dump.part")
    cmd = [
        "docker",
        "compose",
        "-f",
        compose_file.as_posix(),
        "exec",
        "-T",
        "-e",
        "PGPASSWORD",
        "db",
        "pg_dump",
        "-U",
        user,
        "-h",
        "127.0.0.1",
        "-Fc",
        database,
    ]
    try:
        code = runner(cmd, partial, {"PGPASSWORD": password})
        if code != 0:
            raise BackupError(
                f"pg_dump failed (exit code {code}); is Docker running and the database up?"
            )
        data = partial.read_bytes()[:5] if partial.exists() else b""
        if partial.stat().st_size < MIN_BYTES or data != b"PGDMP":
            raise BackupError(
                "the dump file is empty or not a PostgreSQL dump; nothing was kept"
            )
        partial.replace(final)
    finally:
        if partial.exists():
            partial.unlink()
    _prune(out_dir, keep)
    return final


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stack", choices=sorted(STACKS), default="local")
    ap.add_argument("--out", type=Path, default=ROOT / "backups")
    ap.add_argument(
        "--keep",
        type=int,
        default=14,
        help="number of newest dumps to keep (default 14)",
    )
    args = ap.parse_args(argv)
    compose_file, env_rel = STACKS[args.stack]
    try:
        path = backup(
            out_dir=args.out,
            env_path=ROOT / env_rel,
            compose_file=compose_file,
            keep=args.keep,
        )
    except (BackupError, OSError) as err:
        print(f"[{datetime.now():%Y-%m-%d %H:%M}] BACKUP FAILED: {err}")
        return 1
    size_kb = path.stat().st_size / 1024
    print(f"[{datetime.now():%Y-%m-%d %H:%M}] backup ok: {path} ({size_kb:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
