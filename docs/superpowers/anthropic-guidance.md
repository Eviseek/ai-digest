# How work in this repo follows Anthropic's guidance

Every plan in `docs/superpowers/plans/` and every agent working in this repo follows these rules. A plan names this file instead of repeating them, and adds a line of its own only where it does something differently.

## Sources

Checked on **2026-12-21**. When you re-check them, update this date and any rule that changed.

| Page | Date shown |
|---|---|
| [Best practices for Claude Code](https://code.claude.com/docs/en/best-practices) | none |
| [Common workflows](https://code.claude.com/docs/en/common-workflows) | none |
| [The new rules of context engineering for Claude 5 generation models](https://claude.dev/blog/the-new-rules-of-context-engineering-for-claude-5-generation-models/) | 2026-07-24 |
| [Coding sessions are longer and use more context (Opus 5.5)](https://claude.com/resources/articles/claude-opus-5-5-built-for-coding-sessions-that-use-more-context) | 2026-09-24 |
| [Claude Code power user tips](https://support.claude.com/en/articles/14554000-claude-code-power-user-tips) | "updated this week" |
| Claude API skill / [platform docs](https://platform.claude.com/docs) (for the code that calls Claude) | checked 2026-12-21 |

## Planning and scope

- **Spec, then plan, then build in a fresh session.** The design lives in `docs/superpowers/specs/`, the plan in `docs/superpowers/plans/`. The docs say to write the spec, then "start a fresh session to build from it". When executing in one session, `/clear` between unrelated tasks.
- **Plan mode for anything non-trivial.** Review the plan before any edit. When a task goes sideways, re-plan instead of piling on corrections.
- **A plan covers exactly what it lists.** New ideas (e.g. v2's "older viral repos") get their own spec and plan, so a plan doesn't drift while it's built.
- **Specs point at rich references**, not only prose: the schema, a sample of real API responses saved as fixtures, an example of the expected email.

## Checks and evidence

- **Every task ends with a check that passes or fails.** In this repo: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, and the task's own check (a test if the owner chose tests, otherwise a `--dry-run` with its output).
- **Ask for evidence, not claims.** A task is done only when its report shows the command and its output. "Should work" and "all tests pass" without output don't count.
- **Before reporting done, run the full check suite**, not just the part you touched.
- **Real-world check for anything that talks to the outside:** a collector is done when a dry run printed real items from that source; sending is done when an email arrived (owner confirms).

## Reviews

- **Independent review by a fresh reviewer** (a subagent or `/code-review`) that hasn't seen the implementer's reasoning. Re-asking the same session doesn't count.
- **Review against the spec, skip style.** The reviewer reports gaps that affect correctness or the spec, not taste; otherwise reviewers always find something.

## Context and instructions

- **`CLAUDE.md` stays short** (well under 200 lines): what the repo is for, the exact commands, and gotchas Claude can't see by reading the code. Don't list what the file tree already shows.
- **When Claude makes the same mistake twice, add a line** to `CLAUDE.md`, and prune lines that no longer matter. Curate, don't just append.
- **Plain wording.** No ALL CAPS, no "IMPORTANT", no "think hard": emphasis causes over-application, and effort, not phrasing, controls reasoning depth.
- **Rules that must never bend go in settings or hooks, not prose.** Prose can be skipped; deny rules and hooks are enforced (see Safety).
- **After two failed corrections, `/clear`** and write one better prompt instead of a third correction.
- **Subagents** are for parallel work, noisy output (e.g. exploring an API's raw JSON) and independent review, and should return short summaries.

## Safety and secrets

- **Secrets never enter the repo or the chat.** `ANTHROPIC_API_KEY`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` live in GitHub Actions secrets, and locally in a gitignored `.env`.
- **Enforced in `.claude/settings.json`:** deny `Read(./.env)`; `ask` for `Bash(git push *)`. Deny rules hold in every permission mode.
- **Git:** one branch and PR per task or batch, `main` protected. A person approves merges. Never force-push or commit to `main`.

## Calling Claude from this project's code

- **Model `claude-opus-5-5`.** Changing the model is the owner's decision.
- **Structured output** (`client.messages.parse` with a Pydantic model), never parsing free text.
- **Set `effort` explicitly** (`low` for the digest's sorting step); Opus 5.5's default is `medium`. Thinking can't be disabled on Opus 5.5; lower effort instead.
- **Check `stop_reason` before reading content**; handle `refusal`. Server-side fallbacks are on (`fallbacks: "default"`).
- **Use the SDK's typed errors and built-in retries**; don't write a retry loop or match error strings.
- **Log `response.usage`** so real cost is visible in every run.
- **Never guess SDK names.** Check the Claude API skill or the platform docs before writing an API call.
