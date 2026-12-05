"""weave --regroup: a topic past TOPIC_MAX (second topics included) gets one more pass that names it.

Run: uvx pytest tests
"""

import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent
N = 30


@pytest.fixture()
def c(tmp_path, monkeypatch):
    (tmp_path / "wiki" / "sources").mkdir(parents=True)
    (tmp_path / "profile.md").write_text("# Профиль\n")
    items = [{"id": f"a-{n}", "url": f"https://example.org/{n}", "type": "article", "status": "ingested",
              "verdict": "summary", "score": 7, "title": f"Card {n}", "topics": ["wide"],
              "page": f"wiki/sources/Card {n}.md"} for n in range(N)]
    (tmp_path / "catalog.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
    for i in items:
        (tmp_path / i["page"]).write_text(f"---\nid: \"{i['id']}\"\n---\n\n# {i['title']}\n\n**TL;DR:** {i['title']}.\n")
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_regroup_under_test", str(TOOL / "bin" / "compost"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def answer(split):
    """All cards in one topic, or split in two halves."""
    if not split:
        return {"topics": [{"slug": "wide", "title": "Широкая", "about": "всё"}],
                "assign": [{"id": f"a-{n}", "topics": ["wide"]} for n in range(N)]}
    return {"topics": [{"slug": "left", "title": "Левая", "about": "x"}, {"slug": "right", "title": "Правая", "about": "y"}],
            "assign": [{"id": f"a-{n}", "topics": ["left" if n % 2 else "right"]} for n in range(N)]}


def run(c, monkeypatch, replies):
    prompts = []

    def claude_p(prompt, model, system, **kw):
        prompts.append(prompt)
        return {"total_cost_usd": 0.1, "structured_output": replies[len(prompts) - 1]}

    monkeypatch.setattr(c, "claude_p", claude_p)
    cat = c.Catalog()
    topics, cost = c.regroup(cat, list(cat.items.values()), "sonnet")
    return topics, cost, prompts, cat


def test_wide_topic_gets_a_second_pass(c, monkeypatch):
    topics, cost, prompts, cat = run(c, monkeypatch, [answer(False), answer(True)])
    assert len(prompts) == 2 and f"wide ({N})" in prompts[1]
    assert set(topics) == {"left", "right"} and cost == pytest.approx(0.2)
    assert {t for i in cat.items.values() for t in i["topics"]} == {"left", "right"}


def test_a_second_pass_that_does_not_help_is_ignored(c, monkeypatch):
    topics, _, prompts, _ = run(c, monkeypatch, [answer(False), answer(False) | {"topics": [{"slug": "wide", "title": "Ещё шире", "about": "всё"}]}])
    assert len(prompts) == 2 and topics["wide"]["title"] == "Широкая"


def test_topics_within_the_limit_take_one_call(c, monkeypatch):
    _, _, prompts, _ = run(c, monkeypatch, [answer(True)])
    assert len(prompts) == 1
