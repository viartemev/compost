"""compost digest on a throwaway base: which scout candidates are shown, and that their cards wait for the reader's 👍.

Capture, triage and the model are stubbed. Run: uvx pytest tests
"""

import argparse
import importlib.machinery
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent


def cand(iid, score, found=None, **kw):
    return {"id": iid, "url": f"https://news.example/{iid}", "type": "article", "source": "hn", "found": found,
            "title": iid.title(), "text": "", "signals": {"points": 100, "comments": 5}, "score": score,
            "why": f"почему {iid}", "discussion": f"https://news.ycombinator.com/item?id={iid}"} | kw


@pytest.fixture()
def c(tmp_path, monkeypatch):
    (tmp_path / "profile.md").write_text("# Профиль\n")
    (tmp_path / "wiki" / "sources").mkdir(parents=True)
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_digest_under_test", str(TOOL / "bin" / "compost"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    today, old = mod.TODAY, "2020-01-01"
    ids = {i: mod.normalize(f"https://news.example/{i}")["id"] for i in ("best", "good", "edge", "low", "shown", "stale", "sent", "release")}
    mod.ids = ids
    mod.CATALOG.write_text(json.dumps({"id": ids["sent"], "url": f"https://news.example/sent", "type": "article",
                                       "status": "ingested", "verdict": "summary"}) + "\n")
    mod.SCOUT.write_text("".join(json.dumps(x) + "\n" for x in [
        cand("best", 9, today), cand("release", 7, today), cand("good", 7, today), cand("edge", 6, today),
        cand("low", 5, today), cand("shown", 8, today, offered="2026-01-01"), cand("stale", 9, old),
        cand("sent", 8, today)]))

    def capture(cat, args):
        for it in cat.items.values():
            if it["status"] == "new":
                raw = mod.RAW / "article" / f"{it['id']}.md"
                raw.parent.mkdir(parents=True, exist_ok=True)
                raw.write_text(f"---\nurl: {it['url']}\n---\n\nТекст страницы {it['url']}\n")
                it.update(status="captured", raw=str(raw.relative_to(tmp_path)))

    def triage(cat, args):  # the release would be dropped from the base, but the digest still shows it
        for it in cat.items.values():
            if it["status"] == "captured":
                verdict = "drop" if it["url"].endswith("release") else "read" if it["url"].endswith("best") else "summary"
                it.update(status="triaged", verdict=verdict, score=7, gist=f"о чём {it['url'][-4:]}", reason="по профилю")

    def llm(task, prompt, *a, **k):  # the summarize model keeps the triage verdict
        verdict = "drop" if "/release" in prompt else "summary"
        return {"card": "**TL;DR:** коротко о главном.\n\n## Главное\n- тезис\n\n## Что взять себе\n- —",
                "verdict": verdict, "score": 3 if verdict == "drop" else 7, "reason": "по профилю", "title": ""}, 0.05

    monkeypatch.setattr(mod, "cmd_capture", capture)
    monkeypatch.setattr(mod, "cmd_triage", triage)
    monkeypatch.setattr(mod, "llm", llm)
    return mod


def digest(c, as_json=True):
    out = io.StringIO()
    with redirect_stdout(out):
        c.cmd_digest(c.Catalog(), argparse.Namespace(json=as_json))
    return json.loads(out.getvalue()) if as_json else out.getvalue()


def fix_scout_ids(c):
    """The fixture wrote readable ids; give candidates the ids normalize() gives their urls, as scout does."""
    rows = [json.loads(x) for x in c.SCOUT.read_text().splitlines()]
    for r in rows:
        r["id"] = c.ids[r["url"].rsplit("/", 1)[1]]
    c.SCOUT.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_picks_the_best_unshown_fresh_candidates_and_skips_what_the_base_has(c):
    fix_scout_ids(c)
    res = digest(c)
    assert res == {"ids": [c.ids[i] for i in ("best", "good", "edge")], "new_today": 7, "skipped": 1}
    cat = c.Catalog()
    rel = cat.items[c.ids["release"]]
    assert rel["verdict"] == "drop" and rel["scout"]["offered"] == c.TODAY and rel["scout"]["score"] == 7
    assert rel["scout"]["skipped"] == "drop" and not rel.get("page")  # triage dropped it: no card, not shown
    assert rel["scout"]["discussion"].endswith("=release") and rel["source"] == "scout:hn"
    offered = {r["url"].rsplit("/", 1)[1] for r in map(json.loads, c.SCOUT.read_text().splitlines()) if r.get("offered")}
    assert offered == {"best", "release", "good", "edge", "shown", "sent"}  # sent: in the base already, never shown
    assert digest(c)["ids"] == []  # a second run shows nothing new


def test_digest_settings_come_from_compost_toml(c):
    fix_scout_ids(c)
    c.CONFIG.write_text("[digest]\nmax_items = 2\nmin_score = 7\n")
    assert digest(c)["ids"] == [c.ids["best"]]  # "release" took the second place, then triage dropped it


def test_a_digest_link_gets_no_wiki_card_or_queue_place_until_the_readers_vote(c, monkeypatch):
    fix_scout_ids(c)
    digest(c)
    cat = c.Catalog()
    best = cat.items[c.ids["best"]]
    child = {"id": "a-child", "url": "https://news.example/child", "type": "article", "status": "triaged",
             "verdict": "summary", "parent": best["id"]}
    cat.items[child["id"]] = child
    assert c.pending(cat, best) and c.pending(cat, child)
    calls = []
    monkeypatch.setattr(c, "llm", lambda *a, **k: calls.append(a) or ({}, 0))
    out = io.StringIO()
    with redirect_stdout(out):
        c.cmd_summarize(cat, argparse.Namespace(ids=[best["id"]], force=False, model=None, held=False))
        c.cmd_queue(cat, argparse.Namespace())
    assert "нечего конспектировать" in out.getvalue() and not calls
    assert "Best" not in (c.WIKI / "queue.md").read_text()

    c.cmd_feedback(cat, argparse.Namespace(kind="item", target=best["id"], rest=["ok"]))
    cat = c.Catalog()
    assert not c.pending(cat, cat.items[best["id"]]) and cat.items[best["id"]]["override"]
    row = json.loads(c.FEEDBACK.read_text().splitlines()[-1])
    assert row["via"] == "digest" and row["answer"] == "ok"


def test_text_output_lists_score_title_and_gist(c):
    fix_scout_ids(c)
    out = digest(c, as_json=False)
    assert "дайджест: 3 из 6 непоказанных" in out and "отсеяно триажем: 1" in out and " 9 Best — о чём best" in out


def test_a_source_can_cap_its_share_of_the_digest(c):
    fix_scout_ids(c)
    rows = [json.loads(x) for x in c.SCOUT.read_text().splitlines()]
    for r in rows:
        if r["url"].endswith(("best", "good")):
            r["source"] = "arxiv"
    c.SCOUT.write_text("".join(json.dumps(r) + "\n" for r in rows))
    c.CONFIG.write_text('[[sources]]\ntype = "hn"\n\n[[sources]]\ntype = "arxiv"\nmax_items = 1\n')
    assert digest(c)["ids"] == [c.ids["best"], c.ids["edge"]]  # "good" is the second arxiv one; "release" is dropped


def test_every_shown_link_gets_a_held_card_outside_the_wiki(c):
    fix_scout_ids(c)
    res = digest(c)
    cat = c.Catalog()
    for iid in res["ids"]:
        it = cat.items[iid]
        assert it["status"] == "triaged" and it["page"].startswith("digest/") and (c.ROOT / it["page"]).exists()
        assert "**TL;DR:** коротко" in (c.ROOT / it["page"]).read_text()
    assert c.ids["release"] not in res["ids"] and not list(c.HELD.glob("Release*"))  # triage dropped it: no card
    assert not list((c.WIKI / "sources").iterdir()) and not c.live_cards(cat)


def test_up_moves_the_held_card_into_the_wiki_down_leaves_it_held(c, monkeypatch):
    fix_scout_ids(c)
    digest(c)
    calls = []
    monkeypatch.setattr(c, "llm", lambda *a, **k: calls.append(a) or ({}, 0))
    best, edge = c.ids["best"], c.ids["edge"]
    with redirect_stdout(io.StringIO()):
        c.cmd_feedback(c.Catalog(), argparse.Namespace(kind="item", target=best, rest=["ok"]))
        c.cmd_feedback(c.Catalog(), argparse.Namespace(kind="item", target=edge, rest=["drop"]))
    cat = c.Catalog()
    kept, dropped = cat.items[best], cat.items[edge]
    assert kept["status"] == "ingested" and kept["page"].startswith("wiki/sources/") and kept["ingested"] == c.TODAY
    assert (c.ROOT / kept["page"]).exists() and not list(c.HELD.glob("Best*"))
    assert "verdict: \"summary\"" in (c.ROOT / kept["page"]).read_text() and c.live_cards(cat) == [kept]
    assert dropped["status"] == "triaged" and dropped["page"].startswith("digest/") and (c.ROOT / dropped["page"]).exists()
    with redirect_stdout(io.StringIO()):
        c.cmd_summarize(cat, argparse.Namespace(ids=[], force=False, model=None, held=False))
    assert not calls  # a kept card is not written twice; held ones wait


def test_the_limits_are_per_day(c):
    fix_scout_ids(c)
    c.CONFIG.write_text("[digest]\nmax_items = 2\n")
    assert digest(c)["ids"] == [c.ids["best"]]  # the release was dropped by triage, so one place is left
    assert digest(c)["ids"] == [c.ids["good"]]  # a restart or /digest the same day fills it; the cap is per day
    assert digest(c)["ids"] == []
