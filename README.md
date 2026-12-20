# Agent Commons

**Give coding agents a shared record of who owns the work, what changed and which commit passed.**

A small, local CLI for developers working across coding tools. One Git working tree, one SQLite file, no running service. Python 3.11+ and Git are enough. MIT licensed.

[Try it](#try-it-in-one-minute) · [Run a council](#ask-for-independent-reviews) · [Connect tools](docs/integrations.md) · [Architecture](docs/architecture.md) · [Contribute](CONTRIBUTING.md)

![A builder claims a task, a reviewer takes over, and checks at the current Git commit unlock completion.](docs/relay.svg)

Imagine a builder finishes the CSV exporter in one terminal. A reviewer picks up the task in another and finds a quoting bug. Yesterday's green check belongs to yesterday's commit. Agent Commons remembers that distinction, even after both sessions have closed.

## Try it in one minute

Run these commands from a new checkout. Nothing is sent to a model.

```sh
git clone https://github.com/stijn3340-design/agent-commons.git
cd agent-commons
python3 -m agent_commons demo
```

The demo creates a temporary Git repository, registers two **scripted** agents and runs real subprocess checks. It removes its own board when it finishes.

```text
       example  Scripted agents · disposable Git project
         claim  Second claim rejected
       council  Stream into a temporary file, then rename.
      handover  mira → leo
        memory  Dates are ISO 8601.
   first check  exit 1 · Completion blocked
         retry  passed
          task  done
```

For a second, concurrent demo, run `python3 examples/council.py` from the checkout. Two workers read and submit through separate CLI processes. Their example policies are included in [the script](examples/council.py).

## Install the CLI

From the checkout on macOS or Linux, install in a virtual environment. On Windows, use `py -3` and activate with `.venv\Scripts\Activate.ps1` in PowerShell.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
commons --help
```

For a fully offline start, use `python3 -m agent_commons` in the source directory instead of `commons`. Alternatively install the release wheel with `python -m pip install --no-index --no-deps agent_commons-0.1.0-py3-none-any.whl`. There are no runtime dependencies outside the standard library and Git.

## Pass a task between tools

Use the following example in the **clean checkout of Agent Commons**, with the environment above activated and a fresh board. In another repository, substitute its actual test command. Keep working in the same folder or pass `--project PATH` before the subcommand. IDs are local to the board.

```sh
commons init
commons agent add mira --role Builder --owns "Calendar exports" --skill csv
commons agent add leo --role Reviewer --owns "File compatibility" --skill csv

commons memory put dates "Use ISO 8601 in CSV exports." --by mira --expect 0
commons task add "Check the CSV export conventions" --skill csv --gate test
commons task claim 1 --by mira
commons handover 1 --by mira --to leo --summary "Dates are documented" --next "Check the example" --risk "Locale drift"

commons context leo --task 1
commons gate run 1 test --by leo -- python -m unittest discover
commons task done 1 --by leo
commons gate verify 1
```

`gate verify` returns a nonzero exit code if a check is missing, failed, still running or belongs to a different commit or owner cycle. Run it immediately before integrating. A new task defaults to the `test` gate. Repeat `--gate` to require multiple checks. Use `--assign mira` on task creation to assign work directly.

**Try the failure path.** On a fresh task, run a failing command and try to finish it. A failed rerun supersedes the last successful check. `commons task show 1` shows the latest receipts and transfer history. To test a different commit after a task is complete, create a follow-up task.

## Ask for independent reviews

Start with the agents above. In real work, give each reviewer its own session. The CLI reveals the proposals together after the last reviewer submits. Every reviewer then improves a peer's proposal before a registered chair can record a decision.

```sh
commons council open "What if an export stops halfway?" --reviewer mira --reviewer leo
commons council review 1 --by mira --proposal "Stream rows" --risk "Partial output"
commons council show 1
commons council review 1 --by leo --proposal "Stage output" --risk "Extra disk space"
commons council refine 1 --by mira --peer leo --change "Use a sibling temporary file"
commons council refine 1 --by leo --peer mira --change "Stream to staging with a row count"
commons council decide 1 "Stream to a temporary file and rename on success." --by leo
```

`commons council list` lists pending rounds. The next `commons context mira` includes decisions, open invitations, suitable tasks, recent handovers, ranked memory and an inventory of known project files.

## Use from scripts

| Command | What it returns |
| --- | --- |
| `commons --json task list` | Open, claimed and completed tasks |
| `commons doctor` or `commons --json doctor` | Git availability, project root, board presence, schema and ignore status |
| `commons memory list --search dates` | Matches in the current revision of each note |
| `commons memory history dates` | Every revision, newest first |
| `commons context leo --format json` | A versioned working brief |
| `commons context leo --format codex` or `--format claude` | Markdown for a fresh agent session |
| `commons context leo --format github` or `--format notion` | An issue or block payload for review before sending |

Use `--json` before the subcommand. Exit codes are `0` for success, `1` for an unsuccessful check and `2` for invalid input or a refused transition. Runtime errors go to stderr. Argument parsing uses standard argparse messages.

Run `commons doctor` to diagnose setup problems, including before `commons init`. It reports the same
five checks in plain text and JSON, exits `1` if any check fails or is skipped, and creates no files.
It reads only board metadata and prints no notes, full paths, environment values or remote URLs.
Unsupported schemas are reported without migration. If a board has pending SQLite WAL data, close
writers so it can be checkpointed, then retry the diagnostic.

## Scope and trust

- One local working tree shared by trusted processes. No cross-machine syncing, account service or API key. Separate clones and worktrees have separate boards.
- Agent IDs are labels. Anyone with database access can read drafts or impersonate an agent. The council limits accidental anchoring in the CLI.
- Checks run commands **you explicitly provide**, with your permissions and environment. The caller chooses what a check means. Use independent CI and branch protection for enforcement.
- The private board lives at `.agent-commons/board.sqlite3`. Its data is plaintext. Keep secrets out of notes and arguments. Read [SECURITY.md](SECURITY.md) before sharing a brief.

[How it works](docs/architecture.md) · [Integration recipes](docs/integrations.md) · [Roadmap](ROADMAP.md) · [Release notes](CHANGELOG.md)
