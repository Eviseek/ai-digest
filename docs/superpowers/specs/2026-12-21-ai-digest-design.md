# AI weekly digest: design

Date: 2026-12-21
Status: approved by owner on 2026-12-21

## Intent

A weekly email of what changed in AI: new models, tools and skills going viral, things worth learning, and notable research. The owner is an iOS developer learning AI automation. They want to **skim headlines and click through** to what interests them. The digest is a list of pointers, not a replacement for reading.

It is also a learning project: Python, public APIs, scheduling with GitHub Actions, and using an LLM only for the judgment step.

## Goals

- One email a week, readable in under two minutes.
- Bullet points: **headline, one short line, source link(s)**.
- Four sections: **New models**, **Tools & skills going viral**, **Worth learning**, **Research**. A section with nothing good is left out.
- Popularity ("viral") comes from real numbers (stars, points, upvotes), not from the model's guess.
- Every link in the email came from a source. The model can't invent a link.

## Non-goals

- Deep summaries, tutorials or "how to try this" steps.
- Personalized learning plans or exercises.
- A web archive of past digests (could come later).
- **v2, not now:** viral *older* GitHub repos. Needs last week's star counts saved between runs to compute stars gained.
- Sending to anyone except the owner.

## Anti-goals (failure even if it "works")

- An item that doesn't exist, or a link that points somewhere else than it says.
- Failing silently: a Monday with no email and no sign of why.
- A wall of text. More than ~25 items, or items longer than two lines, defeats the purpose.
- Secrets in the repo (API key, Gmail password).

## Constraints

- Python, in a new **public** GitHub repo `ai-digest` (owner's decision, 2026-12-21). Code and Actions logs are visible to anyone, so nothing private may be logged, and GitHub pauses the schedule after 60 days without repo activity. Local copy at `~/Documents/Moje projekty/Python/ai-digest`. Not part of `reader-web`.
- Runs on **GitHub Actions** on a weekly schedule.
- Sends with **Gmail SMTP using an app password**, from the owner's Gmail to itself. The owner has 2-Step Verification on and can create app passwords (confirmed).
- Claude API, model `claude-opus-5-5`. Expected cost about $0.05 a week.
- Credentials in GitHub Actions secrets only: `ANTHROPIC_API_KEY`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`. Code that runs in CI takes an API key; `ant auth login` is for local runs.
- Tests: the owner decides at plan time (their default is no tests).

## Approaches considered

**Where it runs**
1. **GitHub Actions (picked).** Runs when the Mac is off, secrets are stored encrypted, free at this volume.
2. `launchd` on the Mac. Less setup, but no email when the Mac sleeps. Unreliable for a weekly habit.

**How it sends**
1. **Gmail SMTP + app password (picked).** No new service. The standard library's `smtplib` is enough. Mail to yourself doesn't land in spam. An app password can be revoked without touching the real password.
2. An email API (Resend, Postmark). Better for sending to others, but one more account for mail that only goes to the owner.

**Who writes the links** (builder's call, recorded here)
1. **Claude returns structured JSON that refers to input items by ID; code builds the email (picked).** Claude picks items, assigns sections, writes the headline and the one-liner, and may merge several IDs into one entry when they are the same story. Code looks up each URL from the ID. A made-up link is impossible, and an unknown ID is dropped and logged.
2. Claude writes Markdown with links, and code checks afterwards that each link was in the input. Works, but checking after the fact is weaker than not letting it write links at all.

## How it works

```
GitHub Actions cron (weekly) or manual run
  → collectors: fetch last 7 days from each source
  → normalize to one Item shape, compute score
  → keep the top items of each source up to its quota (~60 in total), then dedupe by normalized URL
  → Claude (structured output): choose ≤ 25, sort into 4 sections, headline + one-liner per entry, item IDs only
  → code: resolve IDs to URLs, render Markdown → HTML (+ plain-text part)
  → Gmail SMTP → owner's inbox
```

### Item shape (all collectors return this)

`id`, `source` (e.g. `github`, `hn`), `title`, `url`, `description` (short, may be empty), `score` (number, comparable within a source), `published_at`, and optional `discussion_url` (e.g. the HN thread).

### Sources (v1)

| Source | What | Notes |
|---|---|---|
| GitHub search API | Repos **created** in the last 7 days, AI-related topics/keywords, sorted by stars | Authenticate with the workflow's `GITHUB_TOKEN` for higher rate limits. Older repos that take off are out of scope for v1 (owner's decision); HN and Reddit usually catch big releases of existing projects |
| Hacker News (Algolia API) | Stories from the last 7 days above a points threshold, AI keywords | Keyword filter in code |
| Hugging Face | Trending models; Daily Papers for research | Daily Papers replaces raw arXiv (already curated) |
| RSS (`feedparser`) | AI lab blogs and a few trusted writers | Feed list in a config file so it is easy to edit |
| Reddit | Top of the week in `r/LocalLLaMA`, `r/ClaudeAI` | **Risk:** Reddit often blocks unauthenticated requests from cloud IPs. If it does, ship without it rather than add OAuth in v1 |

Scores are only compared within a source. Claude gets the score with each item so it can weigh popularity, but the cut to ~60 happens in code.

**The cut to ~60 (builder's call):** a fixed quota per source, ranked by that source's score: GitHub 15, HN 15, HF models 10, HF Daily Papers 10, RSS 10 (RSS has no popularity number, so newest first), Reddit 10 if it works. If a source returns fewer items, the leftover quota is not moved to other sources. The cut comes before the dedupe across sources, so a page stays if any of its sources selects it; slots freed by the dedupe are not refilled. Quotas live in the config file so they are easy to tune.

### The Claude step

- One request with structured output (Pydantic schema): sections → entries → `{headline, line, item_ids[]}`.
- Prompt: only use the given items; one line per entry, plain language; prefer things useful to a developer; leave out marketing fluff, minor version bumps and duplicates.
- `effort: "low"`. This is sorting and short writing, not hard reasoning.
- Server-side refusal fallback on (`fallbacks: "default"`); check `stop_reason` before reading output.
- Log `response.usage` in the Actions output so real cost is visible.

### The email

- Subject: `AI this week — <date range>`.
- HTML from Markdown, plus a plain-text part (multipart/alternative).
- Entry format: **headline** — one line. [source](url) · [discussion](url) when there is one. GitHub entries show their star count (for a repo created this week, that equals stars gained).
- Footer: sources that failed this week, item counts, and token usage.

### Schedule and failure handling

- **Monday 10:00 Europe/Prague**, all year (owner's decision). GitHub cron is in UTC and doesn't know about daylight saving time, so the workflow has two schedules: `0 8 * * 1` (10:00 in summer, CEST) and `0 9 * * 1` (10:00 in winter, CET). A first step reads `github.event.schedule` to see which one fired and continues only if it matches Prague's current offset, so exactly one run sends each week. This checks *which schedule fired*, not the clock, so it still works when GitHub starts a run late (it often does by some minutes).
- **Manual run** (`workflow_dispatch`, owner's decision): sends immediately, skipping the schedule check.
- A source that fails is skipped and listed in the footer; the digest still goes out.
- If the Claude step fails, send a fallback email with the top items per source and no summaries, and mark it as degraded in the subject.
- If sending fails, the workflow fails; GitHub emails the owner about failed runs by default.
- A `--dry-run` flag prints the email instead of sending, for local testing.

## Left to the builder

- Exact keyword and topic lists, points thresholds, and the RSS feed list (verify each feed URL works).
- Markdown→HTML library and the email's styling (keep it plain).
- Project tooling (`uv` + `pyproject.toml` suggested) and module layout.
- How to normalize URLs for dedupe (strip tracking params, trailing slashes).
