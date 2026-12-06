"""compost scout on a throwaway base, with the sources' HTTP stubbed: what becomes a candidate and what does not.

Run: uvx pytest tests
"""

import argparse
import importlib.machinery
import importlib.util
import json
import time
import urllib.parse
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent
NOW = int(time.time())


def hit(oid, url, title, points=100, comments=10, text=None):
    return {"objectID": oid, "url": url, "title": title, "points": points, "num_comments": comments,
            "created_at_i": NOW - 3600, "story_text": text}


FRONT = [hit("1", "https://example.org/agents?utm_source=hn", "Agents in production"),
         hit("2", None, "Ask HN: How do you review agent code?", text="<p>We ship <i>a lot</i> of agent PRs</p>")]
POPULAR = [hit("1", "https://example.org/agents?utm_source=hn", "Agents in production"),  # on both lists
           hit("3", "https://github.com/acme/tool", "Show HN: Tool", points=300),
           hit("4", "https://known.example/post", "Already in the base"),
           hit("5", "https://example.org/agents", "Same link, another story")]


@pytest.fixture()
def base(tmp_path, monkeypatch):
    (tmp_path / "profile.md").write_text("# Профиль\n")
    (tmp_path / "catalog.jsonl").write_text(json.dumps(
        {"id": "a-known.example-x", "url": "https://known.example/post", "type": "article", "status": "ingested",
         "verdict": "summary"}) + "\n")
    (tmp_path / "compost.toml").write_text('[[sources]]\ntype = "hn"\nmin_points = 50\n')
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_scout_under_test", str(TOOL / "bin" / "compost"))
    c = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(c)
    calls = []

    def http_get(url, timeout=30):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        calls.append(q)
        hits = FRONT if "front_page" in q["tags"] else POPULAR
        return json.dumps({"hits": hits, "nbPages": 1}).encode(), "application/json", url

    monkeypatch.setattr(c, "http_get", http_get)
    c.calls, c.prompts = calls, []

    def llm(task, prompt, system, schema, model=None):  # scores by title length: stable and easy to check
        c.prompts.append(prompt)
        if "FAIL" in prompt:
            raise RuntimeError("HTTP 529")
        pack = json.loads(prompt.rsplit("```json\n", 1)[1].split("\n```")[0])
        return {"items": [{"id": x["id"], "score": len(x["title"]) % 11, "why": f"про {x['domain']}"} for x in pack]}, 0.01

    monkeypatch.setattr(c, "llm", llm)
    return c


def scout(c, *names, dry_run=False):
    c.cmd_scout(c.Catalog(), argparse.Namespace(names=list(names), dry_run=dry_run, show=15, model=None))
    return c.read_scout()


def test_hn_candidates_skip_the_base_and_repeats(base):
    got = scout(base)
    assert sorted(got) == ["a-example.org-" + base.short_hash("https://example.org/agents"),
                           "a-news.ycombinator.com-" + base.short_hash("https://news.ycombinator.com/item?id=2"),
                           "gh-acme--tool"]
    ask = next(c for c in got.values() if c["title"].startswith("Ask HN"))
    assert ask["url"] == ask["discussion"] == "https://news.ycombinator.com/item?id=2"  # a text post is its thread
    assert ask["text"] == "We ship a lot of agent PRs"
    assert got["gh-acme--tool"] | {"found": None, "scored": None} == {
        "id": "gh-acme--tool", "url": "https://github.com/acme/tool", "type": "github", "source": "hn", "found": None,
        "title": "Show HN: Tool", "text": "", "published": got["gh-acme--tool"]["published"],
        "signals": {"points": 300, "comments": 10}, "discussion": "https://news.ycombinator.com/item?id=3",
        "score": len("Show HN: Tool") % 11, "why": "про github.com", "scored": None}
    assert {q["numericFilters"].split(",")[-1] for q in base.calls} >= {"points>=50"}


def test_a_second_run_moves_only_the_signals(base):
    scout(base)
    POPULAR[1]["points"] = 900
    try:
        got = scout(base)
    finally:
        POPULAR[1]["points"] = 300
    assert len(got) == 3 and got["gh-acme--tool"]["signals"]["points"] == 900


def test_dry_run_remembers_nothing_and_old_candidates_leave(base):
    scout(base, dry_run=True)
    assert not base.SCOUT.exists()
    base.SCOUT.write_text(json.dumps({"id": "old", "url": "https://old.example/", "found": "2020-01-01",
                                      "signals": {}}) + "\n")
    assert "old" not in scout(base)


def test_a_broken_or_unknown_source_does_not_stop_the_rest(base, capsys):
    (base.ROOT / "compost.toml").write_text('[[sources]]\ntype = "nope"\n\n[[sources]]\ntype = "hn"\nname = "broken"\n'
                                            '\n[[sources]]\ntype = "hn"\nname = "hn-main"\n')
    real, state = base.http_get, {"fail": True}

    def flaky(url, timeout=30):  # the first source to call fails, the next one gets answers
        if state.pop("fail", False):
            raise RuntimeError("HTTP 503")
        return real(url)

    base.http_get = flaky
    got = scout(base)
    out = capsys.readouterr().out
    assert "✗ nope: неизвестный type" in out and "✗ broken: HTTP 503" in out
    assert {c["source"] for c in got.values()} == {"hn-main"}


def test_only_named_sources_run(base):
    with pytest.raises(SystemExit, match="нет источников arxiv"):
        scout(base, "arxiv")


def test_candidates_are_scored_once_and_a_failed_batch_waits_for_the_next_run(base, monkeypatch):
    monkeypatch.setattr(base, "SCOUT_BATCH", 1)  # a batch per candidate: only the failing one stays unscored
    POPULAR.append(hit("6", "https://fail.example/", "FAIL"))
    try:
        got = scout(base)
    finally:
        POPULAR.pop()
    assert "score" not in got["a-fail.example-" + base.short_hash("https://fail.example/")]
    assert all("score" in c for i, c in got.items() if not i.startswith("a-fail"))
    prompt = "".join(base.prompts)
    assert "# Профиль читателя" in prompt and "# Темы базы" in prompt and '"points": 300' in prompt
    assert "<p>" not in prompt and "We ship a lot of agent PRs" in prompt
    base.prompts.clear()
    scout(base)  # the source no longer returns the failed one, but it is still waiting for a score
    assert len(base.prompts) == 1 and '"title": "FAIL"' in base.prompts[0] and "Agents in production" not in base.prompts[0]
