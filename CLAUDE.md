# ai-digest

A weekly GitHub Actions job: collectors fetch AI news into `Item`s, Claude picks and groups them,
code renders the email and sends it through Gmail.

## Commands

Check suite, run before every commit:

    uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest

Running the digest:

- `uv run python -m digest`: send the email. It needs `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD`.
- `uv run python -m digest --collect-only`: fetch only, print counts and top items per source.
- `uv run python -m digest --dry-run`: print the email instead of sending it.

## Rules the code must keep

- Claude returns IDs, code owns URLs: every link in the email comes from an `Item`.
- `config.toml` rejects unknown keys, so add the field to `Config` together with the key.

## More

Follow `docs/superpowers/anthropic-guidance.md` for checks, reviews, secrets and calling Claude.
Spec and plan are in `docs/superpowers/`.
