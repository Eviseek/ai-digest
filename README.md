# AI Weekly Digest

A Python job that collects a week of AI news, has Claude pick and group the most relevant items, and
sends the result as an email every Monday around 10:00 Prague time.

**Stack:** Python 3.12, Claude API, Pydantic, httpx, feedparser, GitHub Actions, pytest, Pyright, Ruff

## What it does

The email has up to 25 entries in four sections: *New models*, *Tools & skills going viral*,
*Worth learning* and *Research*. Each entry is a headline, one sentence and links to its sources. A
section with nothing in it is left out.

<p>
  <img src="docs/images/email-new-models.png" width="300" alt="The digest in Gmail on a phone: subject with the date range, then the New models section with headlines, one-line descriptions and links">
  <img src="docs/images/email-tools.png" width="300" alt="The Tools & skills going viral section, with GitHub links and star counts">
</p>

| Source | What is collected |
|---|---|
| GitHub | New repositories on AI topics, by stars |
| Hacker News | Popular stories with AI keywords, by points |
| Hugging Face | Trending models, and Daily Papers by upvotes |
| RSS | Posts from AI labs and blogs, newest first |

## How it works

```mermaid
flowchart LR
    A[Collect<br>the last 7 days] --> B[Rank each source<br>and cut to its quota]
    B --> C[Merge<br>duplicates]
    C --> D[Claude picks<br>and groups by ID]
    D --> E[Add links<br>and render]
    E --> F[Send by Gmail]
    D -. on failure .-> G[Top items<br>without summaries]
    G --> F
```

1. **Collect** ([`collectors/`](src/digest/collectors)). Each source has its own module that returns
   items in one shared format. A source that fails is skipped and listed in the email's footer.
2. **Select** ([`select.py`](src/digest/select.py)). Items are ranked by stars, points or upvotes
   within their source and cut to a quota. The same page found in several sources becomes one item.
3. **Summarize** ([`summarize.py`](src/digest/summarize.py)). Claude gets the items as JSON and
   returns a structured answer: sections, headlines, one-line descriptions and item IDs.
4. **Render** ([`render.py`](src/digest/render.py)). Code looks up the links from the IDs, so every
   link comes from a source and none from the model. Unknown IDs are dropped, and text from the
   internet is escaped.
5. **Send** ([`send.py`](src/digest/send.py)). The email goes out through Gmail as HTML and plain text.

**Failures.** If the Claude step fails, the email contains the top items of each source without
summaries, and its subject starts with `[degraded]`. If sending fails, the GitHub Actions run fails.

**Schedule** ([`schedule.py`](src/digest/schedule.py)). GitHub's scheduler uses UTC and ignores
daylight saving time. The workflow therefore has two schedules, and the code continues only for the
one that matches Prague's current offset.

**Cost.** One run used 6,810 input and 1,715 output tokens on Claude Opus 5.5, about $0.06.

## Development

The project was built with Claude Code from a written
[spec](docs/superpowers/specs/2026-12-21-ai-digest-design.md) and
[plan](docs/superpowers/plans/2026-12-21-ai-digest-v1.md). AI agents implemented and reviewed each
task. The tests run without network access.

---

## Running it

You need [uv](https://docs.astral.sh/uv/).

    git clone https://github.com/Eviseek/ai-digest.git
    cd ai-digest
    cp .env.example .env    # then fill in your values; git ignores this file

| Command | What it does | Needs |
|---|---|---|
| `uv run python -m digest --collect-only` | Prints what was found (free) | nothing |
| `uv run python -m digest --dry-run` | Prints the email, sends nothing | `ANTHROPIC_API_KEY` |
| `uv run python -m digest` | **Really sends the email** | all three values |

**To get it weekly**, fork the repo, enable workflows in the fork's Actions tab, and add three
secrets. Gmail needs 2-Step Verification and an
[app password](https://myaccount.google.com/apppasswords).

    gh secret set ANTHROPIC_API_KEY
    gh secret set GMAIL_ADDRESS
    gh secret set GMAIL_APP_PASSWORD

To send one right away: Actions tab → **Weekly digest** → **Run workflow**.

**To change what you get**, edit `config.toml`: sources, topics, keywords, feeds and quotas. To change
the time, edit the crons in `.github/workflows/digest.yml` and `CRONS` in `src/digest/schedule.py`
together.

**Checks:**

    uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest

<details>
<summary>Troubleshooting</summary>

- **Reddit** is supported but off by default, because it blocks requests from GitHub's servers. Add
  `"reddit"` to `enabled_sources` to try it.
- **GitHub fails locally with a rate limit.** Wait a minute, or add a personal access token as
  `GITHUB_TOKEN=...` to `.env`.
- **Gmail rejects the login.** The app password was probably revoked, which changing your Google
  password does. Create a new one.
- **The subject says `[degraded]`.** The Claude step failed; the reason is in the run's log.
- **The emails stopped.** GitHub pauses schedules in public repos after 60 days without activity.
  Turn it back on in the Actions tab or with `gh workflow enable digest.yml`.

</details>
