"""Human-readable commands and a stable JSON output path for automation."""

import argparse
import json
import sqlite3
import subprocess
import sys

from . import council, gates
from .adapters import ADAPTERS
from .context import snapshot
from .doctor import diagnose
from .store import Conflict, board


def parser():
    cli = argparse.ArgumentParser(
        prog="commons", description="Coordinate agents in one Git working tree."
    )
    cli.add_argument("--project", default=".", help="Git root (defaults to current directory)")
    cli.add_argument("--json", action="store_true", help="Print structured results and errors")
    commands = cli.add_subparsers(dest="command", required=True)

    def group(name, help_text):
        return commands.add_parser(name, help=help_text).add_subparsers(
            dest="action", required=True
        )

    def command(parent, name, help_text, handler, *args, by=False):
        sub = parent.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(handler=handler)
        for arg in args:
            sub.add_argument(arg, type=int if arg in ("task", "council") else str)
        if by:
            sub.add_argument("--by", required=True, help="Registered agent ID")
        return sub

    commands.add_parser("demo", help="Exercise an isolated example with scripted agents")
    commands.add_parser("doctor", help="Inspect Git and board setup without changing files")
    command(commands, "init", "Create or reopen a local board", lambda b, a: {"board": "ready"})
    agents = group("agent", "Register agents and inspect capabilities")
    add = command(
        agents,
        "add",
        "Register an agent",
        lambda b, a: b.register(a.agent, a.role, a.owns, a.skill),
        "agent",
        by=False,
    )
    add.add_argument("--role", required=True)
    add.add_argument("--owns", required=True, help="Responsibility")
    add.add_argument("--skill", action="append", default=[], help="Repeat for each capability")
    command(agents, "list", "Show all agents", lambda b, a: b.agents())

    mem = group("memory", "Keep versioned project knowledge")
    put = command(
        mem,
        "put",
        "Append a new revision",
        lambda b, a: b.remember(a.key, a.value, a.by, a.expect),
        "key",
        "value",
        by=True,
    )
    put.add_argument(
        "--expect", type=int, help="Only write over this revision (0 for a new key)"
    )
    command(mem, "history", "Read all revisions", lambda b, a: b.history(a.key), "key")
    find = command(mem, "list", "Search current knowledge", lambda b, a: b.notes(a.search))
    find.add_argument("--search", default="")

    tasks = group("task", "Create, assign, claim and finish work")
    add = command(
        tasks,
        "add",
        "Create a task",
        lambda b, a: b.add(a.title, a.gate, a.assign, a.skill),
        "title",
    )
    add.add_argument(
        "--gate",
        action="append",
        default=[],
        help="Required check name (repeatable, default test)",
    )
    add.add_argument("--assign", help="Immediately assign to an agent")
    add.add_argument("--skill", help="Require this skill to take ownership")
    command(tasks, "list", "Show the task board", lambda b, a: b.tasks())
    command(
        tasks,
        "claim",
        "Claim an open task",
        lambda b, a: b.claim(a.task, a.by),
        "task",
        by=True,
    )
    command(
        tasks,
        "done",
        "Finish after all checks pass",
        lambda b, a: gates.finish(b, a.task, a.by),
        "task",
        by=True,
    )
    command(tasks, "show", "Show task, handovers and latest checks", details, "task")
    send = command(
        commands,
        "handover",
        "Record context and transfer ownership in one transaction",
        lambda b, a: b.handover(a.task, a.by, a.to, a.summary, a.next, a.risk),
        "task",
        by=True,
    )
    for name in ("to", "summary", "next", "risk"):
        send.add_argument("--" + name, required=True)

    panel = group("council", "Review privately, improve a peer's proposal and decide")
    command(
        panel,
        "list",
        "Show ideas, stages and outstanding reviews",
        lambda b, a: council.queue(b),
    )
    start = command(
        panel,
        "open",
        "Invite two or more agents",
        lambda b, a: council.open_council(b, a.idea, a.reviewer),
        "idea",
    )
    start.add_argument("--reviewer", action="append", required=True)
    command(
        panel,
        "show",
        "Show only completed rounds",
        lambda b, a: council.show(b, a.council),
        "council",
    )
    review = command(
        panel,
        "review",
        "Submit an independent proposal",
        lambda b, a: council.submit(
            b, a.council, a.by, "review", proposal=a.proposal, risk=a.risk
        ),
        "council",
        by=True,
    )
    review.add_argument("--proposal", required=True)
    review.add_argument("--risk", required=True)
    refine = command(
        panel,
        "refine",
        "Improve another reviewer's proposal",
        lambda b, a: council.submit(
            b, a.council, a.by, "refine", peer=a.peer, improvement=a.change
        ),
        "council",
        by=True,
    )
    refine.add_argument("--peer", required=True)
    refine.add_argument("--change", required=True)
    command(
        panel,
        "decide",
        "Save a decision after both rounds",
        lambda b, a: council.decide(b, a.council, a.by, a.decision),
        "council",
        "decision",
        by=True,
    )

    checks = group("gate", "Run and verify checks against a clean commit")
    run = command(
        checks,
        "run",
        "Run a trusted command. Append -- PROGRAM [ARG ...]",
        lambda b, a: gates.run(b, a.task, a.name, a.by, a.argv, a.timeout),
        "task",
        "name",
        by=True,
    )
    run.add_argument("--timeout", default=120, type=int, help="Seconds (1–3600)")
    command(
        checks,
        "verify",
        "Require fresh passes for this commit",
        lambda b, a: gates.verify(b, a.task),
        "task",
    )

    brief = command(
        commands,
        "context",
        "Generate a local brief without sending data",
        lambda b, a: ADAPTERS[a.format or ("json" if a.json else "markdown")](
            snapshot(b, a.agent, a.task)
        ),
        "agent",
    )
    brief.add_argument("--task", type=int)
    brief.add_argument("--format", choices=sorted(ADAPTERS))
    return cli


def details(b, a):
    item = b.task(a.task)
    return {**item, "handovers": b.transfers(a.task), "checks": gates.latest(b, item)}


def human(result):
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        return "\n\n".join(human(row) for row in result) or "(empty)"
    lines = []
    for field, value in result.items():
        if value is None or value == []:
            continue
        if isinstance(value, list):
            if isinstance(value[0], dict):
                lines.append(field + "\n  " + human(value).replace("\n", "\n  "))
                continue
            value = ", ".join(value)
        lines.append(f"{field.replace('_', ' '):>14}  {value}")
    return "\n".join(lines)


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    split = raw.index("--") if "--" in raw else len(raw)
    cli = parser()
    args = cli.parse_args(raw[:split])
    running = args.command == "gate" and args.action == "run"
    if split < len(raw) and not running:
        cli.error("Only gate run accepts a command after --")
    args.argv = raw[split + 1 :]
    try:
        if args.command == "demo":
            from .demo import demo

            result = demo()
        elif args.command == "doctor":
            result = diagnose(args.project)
        else:
            with board(args.project, init=args.command == "init") as db:
                result = args.handler(db, args)
        if args.json or (args.command == "context" and not isinstance(result, str)):
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(human(result))
        if args.command == "doctor":
            return 0 if result["ok"] else 1
        return 1 if running and result["result"] != "passed" else 0
    except (Conflict, ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        print(
            json.dumps({"error": str(exc)}) if args.json else f"commons: {exc}", file=sys.stderr
        )
        return 2
    except KeyboardInterrupt:
        return 130
