import contextlib
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent_commons.cli import main
from agent_commons.store import board


class TestDoctor(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="commons # ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def call(self, expected=0, project=None, plain=False):
        output, errors = io.StringIO(), io.StringIO()
        args = ["--project", str(project or self.root)]
        if not plain:
            args.append("--json")
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            self.assertEqual(main([*args, "doctor"]), expected)
        self.assertEqual(errors.getvalue(), "")
        text = output.getvalue()
        self.assertNotIn(str(self.root), text)
        return text if plain else json.loads(text)

    def files(self):
        return {
            str(p.relative_to(self.root)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in self.root.rglob("*")
            if p.is_file()
        }

    def test_healthy_board_and_plain_output_agree_without_writes(self):
        with board(self.root, init=True) as b:
            b.register("red", "Builder", "Work", [])
            b.remember("private", "do not print this note", "red", None)
        before = self.files()
        result = self.call()
        self.assertTrue(result["ok"])
        self.assertEqual(
            [(c["name"], c["status"]) for c in result["checks"]],
            [(name, "ok") for name in ("git", "project_root", "board", "schema", "ignored")],
        )
        plain = self.call(plain=True)
        for check in result["checks"]:
            self.assertIn(check["name"], plain)
            self.assertIn(check["message"], plain)
        self.assertNotIn("do not print this note", plain + json.dumps(result))
        self.assertEqual(self.files(), before)

    def test_missing_board_does_not_initialise_it(self):
        before = self.files()
        result = self.call(expected=1)
        self.assertFalse(result["ok"])
        self.assertIn("commons init", str(result))
        plain = self.call(expected=1, plain=True)
        for check in result["checks"]:
            self.assertIn(check["message"], plain)
            self.assertIn(check["status"], plain)
        self.assertEqual(self.files(), before)

    def test_missing_ignore_rule(self):
        with board(self.root, init=True):
            pass
        (self.root / ".agent-commons/.gitignore").unlink()
        before = self.files()
        result = self.call(expected=1)
        self.assertEqual(result["checks"][-1]["status"], "error")
        self.assertEqual(self.files(), before)

    def test_tracked_board_files_are_reported(self):
        with board(self.root, init=True):
            pass
        subprocess.run(
            ["git", "-C", str(self.root), "add", "-f", ".agent-commons/.gitignore"], check=True
        )
        before = self.files()
        result = self.call(expected=1)
        self.assertEqual(result["checks"][-1]["status"], "error")
        self.assertEqual(self.files(), before)

    def test_unsupported_schema_is_not_migrated(self):
        with board(self.root, init=True) as b:
            b.db.execute("PRAGMA user_version=99")
        before = self.files()
        result = self.call(expected=1)
        self.assertEqual(result["checks"][3]["status"], "error")
        self.assertEqual(self.files(), before)

    def test_corrupt_board_is_not_modified(self):
        directory = self.root / ".agent-commons"
        directory.mkdir()
        (directory / "board.sqlite3").write_bytes(b"private broken database")
        before = self.files()
        result = self.call(expected=1)
        self.assertIn("read", str(result).lower())
        self.assertNotIn("private broken database", str(result))
        self.assertEqual(self.files(), before)

    def test_missing_git_has_no_exception_details(self):
        with mock.patch("agent_commons.doctor.shutil.which", return_value=None):
            result = self.call(expected=1)
        self.assertEqual(result["checks"][0]["status"], "error")

    def test_subdirectory_and_non_git_directory(self):
        child = self.root / "child"
        child.mkdir()
        for project in (child, self.root.parent):
            with self.subTest(project=project):
                result = self.call(expected=1, project=project)
                self.assertEqual(result["checks"][1]["status"], "error")

    def test_unreadable_board_is_sanitised(self):
        with board(self.root, init=True):
            pass
        before = self.files()
        with mock.patch(
            "agent_commons.doctor.sqlite3.connect",
            side_effect=sqlite3.OperationalError("private path"),
        ):
            result = self.call(expected=1)
        self.assertNotIn("private path", str(result))
        self.assertEqual(self.files(), before)

    def test_pending_wal_is_reported_without_writes(self):
        with board(self.root, init=True) as b:
            b.db.execute("PRAGMA journal_mode=WAL")
            b.db.execute("PRAGMA user_version=99")
            before = self.files()
            result = self.call(expected=1)
            self.assertEqual(result["checks"][3]["status"], "error")
            self.assertIn("checkpoint WAL", result["checks"][3]["message"])
            self.assertEqual(self.files(), before)
