# ai-digest

A weekly email with the AI news worth your two minutes. It arrives on Monday around 10:00 Prague
time, sent from your Gmail account to itself.

## How it works

GitHub Actions runs `python -m digest`, which:

1. **Collects** the past week's items from GitHub, Hacker News, Hugging Face (models and papers),
   RSS feeds and Reddit (`src/digest/collectors/`). A source that fails is skipped.
2. **Selects** the top items of each source, up to its quota (`select.py`).
3. **Asks Claude** to pick and group them (`summarize.py`). Claude answers with item IDs, so every
   link in the email comes from the collected data, not from the model.
4. **Renders and sends** the email through Gmail (`render.py`, `send.py`).

GitHub's scheduler uses UTC and ignores daylight saving time, so the workflow has two schedules and
`schedule.py` lets only the right one send. To change the time, edit the crons in
`.github/workflows/digest.yml` and `CRONS` in `src/digest/schedule.py` together.

## Setup

1. Turn on 2-Step Verification for your Google account (app passwords need it).
2. Create an app password at <https://myaccount.google.com/apppasswords>.
3. Add the three secrets. Run each command in your own terminal, in the repo folder. It prompts for
   the value, so the value stays out of your shell history.

       gh secret set ANTHROPIC_API_KEY
       gh secret set GMAIL_ADDRESS
       gh secret set GMAIL_APP_PASSWORD

   Or use the repo's page: Settings → Secrets and variables → Actions.

Scheduled and manual runs only work once the workflow file is on the `main` branch.

## Running it by hand

On GitHub: Actions tab → **Weekly digest** → **Run workflow**. This sends the email right away,
whatever the day or time.

## Running it locally

You need [uv](https://docs.astral.sh/uv/). Copy the example settings and fill them in:

    cp .env.example .env

`.env` is ignored by git; never commit it.

| Command | What it does | Needs | Cost |
|---|---|---|---|
| `uv run python -m digest --collect-only` | Fetches, prints counts and top items | nothing | free |
| `uv run python -m digest --dry-run` | Prints the email, sends nothing | `ANTHROPIC_API_KEY` | about $0.05 |
| `uv run python -m digest` | **Really sends the email** | all three values | about $0.05 |

Checks to run before a commit:

    uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest

## Changing what you get

Everything is in `config.toml`:

- `enabled_sources`: which sources run.
- `github_topics`, `reddit_subs`, `rss_feeds`: where to look.
- `hn_keywords`, `hn_min_points`: which Hacker News stories count.
- `[quotas]`: how many items of each source are sent to Claude.

A misspelled key stops the run with an error instead of being silently ignored.

## Reading the email

The footer shows:

- **Failed sources**: sources that could not be fetched this week.
- **Items considered**: how many items of each source went into the selection.
- **Claude tokens**: what the Claude call used, or "not available" if there is no answer to count.

A subject starting with `[degraded]` means the Claude step failed. You still get the top items of
each source, without summaries. The reason is in the run's log (Actions tab).

## Troubleshooting

- **Reddit is listed under failed sources every week.** Reddit may block requests from GitHub's
  servers. Remove `"reddit"` from `enabled_sources`.
- **GitHub source fails locally with a rate limit.** Wait a minute, or add `GITHUB_TOKEN=...` (a
  personal access token) to `.env`. It is optional; the workflow has its own token.
- **The run fails.** GitHub emails you about it by default; open the run in the Actions tab to see
  the log. A rejected Gmail login usually means the app password was revoked (changing your Google
  password does that), so create a new one.
- **The emails stopped.** In a public repo, GitHub disables scheduled workflows after 60 days
  without repository activity. Re-enable it in the Actions tab (**Weekly digest** →
  **Enable workflow**) or with `gh workflow enable digest.yml`.
