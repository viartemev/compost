# compost base — LLM wiki for read-later links

Personal knowledge base built from a backlog of open tabs, tweets, videos and repos
(pattern: Karpathy's "LLM Wiki"). Goal: zero open tabs; keep only what is still relevant;
the wiki replaces re-reading.

<!-- Owned by the compost tool: `compost init` overwrites this file. Personal rules go to profile.md. -->

This folder is a *base* (the reader's data). The tool is the `compost` command (a separate repo with the code and
the prompts `prompts/triage.md`, `prompts/summarize.md`); it works on the base in `$COMPOST_HOME`, default `~/compost`.

## Layout

| Path | What | Who writes |
|---|---|---|
| `inbox/` | drop anything with URLs: .txt/.md/.tsv/.html/.json exports, pasted lists | human, bot |
| `catalog.jsonl` | one record per URL: state, verdict, meta | **only `compost`** |
| `raw/<type>/<id>.md` | captured content (article text, README, transcript, tweet) | `compost capture`; immutable |
| `wiki/sources/<title>.md` | one card (конспект) per kept source | `compost summarize` (prompts/summarize.md) |
| `wiki/topics/<title>.md` | synthesis per topic, linking sources | `compost weave` (prompts/weave.md) |
| `wiki/entities/<name>.md` | concept, tool, model, org or person met in ≥ 2 cards: what it is, where it appears | `compost weave` |
| `entities.json` | entity registry: slug → name, type, aliases, one-line about | **only `compost`** |
| `wiki/index.md` | topics and entities | `compost weave` |
| `wiki/log.md` | append-only chronology | `compost weave`, agent |
| `wiki/queue.md` | "read/watch in full" list | generated: `compost queue` |
| `wiki/_archive/` | stale source cards | `compost archive` |
| `digest/<title>.md` | cards of digest links, out of the wiki until the reader's 👍 moves them to `wiki/sources/` | `compost digest` |
| `profile.md` | reader's interests and calibration examples; triage and summarize read it | human, agent (calibrate) |
| `skip-hosts.txt` | hosts never captured (e.g. corporate) | human |
| `compost.toml` | which provider and model run each task (default: Claude Code); no keys | human |
| `scout.jsonl` | candidates from the sources in `compost.toml` (HN, …), not yet judged; kept 30 days | **only `compost`** |
| `feedback.jsonl` | the reader's corrections (👍/👎 in the bot, answers to the agent); `compost calibrate` folds them into the profile | `compost feedback` |
| `search-eval.jsonl` | the reader's search queries with the sources each must find; `compost find --eval` | human, agent |
| `AGENTS.md` | these instructions, refreshed by `compost init` | the tool |

Item types: `article`, `github`, `youtube`, `x`. Statuses: `new → captured | failed | skipped → triaged → ingested → archived`
(`ingested` = the source card exists; `woven` date = `compost weave` has merged it into its topic pages).
Verdicts: `read` (worth full time), `summary` (the card is enough), `drop`.

## Rules

- Never edit `catalog.jsonl` by hand or with ad-hoc scripts; use `compost` subcommands.
- Never edit `raw/`. If a capture is wrong, fix the extractor and `compost refresh <id>`.
  A page that can't be fetched (paywall, login, JS-only) is captured from the reader's text or PDF:
  `compost paste <id> [file]` (the bot does it when the reader answers a failed card with one).
- Wiki prose is in **Russian**. Source titles stay in the original language. Slugs, ids, code: English.
- Links are Obsidian wikilinks: `[[sources/<id>]]`, `[[topics/<slug>]]`.
- Hosts in `skip-hosts.txt` are skipped at intake; never ingest them from anywhere.
- Prefer fewer, denser pages. No filler, no restating the source's structure, no hype adjectives.

## Pipeline (scripted)

```sh
compost import-safari        # optional: iCloud tabs → inbox/ (needs Full Disk Access)
compost intake               # inbox/* → catalog (normalise, dedupe, skip corp/junk)
compost capture [--retry]    # fetch content → raw/ (links inside tweets become new items: run twice)
compost triage               # LLM (haiku) verdicts by prompts/triage.md + profile.md
compost report               # HTML for human review → `compost set <id> <verdict> ...`
compost summarize [ids]      # LLM (sonnet) source cards for read/summary items → wiki/sources/;
                             # a card missing a required section is retried once, then on the next run
compost weave [--regroup]    # entities, topic pages, card links, index (sonnet); --regroup re-cuts all topics
compost lint                 # cards past review_after: keep or archive, unattended; then weave (the bot, Mondays)
compost status
compost find <words>         # keyword search (BM25 by prefix, dropped links too); --eval checks search-eval.jsonl
compost scout [names]        # new links from the sources in compost.toml → scout.jsonl (scored), minus what the base has
compost digest               # today's best scout candidates → catalog (pending), captured, triaged, cards in digest/
compost sync                 # commit the base, pull --rebase, push (one writing machine at a time)
```

## Telegram bot

`compost-bot` long-polls Telegram, serves only `TELEGRAM_OWNER_ID`, writes each message's links to `inbox/tg-*.txt`,
and after 30 s of quiet runs intake → capture → triage → summarize and replies with a card (verdict + конспект) per
link; 👍 under a card keeps it and writes its card, 👎 drops it (both via `compost feedback`). A reply to a
card starts a conversation about that source (full raw text in context, `claude --resume` for follow-ups); plain
text without links is a question to the whole wiki; `/find` is keyword search; `/weave` runs `compost weave` and
`compost sync`. Every night the bot runs `compost sync`, on Mondays `compost lint` first (see Lint). Every morning,
when `compost.toml` has `[[sources]]`, it runs `compost scout` and `compost digest` and sends a heading and a card per
link, like any card (`/digest` runs it now): links the base found itself. They are *pending* in the catalog (field
`scout`): their cards wait in `digest/` and no bulk `summarize` touches them; 👍 moves the card into `wiki/sources/`,
👎 or no answer keeps it out of the wiki.
Config: `~/.config/compost/bot.env` (never in the repo). `compost-bot install` sets up a launchd agent;
log: `~/Library/Logs/compost-bot.log`. The bot does not ingest: wiki pages are written by an agent (below).

## Weave (scripted): the layer across cards

`compost weave` builds everything above the cards. The reader runs it with `/weave` in the bot after new cards
(weekly is enough); an agent runs it after a bulk import:

1. Entities: Sonnet reads new cards in batches with the registry (`entities.json`) and names 2–6 entities per card
   with a one-line note. Only established terms and named things are entities; theses belong in topic pages. Code
   merges spellings and aliases; an entity gets a page once ≥ 2 cards mention it. When the registry has unchecked
   entities, one more call cleans it (prompts/entities-clean.md): merges duplicates, drops non-entities, fixes names.
2. Topics: a topic gets a page once it has ≥ 2 cards. A page is rewritten when a card joined or left it; Sonnet
   integrates the cards into the current text (prompts/weave.md), code appends the source list.
   `--regroup` re-cuts the topics of the whole base first (prompts/regroup.md): use it when topics sprawl.
3. Code rewrites each card's `## Связи` (topics, entities, cards sharing specific entities), `wiki/index.md` and
   appends to `wiki/log.md`. Every link is checked: one that points to no live page becomes plain text.

Topic and entity pages, `## Связи` in cards and the index are generated: don't edit them by hand, they are rewritten.
To change them, change the tool's prompts or the cards. If a card is wrong, fix `prompts/summarize.md` or
`profile.md` and run `compost summarize --force <id>`, then `compost weave`.

Pages are named by title, because Obsidian shows file names in the graph, the file list and tabs; the id or slug is
in each page's frontmatter (`id`, `topic`, `entity`). The wiki is an Obsidian vault: open `wiki/` as a vault.

### Source card template (what `prompts/summarize.md` produces)

```markdown
---
id: <id>
url: <url>
type: <type>
title: "<original title>"
author: <author or channel or repo owner>
published: <YYYY-MM-DD or null>
verdict: <read|summary>
score: <0-10>
topics: [<slug>, ...]
review_after: <YYYY-MM-DD or null>
---

# <original title>

**TL;DR:** 1–2 предложения: что это и главный вывод.

## Главное
- 3–7 пунктов: тезисы, цифры, решения, аргументы. Конкретика, не пересказ оглавления.

## Что взять себе
- 1–3 пункта применительно к profile.md. Если нечего — «—».

## Связи
- generated by `compost weave`: topics, entities, similar cards
```

Per type, add one section:
- `youtube`: `## Таймкоды` — 3–8 key moments as `[mm:ss](https://youtu.be/<vid>?t=<sec>) — что там`.
- `github`: `## Статус` — stars, last push, latest release, license, archived; what it is for and when to try it.
- `x`: keep it short; quote the key line verbatim. If the tweet's value is a link, point to that item's card.
- verdict `read`: `## Зачем целиком` — one line on what the card can't convey.

### Topic page

Format: the tool's `prompts/weave.md`; frontmatter `topic`, `title`, `about`, `updated`, `sources`.

## Calibrate

The reader's corrections land in `feedback.jsonl` (👍/👎 under bot cards, `compost feedback`). `compost calibrate`
(Sonnet rewrites `profile.md` per the tool's `prompts/calibrate.md`) folds the new ones in; then run
`compost triage --again`. Review the profile diff in the base's git after each calibration.

### Bulk import (agent)

The bot only handles links sent one by one. A bulk import (an export dropped into `inbox/`) is checked by the agent
before any card is written:

1. `compost pipeline` (intake, capture, triage; ≈ $0.001 per link), then `compost status`.
2. Check what the code and the model got wrong: failed or empty captures, product pages not mapped to their repo,
   popular repos sent to `drop`, verdicts that contradict «Калибровка» in the profile. Fix the extractor or the
   profile and re-run; never edit the catalog.
3. Taste is the reader's, not the agent's. Show the reader the borderline links (scores 4–6, popular repos in `drop`),
   at most 20, one line each: title, gist, the model's verdict and reason. Record each answer with
   `compost feedback item <id> <read|summary|drop>` and the reader's words with `compost feedback why <id> <text>`;
   then `compost calibrate` and `compost triage --again`.
4. `compost summarize`, then `compost weave`. Report counts and cost.
5. `compost find --eval`: recall and MRR must not fall below the last run. A query with more expected sources than
   the limit is judged on as many results as it expects, so a broad query's list must name every card that answers
   it: add the new ones (look at the cards of its topic, keep only those that answer the query). Then a miss means a
   card or the search needs fixing.

### By hand (agent): when the reader disputes a score in a conversation

1. Check the item: catalog `meta`, the card, the raw text. Find why the model scored it so (missing topic in the
   profile, wrong reading of the source, distrust of metadata).
2. If the reader is right: add the missing interest to the matching profile section, and an example to «Калибровка»:
   `**<source>** (what it is) — модель дала N «reason». Читатель: **M**. Why.` One line of why, in the reader's words.
3. `compost summarize --force <id>`; show the new verdict, score and reason. Offer a full re-score
   (`compost summarize --force`, ~$0.05–0.1 per item) when the profile changed a lot.

## Query (agent)

Read `wiki/index.md` → relevant topics and entities → source cards → `raw/` only if detail is missing. For a name or a
term, `compost find <words>` ranks every judged link, dropped ones included. Answer in Russian with
`[[sources/<id>]]` citations. If the answer is a useful synthesis that the wiki lacks, offer to file it into a topic page.

## Lint

Unattended: the bot runs `compost lint` on Monday nights and reports in the chat when it kept or archived something.
GitHub cards are judged by fresh repo data and the staleness rule; the rest by Sonnet (the tool's `prompts/lint.md`)
against the newer cards of the same topics; archiving runs `compost weave`, and `wiki/log.md` gets a lint line. Every
night the bot also runs `compost sync`. An archived card stays in the catalog: `compost find` still shows it.

When the reader asks an agent for a lint, do the rest by hand:

1. If the reader disputes an archived card: `compost keep <id>` brings it back to the wiki (👍 on its card in the bot
   does the same), then `compost weave`.
2. Health checks: `compost weave` prints topics with a single card and topics over 25 cards (both: `compost weave
   --regroup`, which re-cuts topics to the base's size);
   look for duplicate entities in `wiki/index.md` and contradictions between topic pages; fix the prompts, not pages.
3. Append `## [YYYY-MM-DD] lint | merged K` to `wiki/log.md` if you re-cut topics.
