"""compost search on a throwaway base: relevance order, word forms, any word counts, dropped links by their gist.

Run: uvx pytest tests
"""

import argparse
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent

ITEMS = [
    {"id": "gh-zoekt", "url": "https://github.com/sourcegraph/zoekt", "type": "github", "status": "triaged",
     "verdict": "summary", "score": 5, "title": "sourcegraph/zoekt — Fast trigram based code search",
     "gist": "Быстрый поиск по коду всей компании, движок Sourcegraph."},
    {"id": "a-memory", "url": "https://example.org/memory", "type": "article", "status": "triaged",
     "verdict": "summary", "score": 9, "title": "Agent memory in practice",
     "gist": "Как устроена память агентов: лог, поиск, консолидация."},
    {"id": "a-go-leaks", "url": "https://example.org/go", "type": "article", "status": "triaged",
     "verdict": "summary", "score": 9, "title": "Finding leaks in Go services",
     "gist": "Утечки памяти в сервисах на Go и как их искать."},
    {"id": "a-intro", "url": "https://example.org/intro", "type": "article", "status": "triaged",
     "verdict": "drop", "score": 3, "title": "Learning in public",
     "gist": "Вводные заметки: attention, KV cache, quantization.", "reason": "Базовый уровень"},
    {"id": "yt-talk", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "type": "youtube", "status": "ingested",
     "verdict": "summary", "score": 7, "title": "A talk", "page": "wiki/sources/A talk.md"},
    {"id": "gh-evalkit", "url": "https://github.com/acme/evalkit", "type": "github", "status": "triaged",
     "verdict": "summary", "score": 6, "title": "acme/evalkit — Evals for LLM agents",
     "gist": "Фреймворк для тестов LLM-приложений."},
    {"id": "a-quant-ru", "url": "https://example.org/quant", "type": "article", "status": "triaged",
     "verdict": "drop", "score": 3, "title": "Сжатие моделей", "gist": "Квантизация весов до 4 бит на Mac."},
    {"id": "a-skipped", "url": "https://example.org/skipped", "type": "article", "status": "skipped",
     "title": "zoekt mirror", "reason": "skip-hosts.txt"},
] + [  # filler: «агент» everywhere, so it says little on its own
    {"id": f"a-agents-{n}", "url": f"https://example.org/agents/{n}", "type": "article", "status": "triaged",
     "verdict": "summary", "score": 9, "title": f"Agents news {n}", "gist": "Новости про агентов и агента."}
    for n in range(8)
]


@pytest.fixture(scope="module")
def compost(tmp_path_factory):
    base = tmp_path_factory.mktemp("base")
    (base / "catalog.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in ITEMS))
    (base / "wiki" / "sources").mkdir(parents=True)
    (base / "wiki" / "sources" / "A talk.md").write_text(
        '---\nid: "yt-talk"\n---\n\n# A talk\n\n**TL;DR:** Песочницы для агентов: microVM и gVisor.\n\n'
        "## Связи\n\n- [[topics/Безопасность]]\n")
    os.environ["COMPOST_HOME"] = str(base)
    loader = importlib.machinery.SourceFileLoader("compost_under_test", str(TOOL / "bin" / "compost"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def ids(compost, query):
    return [i["id"] for i in compost.search(compost.Catalog(), query)]


def test_exact_name_comes_first(compost):
    assert ids(compost, "zoekt")[0] == "gh-zoekt"


def test_word_forms_and_relevance_over_score(compost):
    hits = ids(compost, "памяти агентов")
    assert hits[0] == "a-memory"  # both words, though the Go article and the filler score as high
    assert hits.index("a-memory") < hits.index("a-go-leaks")


def test_any_word_counts(compost):
    assert ids(compost, "поиск по кодовой базе компании")[0] == "gh-zoekt"


def test_dropped_link_is_found_by_its_gist(compost):
    assert ids(compost, "KV cache")[0] == "a-intro"


def test_card_text_is_searched_without_its_links(compost):
    assert ids(compost, "песочница") == ["yt-talk"]
    assert "yt-talk" not in ids(compost, "Безопасность")  # ## Связи is generated, not content


def test_russian_word_finds_its_english_counterpart(compost):
    assert ids(compost, "оценка агентов")[0] == "gh-evalkit"  # the title says «Evals», the card never says «оценка»


def test_english_word_finds_its_russian_counterpart(compost):
    # gists are Russian, so an English query must reach a source that never says the English word
    assert "a-go-leaks" in ids(compost, "memory")  # «Утечки памяти»
    assert "a-quant-ru" in ids(compost, "quantization")  # «Квантизация»


def test_skipped_items_and_stop_words(compost):
    assert "a-skipped" not in ids(compost, "zoekt mirror")
    assert ids(compost, "для как что") == []


def test_eval_judges_a_broad_query_on_as_many_results_as_it_expects(compost, capsys):
    top2 = [i["title"] for i in compost.search(compost.Catalog(), "агентов")[:2]]
    compost.SEARCH_EVAL.write_text(json.dumps({"q": "агентов", "expect": top2}, ensure_ascii=False) + "\n")
    compost.cmd_find(compost.Catalog(), argparse.Namespace(eval=True, limit=1, query=[]))
    out = capsys.readouterr().out
    assert "2/2  агентов (@2)" in out and "MRR 1.00" in out  # at @1 the second one would count as a miss
