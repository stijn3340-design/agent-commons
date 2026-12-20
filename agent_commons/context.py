"""A bounded brief. Never read arbitrary file contents, remote URLs or diffs."""

import re

from .council import queue
from .gates import latest
from .store import Conflict, git


def repository(root):
    paths = git(
        root,
        "ls-files",
        "-z",
        "--",
        "README.md",
        "CONTRIBUTING.md",
        "AGENTS.md",
        "CLAUDE.md",
        "Makefile",
        "Cargo.toml",
        "package.json",
        "go.mod",
        "pyproject.toml",
        "Gemfile",
    )
    try:
        revision = git(root, "rev-parse", "--verify", "HEAD")
    except Conflict:
        revision = None
    return {
        "head": revision,
        "branch": git(root, "branch", "--show-current") or "(detached)",
        "landmarks": paths.strip("\x00").split("\x00") if paths else [],
    }


def terms(value):
    return set(re.findall(r"[\w]{3,}", value.casefold()))


def brief(board, who, task=None, *, exclude_memory=()):
    agent = board.agent(who)
    tasks = board.tasks()
    owned = [t for t in tasks if t["owner"] == who and t["state"] == "claimed"]
    available = [
        t
        for t in tasks
        if t["state"] == "open" and (not t["skill"] or t["skill"] in agent["skills"])
    ]
    focus = board.task(task) if task is not None else next(iter(owned), None)
    query = terms(
        " ".join(
            [
                agent["role"],
                agent["responsibility"],
                *agent["skills"],
                focus["title"] if focus else "",
            ]
        )
    )

    def score(note):
        return 3 * len(query & terms(note["name"])) + len(query & terms(note["value"]))

    excluded = set(exclude_memory)
    memory = sorted(
        (note for note in board.notes() if note["name"] not in excluded),
        key=score,
        reverse=True,
    )[:5]
    return {
        "schema": "agent-commons/brief-v1",
        "repository": repository(board.root),
        "agent": agent,
        "focus": focus,
        "assigned": owned[:8],
        "available": available[:5],
        "memory": memory,
        "inbox": queue(board, who)[:5],
        "handovers": board.transfers(focus["id"])[:3] if focus else [],
        "checks": latest(board, focus) if focus else [],
        "decisions": board.rows("""SELECT id,idea,decision FROM councils
                WHERE decision IS NOT NULL ORDER BY id DESC LIMIT 3"""),
    }


def snapshot(board, who, task=None, *, exclude_memory=()):
    # Keep one read snapshot across tasks, checks, memory and transfers.
    board.db.execute("BEGIN")
    with board.db:
        return brief(board, who, task, exclude_memory=exclude_memory)
