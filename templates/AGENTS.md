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
| `wiki/sources/<id>.md` | one card (конспект) per kept source | `compost summarize` (prompts/summarize.md) |
| `wiki/topics/<slug>.md` | synthesis per topic, linking sources | agent (ingest, lint) |
| `wiki/index.md` | catalog of topics | agent |
| `wiki/log.md` | append-only chronology | agent |
| `wiki/queue.md` | "read/watch in full" list | generated: `compost queue` |
| `wiki/_archive/` | stale source cards | `compost archive` |
| `profile.md` | reader's interests and calibration examples; triage and summarize read it | human, agent (calibrate) |
| `skip-hosts.txt` | hosts never captured (e.g. corporate) | human |
| `feedback.jsonl` | the reader's corrections (review, card buttons); `compost calibrate` folds them into the profile | `compost feedback` |
| `AGENTS.md` | these instructions, refreshed by `compost init` | the tool |

Item types: `article`, `github`, `youtube`, `x`. Statuses: `new → captured | failed | skipped → triaged → ingested → archived`
(`ingested` = the source card exists; `woven` date = the agent has merged it into topic pages).
Verdicts: `read` (worth full time), `summary` (the card is enough), `drop`.

## Rules

- Never edit `catalog.jsonl` by hand or with ad-hoc scripts; use `compost` subcommands.
- Never edit `raw/`. If a capture is wrong, fix the extractor and `compost refresh <id>`.
- Wiki prose is in **Russian**. Source titles stay in the original language. Slugs, ids, code: English.
- Links are Obsidian wikilinks: `[[sources/<id>]]`, `[[topics/<slug>]]`.
- Hosts in `skip-hosts.txt` are skipped at intake; never ingest them from anywhere.
- Prefer fewer, denser pages. No filler, no restating the source's structure, no hype adjectives.

## Pipeline (scripted)

```sh
compost import-safari        # optional: iCloud tabs → inbox/ (needs Full Disk Access)
compost intake               # inbox/* → catalog (normalise, dedupe, skip corp/junk)
compost capture [--retry]    # fetch content → raw/ (links inside tweets become new items: run twice)
compost triage               # claude -p (haiku) verdicts by prompts/triage.md + profile.md
compost report               # HTML for human review → `compost set <id> <verdict> ...`
compost summarize [ids]      # claude -p (sonnet) source cards for read/summary items → wiki/sources/
compost status
compost sync                 # commit the base, pull --rebase, push (one writing machine at a time)
```

## Telegram bot

`compost-bot` long-polls Telegram, serves only `TELEGRAM_OWNER_ID`, writes each message's links to `inbox/tg-*.txt`,
and after 30 s of quiet runs intake → capture → triage → summarize and replies with a card (verdict + конспект) per
link; inline buttons call `compost set`. A reply to a card starts a conversation about that source (full raw text in
context, `claude --resume` for follow-ups); plain text without links is a question to the whole wiki; `/find` is keyword
search. Config: `~/.config/compost/bot.env` (never in the repo). `compost-bot install` sets up a launchd agent;
log: `~/Library/Logs/compost-bot.log`. The bot does not ingest: wiki pages are written by an agent (below).

## Ingest (agent): weave cards into topics

Source cards are written by `compost summarize`. The agent's job is the cross-source layer.
Take a batch from `compost pending -n 10` (tab-separated: id, verdict, score, topics, card path, raw path). For each:

1. Read the card (and the raw file only if the card lacks what a topic page needs). If the card is wrong, fix the
   tool's `prompts/summarize.md` or `profile.md` and run `compost summarize --force <id>` rather than editing it by hand.
2. Add a `## Связи` line to the card for related or contradicting sources you find.
3. For each topic of the item: create or update `wiki/topics/<slug>.md`. **Integrate** — rewrite the synthesis so it
   reflects the new source, don't just append. Note when a source contradicts or supersedes another.
   Topic slugs come from triage; merge near-duplicates instead of creating new ones.
4. Update `wiki/index.md`: every topic with a one-line description and source count.
5. Append to `wiki/log.md`: `## [YYYY-MM-DD] ingest | <id> | <title>`.
6. After the batch: `compost done <id> <id> ...` (marks them woven).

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
- [[topics/<slug>]]; похожие или противоречащие источники [[sources/<id>]].
```

Per type, add one section:
- `youtube`: `## Таймкоды` — 3–8 key moments as `[mm:ss](https://youtu.be/<vid>?t=<sec>) — что там`.
- `github`: `## Статус` — stars, last push, latest release, license, archived; what it is for and when to try it.
- `x`: keep it short; quote the key line verbatim. If the tweet's value is a link, point to that item's card.
- verdict `read`: `## Зачем целиком` — one line on what the card can't convey.

### Topic page template

```markdown
---
topic: <slug>
updated: <YYYY-MM-DD>
---

# <название темы по-русски>

1–3 абзаца: текущее понимание темы по всем источникам. Что устоялось, что спорно, куда движется.

## Ключевые идеи
- тезис — [[sources/<id>]], [[sources/<id2>]]

## Инструменты и проекты
- [[sources/gh-...]] — одна строка: что это и статус

## Открытые вопросы и противоречия
- ...

## Источники
- [[sources/<id>]] — одна строка (score)
```

## Calibrate

After a bulk import the bot's `/review` collects corrections into `feedback.jsonl`; `/calibrate` runs `compost calibrate`
(Sonnet rewrites `profile.md` per the tool's `prompts/calibrate.md`) and `compost triage --again`. Cards are written only
after the control sample agrees ≥ 90%. Review the profile diff in the base's git after each calibration.

### By hand (agent): when the reader disputes a score in a conversation

1. Check the item: catalog `meta`, the card, the raw text. Find why the model scored it so (missing topic in the
   profile, wrong reading of the source, distrust of metadata).
2. If the reader is right: add the missing interest to the matching profile section, and an example to «Калибровка»:
   `**<source>** (what it is) — модель дала N «reason». Читатель: **M**. Why.` One line of why, in the reader's words.
3. `compost summarize --force <id>`; show the new verdict, score and reason. Offer a full re-score
   (`compost summarize --force`, ~$0.05–0.1 per item) when the profile changed a lot.

## Query (agent)

Read `wiki/index.md` → relevant topics → source cards → `raw/` only if detail is missing. Answer in Russian with
`[[sources/<id>]]` citations. If the answer is a useful synthesis that the wiki lacks, offer to file it into a topic page.

## Lint (agent, weekly)

1. `compost due` — kept items past `review_after`.
   - `github`: `compost refresh <id>`, then judge by fresh `pushed`/`archived`/`release`.
   - others: is it still relevant given newer sources in the same topic?
   - Decide per item: `compost keep <id>` or `compost archive <id>`. On archive, remove or mark the source in
     its topic pages so topics only cite live cards.
2. Health checks across `wiki/`: orphan source cards (no topic links them), topics with < 2 sources (merge into a
   neighbour), duplicate topics, contradictions between topic pages, broken `[[links]]`.
3. Append `## [YYYY-MM-DD] lint | kept N, archived M, merged K` to `wiki/log.md`.
