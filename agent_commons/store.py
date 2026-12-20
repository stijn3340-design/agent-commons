"""One private SQLite database per working tree. All state changes are transactions."""

import json
import re
import sqlite3
import subprocess
from contextlib import contextmanager
from pathlib import Path


class Conflict(ValueError):
    """The requested transition would violate the board's rules."""


def key(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", value):
        raise Conflict(
            "Use 1–63 lowercase letters, digits, dots, underscores or hyphens. Start with a letter or digit."
        )
    return value


def text(value):
    value = value.strip()
    if not value or len(value) > 4000 or any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise Conflict("Provide 1–4000 characters of plain text.")
    return value


def git(root, *args):
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", *args],
        cwd=root,
        capture_output=True,
        check=False,
        timeout=15,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise Conflict("Expected a Git working tree. Checks need at least one commit.")
    return result.stdout.strip()


SCHEMA_VERSION = 1

SCHEMA = f"""
CREATE TABLE agents (
    id TEXT PRIMARY KEY, role TEXT NOT NULL, responsibility TEXT NOT NULL, skills TEXT NOT NULL
);
CREATE TABLE memory (
    name TEXT NOT NULL, revision INTEGER NOT NULL, value TEXT NOT NULL,
    author TEXT NOT NULL REFERENCES agents, created TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (name, revision)
);
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, owner TEXT REFERENCES agents,
    skill TEXT, gates TEXT NOT NULL, cycle INTEGER DEFAULT 1, completed_at TEXT,
    CHECK (completed_at IS NULL OR owner IS NOT NULL)
);
CREATE TABLE handovers (
    id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks,
    sender TEXT NOT NULL REFERENCES agents, recipient TEXT NOT NULL REFERENCES agents,
    summary TEXT NOT NULL, next_step TEXT NOT NULL, risk TEXT NOT NULL,
    created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE checks (
    id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES tasks,
    cycle INTEGER NOT NULL, name TEXT NOT NULL, actor TEXT NOT NULL REFERENCES agents,
    revision TEXT NOT NULL, result TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE councils (
    id INTEGER PRIMARY KEY, idea TEXT NOT NULL, decision TEXT, chair TEXT REFERENCES agents
);
CREATE TABLE seats (
    council INTEGER NOT NULL REFERENCES councils, agent TEXT NOT NULL REFERENCES agents,
    proposal TEXT, risk TEXT, builds_on TEXT REFERENCES agents, improvement TEXT,
    PRIMARY KEY (council, agent)
);
PRAGMA user_version={SCHEMA_VERSION};
"""


@contextmanager
def board(path=".", *, init=False):
    root = Path(path).resolve()
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise Conflict("Run at the Git root or use --project PATH.")
    directory = root / ".agent-commons"
    file = directory / "board.sqlite3"
    if directory.is_symlink() or file.is_symlink():
        raise Conflict("The board directory and database must not be symbolic links.")
    if git(root, "ls-files", "--", ".agent-commons"):
        raise Conflict("Untrack .agent-commons before using the board.")
    if init:
        directory.mkdir(mode=0o700, exist_ok=True)
        ignore = directory / ".gitignore"
        if ignore.is_symlink() or (ignore.exists() and ignore.read_text().strip() != "*"):
            raise Conflict("Refusing to overwrite an existing board ignore file.")
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
    elif not file.is_file():
        raise Conflict("No board here. Run 'commons init' first.")
    if not git(root, "check-ignore", "--", ".agent-commons/board.sqlite3"):
        raise Conflict("The board must stay outside version control.")
    db = sqlite3.connect(file, timeout=10, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if init:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        db.execute(statement)
            db.commit()
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise Conflict("Unsupported board version. Check your Agent Commons installation.")
        yield Board(root, db)
    finally:
        db.close()


class Board:
    def __init__(self, root, db):
        self.root, self.db = root, db

    @contextmanager
    def write(self):
        # Serialize the read/validate/write sequence, including competing claims.
        self.db.execute("BEGIN IMMEDIATE")
        with self.db:
            yield

    def rows(self, sql, *params):
        return [dict(row) for row in self.db.execute(sql, params)]

    def one(self, sql, *params):
        data = self.rows(sql, *params)
        if not data:
            raise Conflict("No matching record. Check the ID and project.")
        return data[0]

    def agents(self):
        return [
            {**a, "skills": json.loads(a["skills"])}
            for a in self.rows("SELECT * FROM agents ORDER BY id")
        ]

    def agent(self, who):
        row = self.one("SELECT * FROM agents WHERE id=?", key(who))
        return {**row, "skills": json.loads(row["skills"])}

    def register(self, who, role, responsibility, skills):
        with self.write():
            if self.rows("SELECT id FROM agents WHERE id=?", key(who)):
                raise Conflict("Agent already registered.")
            self.db.execute(
                "INSERT INTO agents VALUES (?,?,?,?)",
                (
                    who,
                    text(role),
                    text(responsibility),
                    json.dumps(sorted(set(map(key, skills)))),
                ),
            )
            return self.agent(who)

    def remember(self, name, value, by, expected=None):
        with self.write():
            self.agent(by)
            last = self.one(
                "SELECT coalesce(max(revision),0) AS rev FROM memory WHERE name=?", key(name)
            )["rev"]
            if expected is not None and last != expected:
                raise Conflict(f"Memory changed. Current revision is {last}.")
            self.db.execute(
                "INSERT INTO memory(name,revision,value,author) VALUES(?,?,?,?)",
                (name, last + 1, text(value), by),
            )
            return self.history(name)[0]

    def history(self, name):
        return self.rows("SELECT * FROM memory WHERE name=? ORDER BY revision DESC", key(name))

    def notes(self, query=""):
        return [
            row
            for row in self.rows(
                """SELECT * FROM memory m WHERE revision=(
            SELECT max(revision) FROM memory WHERE name=m.name) ORDER BY rowid DESC"""
            )
            if query.casefold() in (row["name"] + " " + row["value"]).casefold()
        ]

    @staticmethod
    def _task(row):
        state = "done" if row["completed_at"] else "claimed" if row["owner"] else "open"
        return {**row, "state": state, "gates": json.loads(row["gates"])}

    def tasks(self):
        return [self._task(row) for row in self.rows("SELECT * FROM tasks ORDER BY id")]

    def task(self, task):
        return self._task(self.one("SELECT * FROM tasks WHERE id=?", task))

    def qualified(self, who, skill):
        agent = self.agent(who)
        if skill and skill not in agent["skills"]:
            raise Conflict(f"{who} needs the {skill} skill.")

    def add(self, title, gates=(), assign=None, skill=None):
        with self.write():
            if skill is not None:
                key(skill)
            if assign is not None:
                self.qualified(assign, skill)
            required = sorted(set(map(key, gates))) or ["test"]
            cursor = self.db.execute(
                "INSERT INTO tasks(title,owner,skill,gates) VALUES (?,?,?,?)",
                (text(title), assign, skill, json.dumps(required)),
            )
            return self.task(cursor.lastrowid)

    def claim(self, task, by):
        with self.write():
            item = self.task(task)
            if item["state"] != "open":
                raise Conflict(f"Task {task} is {item['state']} by {item['owner']}.")
            self.qualified(by, item["skill"])
            self.db.execute("UPDATE tasks SET owner=? WHERE id=?", (by, task))
            return self.task(task)

    def owned(self, task, by):
        item = self.task(task)
        if item["state"] != "claimed" or item["owner"] != by:
            raise Conflict(f"Task {task} must be active and owned by {by}.")
        return item

    def handover(self, task, by, to, summary, next_step, risk):
        with self.write():
            item = self.owned(task, by)
            self.qualified(to, item["skill"])
            if to == by:
                raise Conflict("Choose a different recipient.")
            self.db.execute(
                """INSERT INTO handovers(task,sender,recipient,summary,next_step,risk)
                              VALUES(?,?,?,?,?,?)""",
                (task, by, to, text(summary), text(next_step), text(risk)),
            )
            self.db.execute("UPDATE tasks SET owner=?,cycle=cycle+1 WHERE id=?", (to, task))
            return self.transfers(task)[0]

    def transfers(self, task):
        self.task(task)
        return self.rows("SELECT * FROM handovers WHERE task=? ORDER BY id DESC", task)
