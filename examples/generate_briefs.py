"""Regenerate synthetic brief fixtures from disposable Git repositories."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_commons import council, gates
from agent_commons.context import snapshot
from agent_commons.store import board


def normalise(value):
    if isinstance(value, list):
        return [normalise(item) for item in value]
    if isinstance(value, dict):
        return {
            key: "2000-01-01 00:00:00"
            if key == "created"
            else "0123456789abcdef0123456789abcdef01234567"
            if key in ("head", "revision", "completed_at") and isinstance(item, str)
            else normalise(item)
            for key, item in value.items()
        }
    return value


def generate():
    examples = {}
    for name in ("empty", "handover", "invitation"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", "-b", "main", directory], check=True)
            if name != "empty":
                (root / "README.md").write_text("Synthetic export example.\n", newline="\n")
                subprocess.run(
                    ["git", "add", "README.md"], cwd=root, check=True, capture_output=True
                )
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=Example",
                        "-c",
                        "user.email=example@example.org",
                        "-c",
                        "commit.gpgsign=false",
                        "commit",
                        "-qm",
                        "Synthetic fixture",
                    ],
                    cwd=root,
                    check=True,
                    capture_output=True,
                )
            with board(root, init=True) as b:
                b.register("red", "Builder", "Implement CSV exports", ["csv"])
                b.register("blue", "Reviewer", "Review CSV exports", ["csv"])
                if name == "handover":
                    b.remember("csv", "Quote fields containing commas.", "red")
                    task = b.add("Implement CSV export", assign="red", skill="csv")
                    b.handover(
                        task["id"],
                        "red",
                        "blue",
                        "The export skeleton is ready.",
                        "Add quoting tests.",
                        "Embedded commas.",
                    )
                    gates.run(b, task["id"], "test", "blue", [sys.executable, "-c", "pass"])
                    b.add("Document the exporter", skill="csv")
                    panel = council.open_council(
                        b, "How should CSV be quoted?", ["red", "blue"]
                    )["id"]
                    for agent in ("red", "blue"):
                        council.submit(
                            b,
                            panel,
                            agent,
                            "review",
                            proposal="Use standard CSV quoting.",
                            risk="Embedded commas.",
                        )
                    for agent, peer in (("red", "blue"), ("blue", "red")):
                        council.submit(
                            b,
                            panel,
                            agent,
                            "refine",
                            peer=peer,
                            improvement="Test embedded commas.",
                        )
                    council.decide(
                        b, panel, "blue", "Use standard CSV quoting and test embedded commas."
                    )
                elif name == "invitation":
                    panel = council.open_council(
                        b, "Review the export design", ["red", "blue"]
                    )["id"]
                    council.submit(
                        b,
                        panel,
                        "red",
                        "review",
                        proposal="PRIVATE PROPOSAL",
                        risk="PRIVATE RISK",
                    )
                examples[name] = normalise(snapshot(b, "blue"))
    return examples


if __name__ == "__main__":
    destination = Path(__file__).resolve().parent / "briefs"
    destination.mkdir(exist_ok=True)
    for name, data in generate().items():
        (destination / f"{name}.json").write_text(
            json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
