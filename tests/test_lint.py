"""compost lint on a throwaway base, with the network and the model stubbed: what is kept, archived or left alone.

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
PAST, FUTURE = "2020-01-01", "2999-01-01"


def card(iid, typ, title, review_after, ingested="2026-01-01", topics=("agents",)):
    return {"id": iid, "url": f"https://example.org/{iid}", "type": typ, "status": "ingested", "verdict": "summary",
            "score": 7, "title": title, "topics": list(topics), "review_after": review_after, "ingested": ingested,
            "shelf": "normal", "reason": "по профилю", "page": f"wiki/sources/{title}.md",
            "meta": {"repo": f"o/{iid}", "pushed": "2026-01-01"} if typ == "github" else {}}


ITEMS = [
    card("gh-live", "github", "live", PAST),
    card("gh-stale", "github", "stale", PAST),
    card("gh-gone", "github", "gone", PAST),
    card("gh-flaky", "github", "flaky", PAST),
    card("a-old", "article", "Old news", PAST),
    card("a-classic", "article", "Classic essay", PAST),
    card("a-newer", "article", "Newer take", FUTURE, ingested="2026-06-01"),
    card("a-fresh", "article", "Not due", FUTURE),
]


@pytest.fixture()
def run(tmp_path, monkeypatch):
    for d in ("wiki/sources", "wiki/_archive", "raw"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "profile.md").write_text("# Профиль\n")
    (tmp_path / "wiki" / "log.md").write_text("# Лог\n")
    (tmp_path / "catalog.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in ITEMS))
    for i in ITEMS:
        (tmp_path / i["page"]).write_text(f"---\nid: \"{i['id']}\"\n---\n\n# {i['title']}\n\n**TL;DR:** {i['title']}.\n")
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_lint_under_test", str(TOOL / "bin" / "compost"))
    c = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(c)

    def capture_github(it):
        if it["id"] == "gh-gone":
            raise c.Dead("404")
        if it["id"] == "gh-flaky":
            raise RuntimeError("HTTP 502")
        pushed = c.TODAY if it["id"] == "gh-live" else "2020-01-01"
        return it["title"], {"repo": f"o/{it['id']}", "pushed": pushed, "archived": False, "stars": 10}, "README"

    prompts = []

    def claude_p(prompt, model, system, **kw):
        prompts.append(prompt)
        return {"total_cost_usd": 0.01, "structured_output": {"items": [
            {"id": "a-old", "keep": False, "reason": "заменён Newer take"},
            {"id": "a-classic", "keep": True, "reason": "не устарело"}]}}

    woven = []
    monkeypatch.setattr(c, "capture_github", capture_github)
    monkeypatch.setattr(c, "claude_p", claude_p)
    monkeypatch.setattr(c, "cmd_weave", lambda cat, args: woven.append(args))
    c.cmd_lint(c.Catalog(), argparse.Namespace(model="sonnet"))
    return c, c.Catalog().items, prompts, woven, tmp_path


def test_repos_by_fresh_data(run):
    c, items, _, _, base = run
    assert items["gh-live"]["status"] == "ingested" and items["gh-live"]["review_after"] > c.TODAY
    assert items["gh-stale"]["status"] == "archived" and (base / "wiki/_archive/stale.md").exists()
    assert items["gh-gone"]["status"] == "archived" and items["gh-gone"]["reason"] == "по профилю"


def test_a_failed_refresh_leaves_the_card_for_next_week(run):
    _, items, _, _, _ = run
    flaky = items["gh-flaky"]
    assert flaky["status"] == "ingested" and flaky["review_after"] == PAST
    assert "error" not in flaky and "attempts" not in flaky and flaky["reason"] == "по профилю"


def test_model_judges_the_rest_against_newer_cards(run):
    _, items, prompts, _, base = run
    assert len(prompts) == 1 and "Newer take" in prompts[0]  # the newer card of the same topic is shown
    assert "## a-fresh ·" not in prompts[0]  # a card not yet due is not judged
    assert items["a-old"]["status"] == "archived" and not (base / "wiki/sources/Old news.md").exists()
    assert items["a-classic"]["status"] == "ingested" and items["a-classic"]["review_after"] > PAST
    assert items["a-fresh"]["review_after"] == FUTURE


def test_archiving_rewrites_topics_and_logs(run):
    _, _, _, woven, base = run
    assert len(woven) == 1
    assert "lint | kept 2, archived 3" in (base / "wiki" / "log.md").read_text()


def test_keep_brings_an_archived_card_back(run):
    c, _, _, _, base = run
    c.cmd_keep(c.Catalog(), argparse.Namespace(ids=["a-old"]))
    it = c.Catalog().items["a-old"]
    assert it["status"] == "ingested" and it["page"] == "wiki/sources/Old news.md" and "archived" not in it
    assert (base / "wiki/sources/Old news.md").exists() and not (base / "wiki/_archive/Old news.md").exists()
