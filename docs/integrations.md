# Integration recipes

The built-in adapters are offline renderers. They never install a hook, send a request, read credentials or change project instructions. Treat generated material as project data. Review it before passing it to a model or another service.

## Codex and Claude Code

In the example project, run `commons context leo --format codex` or `commons context leo --format claude`. Copy the reviewed brief into a new session. The corresponding renderers point to `AGENTS.md` and `CLAUDE.md`. Each session can call `commons --json task list`, then `commons task claim ID --by NAME`, and must honor a nonzero result. Give each session a distinct registered ID.

## GitHub and Notion

- `commons context leo --format github` writes a JSON object with `title` and `body` compatible with [GitHub's create-issue endpoint](https://docs.github.com/en/rest/issues/issues#create-an-issue). Check for sensitive material and unintended mentions before sending it.
- `commons context leo --format notion` writes `children` for the [append block children endpoint](https://developers.notion.com/reference/patch-block-children). It splits the Markdown into plain-text paragraphs and refuses a payload too large for one request. The caller chooses the parent, Notion API version and authentication.

Do not redirect output into tracked files. Use private storage outside the checkout. There is no background synchronization or remote authentication in this release.

## Write an adapter

Validate JSON briefs with the published
[brief v1 schema](../agent_commons/brief-v1.schema.json), a JSON Schema 2020-12 document.
It is included in the wheel under `agent_commons/`. Validators can use a downloaded copy
without importing the package. Every field emitted today is required, and `head` and `focus` accept
null. Objects accept additional fields. Consumers must ignore fields they do not recognise so that
new optional fields can be added within `agent-commons/brief-v1`. Removing or renaming a required
field, changing its type or meaning, or expanding an enumerated value set requires a new brief version.

The [empty](../examples/briefs/empty.json), [handover](../examples/briefs/handover.json) and
[pending invitation](../examples/briefs/invitation.json) examples come from disposable boards.
Commit IDs and creation timestamps are normalised for reproducibility. Pending proposal and risk
text is absent from the invitation example. Regenerate and validate them with development tools.

```sh
python examples/generate_briefs.py
python -m pip install jsonschema==4.26.0
python -m unittest tests.test_brief_schema -v
```

CI validates both regenerated and saved examples. Without `jsonschema`, the standard-library suite
still checks fixture generation and skips the schema validation tests. The CLI has no new runtime
dependency.

Read `commons context leo --format json` from standard input. The first version uses the schema identifier `agent-commons/brief-v1`. The focus task can be null. Commit IDs are null until the first commit. A brief contains agent details, suitable open tasks, current assignments, up to three handovers, current-cycle receipts, the five highest ranked notes, pending council actions and the last three decisions.

```sh
commons context leo --format json | python examples/next_step.py
```

See [the example](../examples/next_step.py). A renderer inside the package is a function from that dictionary to a string or JSON-compatible value. Add the function to `ADAPTERS` in `agent_commons/adapters.py` and test the output shape. The CLI never loads executable extensions from the working directory.

## Context selection

Project context reads the branch name, HEAD and filenames from a fixed list of tracked root manifests and guidance files. It does not read their bodies. Memory is ranked by overlapping words in the role, responsibilities, skills and task title. A match in a key counts three times as much as one in a value. Ties favor recent notes. Readers get current revisions only. Use `commons memory history KEY` for the audit trail.
