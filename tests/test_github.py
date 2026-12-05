"""GitHub items: the staleness rule spares popular repos; a link to a folder is captured by the folder's README.

Run: uvx pytest tests
"""

import argparse
import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent

LONG_AGO = "2020-01-01"


@pytest.fixture()
def c(tmp_path, monkeypatch):
    (tmp_path / "catalog.jsonl").write_text("")
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_github_under_test", str(TOOL / "bin" / "compost"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def repo(stars, pushed=LONG_AGO, archived=False):
    return {"id": "gh-o--r", "type": "github", "meta": {"stars": stars, "pushed": pushed, "archived": archived}}


def test_stale_small_repo_dropped(c):
    assert c.stale_repo(repo(120)).startswith("нет коммитов")


def test_stale_popular_repo_left_to_model(c):
    assert c.stale_repo(repo(c.GH_POPULAR)) is None


def test_archived_dropped_however_popular(c):
    assert c.stale_repo(repo(200_000, archived=True)) == "репозиторий в архиве"


def fake_api(calls, folder_readme="# Knowledge wiki\n"):
    def gh_api(path, raw=False):
        calls.append(path)
        if path == "repos/o/r":
            return {"full_name": "o/r", "description": "A collection of quickstarts", "stargazers_count": 10,
                    "forks_count": 1, "created_at": "2024-01-01T00:00:00Z", "pushed_at": "2026-11-01T00:00:00Z",
                    "archived": False}
        if path.startswith("repos/o/r/readme/"):
            return folder_readme
        if path == "repos/o/r/readme":
            return "# Root README\n"
        return None
    return gh_api


def test_folder_link_captures_folder_readme(c, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "gh_api", fake_api(calls))
    title, _, body = c.capture_github({"url": "https://github.com/o/r/tree/main/agents/wiki"})
    assert "repos/o/r/readme/agents/wiki?ref=main" in calls
    assert title == "o/r/agents/wiki"
    assert "# Knowledge wiki" in body and "Root README" not in body


def test_folder_without_readme_falls_back_to_repo(c, monkeypatch):
    monkeypatch.setattr(c, "gh_api", fake_api([], folder_readme=None))
    title, _, body = c.capture_github({"url": "https://github.com/o/r/tree/main/agents/wiki"})
    assert title == "o/r — A collection of quickstarts"
    assert "Root README" in body


def test_retry_skips_what_the_reader_dropped(c, monkeypatch):
    (c.ROOT / "catalog.jsonl").write_text("".join(json.dumps(i) + "\n" for i in [
        {"id": "a-down", "url": "https://example.org/down", "type": "article", "status": "failed"},
        {"id": "a-dropped", "url": "https://example.org/dropped", "type": "article", "status": "failed",
         "verdict": "drop", "override": True}]))
    fetched = []
    monkeypatch.setattr(c, "capture_one", lambda cat, it: fetched.append(it["id"]))
    c.cmd_capture(c.Catalog(), argparse.Namespace(retry=True, type=None, limit=None, workers=1))
    assert fetched == ["a-down"]
