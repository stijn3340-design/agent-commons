# Changelog

## Unreleased

- Add `commons doctor` with plain-text and JSON setup diagnostics that leave project files unchanged.

## 0.1.0

First release of Agent Commons. Give separate coding sessions a shared task board in one local Git working tree.

- Register roles and skills, assign or atomically claim tasks, record versioned decisions and hand work to a new owner.
- Request independent proposals, expose them together, and require a peer improvement before deciding.
- Run trusted checks on a clean commit. Failures, newer attempts, owner changes and a different HEAD prevent stale approvals.
- Produce contextual briefs for Codex and Claude Code, GitHub issue drafts and Notion block payloads.
- Run the offline demo with `commons demo`. Python 3.11+ and Git are required.

The board is local and plaintext. Agent IDs are trusted labels. No model calls, remote publishing or automatic Git merges are performed by the CLI.
