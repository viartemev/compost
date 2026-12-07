# compost

Turns a backlog of read-later links (open tabs, tweets, YouTube, GitHub repos, articles) into a personal LLM wiki
(Karpathy's "LLM Wiki" pattern): each link is captured, triaged against your profile, summarised into a card, and the
rest is dropped. A Telegram bot takes new links and lets you discuss a source or ask the whole base.

Prompts and wiki prose are in Russian.

## Tool and base

- **Tool** (this repo): code, prompts, templates. Nothing personal.
- **Base**: your data — `profile.md`, `catalog.jsonl`, `raw/`, `wiki/`, `skip-hosts.txt`. Lives in `$COMPOST_HOME`
  (default `~/compost`). Several people (or several bases) share one tool.

The only contract between them is the base layout. The base never contains code; the tool never contains a
profile, links or notes (a pre-commit hook checks it). `AGENTS.md` in a base is the one file the tool owns there:
`compost init` refreshes it after you update the tool.

Keep the base in its own **private** git repo:

```sh
cd ~/compost && git init && git remote add origin git@github.com:<you>/<base-repo>.git
compost sync                 # commit, pull --rebase, push; runs under the catalog lock
```

Let one machine write (the one running the bot); others `git pull` to read. `catalog.jsonl` does not merge well.

## Setup

Requires: [uv](https://docs.astral.sh/uv/), [Claude Code](https://claude.com/claude-code) (`claude -p` does triage and
summaries), `gh` (authenticated), `yt-dlp`, `pdftotext` (poppler); optional `lightpanda` for JS-only pages.

```sh
ln -s "$PWD/bin/compost" ~/.local/bin/compost
ln -s "$PWD/bin/bot" ~/.local/bin/compost-bot
compost init                 # creates ~/compost (or: compost init <dir>, then export COMPOST_HOME=<dir>)
compost profile              # interview with Claude → profile.md
```

## Profile

`profile.md` is what makes the triage yours: who you are, priorities, attention budget (sets the share of `read`),
what counts as junk. Its last section, **Калибровка**, holds examples where you corrected a score ("model gave 5
because X; I want 8 because Y"). Models follow these over the general rubric, so every correction makes the next
verdicts closer. `compost profile` re-runs the interview and asks you to judge a sample of already triaged links.

## Bulk import

Hundreds of old tabs are a different mix than links you send one by one, so a bulk import is triaged (cheap) but not
summarised until an agent (Claude Code, Codex) working in the base has checked the verdicts. Drop the export into
`inbox/` and ask the agent; the steps are in the base's `AGENTS.md`: `compost pipeline` (capture + triage, ≈ $0.001
per link), check failures and verdicts against the profile, ask you about a short list of borderline links,
`compost calibrate` + `compost triage --again`, then `compost summarize` and `compost weave`.

Every manual verdict (👍/👎 under a card, or your answer to the agent) is stored in `feedback.jsonl` in the base and is
never re-triaged.
Dropped links stay in the catalog, so a later profile can bring them back.

## Pipeline

```sh
compost intake               # inbox/* → catalog (normalise, dedupe, skip hosts from skip-hosts.txt)
compost capture              # fetch content → raw/
compost triage               # haiku: verdict, score, topics
compost summarize            # sonnet: source cards → wiki/sources/, final verdict on the full text
compost weave [--regroup]    # entities, topic pages, card links, index (sonnet)
compost lint                 # cards past review_after: keep or archive (GitHub by fresh data, the rest by Sonnet)
compost pipeline             # intake + capture + triage until nothing new
compost paste <id> [file]    # a failed link (paywall, login, JS-only): capture it from its text or PDF
compost status | queue | report | set <id> <verdict>
compost find <words> [--eval]  # keyword search; --eval checks the base's search-eval.jsonl
compost scout [names] [--dry-run]  # new links from the sources in compost.toml → scout.jsonl
compost feedback item <id> <verdict|ok> | topic <slug> <mine|best|not-mine|ok> | why <target> <text>
compost calibrate            # fold feedback into profile.md
```

GitHub repos archived or without commits for 6 months are dropped by rule before triage. Costs: triage ≈ $0.001 per
link, a card $0.01–0.2.

## Models

By default every model call runs on Claude Code (`claude -p`): triage on Haiku, the rest on Sonnet. `compost.toml`
in the base (created by `compost init`, everything commented out) maps a task (`triage`, `summarize`, `weave`, `lint`,
`calibrate`) to `provider:model`; a provider is Claude Code or any OpenAI-compatible endpoint (OpenRouter, Ollama,
LM Studio, `mlx_lm.server`, a LiteLLM gateway). API keys stay out of the file: a provider names an environment
variable, set in the shell or in `~/.config/compost/llm.env`. Answers from other providers are checked against the
task's JSON Schema and sent back once when they miss. `compost status` prints the routing; `--model provider:model`
overrides it for one run. The bot's conversations stay on Claude Code: they use its tools and sessions.

A weaker model writes worse cards and topic pages without any error: move `triage` first, and `summarize` or `weave`
only after comparing a few cards and `compost find --eval`.

## Sources

The reverse direction: instead of waiting for links, the base looks for them. `[[sources]]` tables in `compost.toml`
name collectors and their settings; `compost scout` runs them and keeps new candidates in `scout.jsonl` (30 days),
skipping links the catalog already has, judged or dropped, and repeats of earlier runs. Candidates stay out of the
catalog until they are judged. Collectors: `hn` (Hacker News via Algolia: the front page and stories with ≥
`min_points`, window `hours`); `arxiv` (the arXiv RSS of `categories`: the day's new and cross-listed papers with
abstracts, no API rate limit; nothing on weekends); `hf-papers` (Hugging Face Daily Papers: the latest papers the
community picked, with upvotes). A paper is its arXiv abstract page whichever source brings it, so one paper from
two sources is one candidate with both sources' signals. Any source can cap its share of a digest with `max_items`.

Each new candidate is scored 0–10 against the profile and the base's topics from what the feed shows (title, domain,
points; prompts/scout.md, task `scout`, Haiku: under a cent a day for Hacker News). `compost digest` takes the best
ones not shown yet (`[digest]`: `min_score` 6, `max_items` 7, `days` 3) into the catalog as *pending* links: captured,
triaged and summarized into `digest/` (Sonnet, up to $0.2 a link for a paper), outside the wiki: no wiki card, no queue place and
no bulk `summarize` until the reader's 👍. Feedback on them is marked `via: digest`, and calibration reads it as "what
to show", not "what to keep".

## Telegram bot

Config in `~/.config/compost/bot.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_ID`), never in a repo. `compost-bot` runs
long polling; `compost-bot install` installs a launchd agent for the current base. Send links → cards with verdict
and summary; 👍 keeps a source (writes its card if missing), 👎 drops it, both are feedback for calibration. Reply
to a card to discuss the source, or to a failed link's card with its PDF or text to capture it from that; plain text is a question to the whole base; `/find` is keyword search; `/weave`
rebuilds topics and links. Every night the bot syncs the base; on Mondays it runs `compost lint` first.
When `compost.toml` has `[[sources]]`, every morning at 9 the bot runs `compost scout` and `compost digest` and sends
a heading and then a card per link, the same card a sent link gets: verdict, конспект, 👍/👎, reply to discuss
(`/digest` runs it now). 👍 moves the card into the wiki; 👎 or no answer keeps it out. Nothing worth showing: no
message.

## Wiki

`compost weave` builds the layer across the cards: entities (concepts, tools, models, companies, people met in
two or more cards), a synthesis page per topic, links between cards, and the index. The model reads and writes
prose; merging names, every link and every list are code, so links point to pages that exist. `--regroup`
re-cuts the topics of the whole base. Open `wiki/` of the base as an Obsidian vault.

## License

MIT
