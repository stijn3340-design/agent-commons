"""Inspect local setup without opening a writable board or exposing its contents."""

import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from .store import SCHEMA_VERSION, Conflict, git


def diagnose(path="."):
    checks = {
        name: {"name": name, "status": "skipped", "message": "Resolve earlier checks first."}
        for name in ("git", "project_root", "board", "schema", "ignored")
    }

    def record(name, ok, message):
        checks[name].update(status="ok" if ok else "error", message=message)

    def report():
        return {
            "ok": all(c["status"] == "ok" for c in checks.values()),
            "checks": list(checks.values()),
        }

    if shutil.which("git") is None:
        record("git", False, "Install Git and make it available on PATH.")
        return report()
    record("git", True, "Git is available.")
    try:
        root = Path(path).resolve()
        at_root = Path(git(root, "rev-parse", "--show-toplevel")).resolve() == root
    except (Conflict, OSError, subprocess.SubprocessError):
        at_root = False
    if not at_root:
        record("project_root", False, "Run at a Git root or use --project with a Git root.")
        return report()
    record("project_root", True, "The project is a Git root.")

    file = root / ".agent-commons" / "board.sqlite3"
    try:
        present = file.is_file() and not file.is_symlink() and not file.parent.is_symlink()
    except OSError:
        present = False
    record(
        "board",
        present,
        "The board is present."
        if present
        else "Use a regular board file and run 'commons init' if missing.",
    )
    if present:
        try:
            wal = file.with_name(file.name + "-wal")
            if wal.exists() and wal.stat().st_size:
                raise sqlite3.OperationalError("Pending WAL data")
            # Immutable read-only access avoids journal/SHM creation, including on failure.
            with closing(
                sqlite3.connect(file.as_uri() + "?mode=ro&immutable=1", uri=True)
            ) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
            record(
                "schema",
                version == SCHEMA_VERSION,
                f"Board schema {version} is supported."
                if version == SCHEMA_VERSION
                else f"Unsupported board schema {version}. Use an installation supporting this version.",
            )
        except (OSError, sqlite3.Error):
            record(
                "schema",
                False,
                "Cannot read board metadata. Close writers to checkpoint WAL, check permissions or restore a backup.",
            )
    try:
        ignored = not git(root, "ls-files", "--", ".agent-commons") and bool(
            git(root, "check-ignore", "--", ".agent-commons/board.sqlite3")
        )
    except (Conflict, OSError, subprocess.SubprocessError):
        ignored = False
    record(
        "ignored",
        ignored,
        "The board is ignored by Git."
        if ignored
        else "Ignore .agent-commons/ and untrack any board files before using the board.",
    )
    return report()
