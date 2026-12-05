"""The generated end of a topic page: repos as a table, the rest as a list, and every link still parses back.

If `cited` missed a link in the table, weave would think the page stale and rewrite it with the model on every run.
Run: uvx pytest tests
"""

import importlib.machinery
import importlib.util
import os
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent

CARDS = [
    {"id": "gh-a--tool", "type": "github", "verdict": "summary", "score": 7, "page": "wiki/sources/tool — does things.md",
     "title": "a/tool — does things", "meta": {"repo": "a/tool", "description": "Does | things", "stars": 7616,
                                                 "pushed": "2026-12-02", "archived": False}},
    {"id": "gh-b--old", "type": "github", "verdict": "summary", "score": 7, "page": "wiki/sources/old.md",
     "title": "b/old", "meta": {"repo": "b/old", "stars": 120, "pushed": "2024-01-01", "archived": True}},
    {"id": "a-post", "type": "article", "verdict": "read", "score": 9, "page": "wiki/sources/A post.md",
     "title": "A post", "meta": {}},
]


@pytest.fixture(scope="module")
def compost(tmp_path_factory):
    os.environ["COMPOST_HOME"] = str(tmp_path_factory.mktemp("base"))
    loader = importlib.machinery.SourceFileLoader("compost_topics_under_test", str(TOOL / "bin" / "compost"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def test_repos_table_then_other_sources(compost):
    lines = compost.sources_section(CARDS).splitlines()
    assert lines[0].startswith("| Репозиторий |")
    assert lines[2] == "| [[sources/tool — does things\\|a/tool]] | Does · things | 7.6k | 2026-12-02 | 7/10 |"
    assert lines[3] == "| [[sources/old\\|b/old]] |  | 120 | архив | 7/10 |"
    assert lines[-1] == "- [[sources/A post|A post]] — 📖 9/10"


def test_every_source_link_parses_back(compost, tmp_path):
    page = tmp_path / "topic.md"
    page.write_text(f"# Topic\n\nText.\n\n## Источники\n\n{compost.sources_section(CARDS)}\n")
    assert compost.cited(page) == {"tool — does things", "old", "A post"}
