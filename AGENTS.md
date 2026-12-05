# compost (tool)

Code and prompts for compost; see README.md. User data lives in a separate *base* (`$COMPOST_HOME`, default
`~/compost`); its agent instructions are `templates/AGENTS.md`, copied there by `compost init`.

## Layout

- `bin/compost` — CLI (uv script, Python 3.12). `TOOL` = this repo, `ROOT` = the base.
- `bin/bot` — Telegram bot, stdlib only; imports `bin/compost` as a module.
- `bin/report.html` — triage review page template.
- `prompts/` — `triage.md` (rubric for Haiku), `summarize.md` (card format + final verdict for Sonnet),
  `profile-interview.md` (`compost profile`).
- `templates/` — files for a new base.

## Rules

- Nothing personal in this repo: no profile, catalog, captures, tokens, chat ids, employer domains. Personal
  preferences go to the base's `profile.md` (calibration examples included), host lists to `skip-hosts.txt`.
- Prompts stay generic: they describe how to judge against *a* profile, not what this reader likes.
- `.githooks/pre-commit` blocks secrets, base files and private strings of the local base (own domains from
  `skip-hosts.txt`, the bot owner id). Enable once per clone: `git config core.hooksPath .githooks`.
- `templates/AGENTS.md` is owned by the tool: `compost init` refreshes it in existing bases.
- Code, comments, commits in English; prompts and user-facing messages in Russian.
- Tests: `uvx pytest tests` (each builds its own throwaway base). Search changes: also `compost find --eval` on
  your base, before and after.
- Check a change on a throwaway base: `COMPOST_HOME=$(mktemp -d) compost init` → drop a URL into `inbox/` →
  `compost pipeline` → `compost summarize`.
