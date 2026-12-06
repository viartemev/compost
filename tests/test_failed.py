"""Links that could not be fetched: a PDF linked on GitHub, capture from the reader's text or PDF, refresh, status.

Run: uvx pytest tests
"""

import argparse
import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent
TEXT = "Paywalled essay\n\n" + "The argument of the essay, paragraph after paragraph. " * 10
FAILED = {"id": "a-paywall", "url": "https://example.org/essay", "type": "article", "status": "failed",
          "error": "RuntimeError: HTTP 403", "attempts": 2}


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


@pytest.fixture()
def c(tmp_path, monkeypatch):
    (tmp_path / "catalog.jsonl").write_text("")
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    return load("compost_failed_under_test", TOOL / "bin" / "compost")


def base(c, *items):
    (c.ROOT / "catalog.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))


def test_github_pdf_link_is_read_as_pdf(c, monkeypatch):
    fetched = []
    monkeypatch.setattr(c, "gh_api", lambda path, raw=False: {
        "full_name": "o/r", "description": "Demo", "stargazers_count": 1, "forks_count": 0,
        "created_at": "2026-01-01T00:00:00Z", "pushed_at": "2026-11-01T00:00:00Z", "archived": False}
        if path == "repos/o/r" else None)
    monkeypatch.setattr(c, "http_get", lambda url, timeout=30: fetched.append(url) or (b"%PDF-1.7", "", url))
    monkeypatch.setattr(c, "pdf_text", lambda data: "Whitepaper text")
    _, meta, body = c.capture_github({"url": "https://github.com/o/r/blob/main/docs/paper.pdf"})
    assert fetched == ["https://raw.githubusercontent.com/o/r/main/docs/paper.pdf"]
    assert "## File: docs/paper.pdf\n\nWhitepaper text" in body
    assert meta["format"] == "pdf"


def test_paste_captures_a_failed_item(c, tmp_path):
    base(c, FAILED)
    (tmp_path / "essay.txt").write_text(TEXT)
    c.cmd_paste(c.Catalog(), argparse.Namespace(id="a-paywall", file=str(tmp_path / "essay.txt")))
    it = c.Catalog().items["a-paywall"]
    assert it["status"] == "captured" and "error" not in it
    assert it["title"] == "Paywalled essay" and it["meta"] == {"pasted": True}
    assert "paragraph after paragraph" in (c.ROOT / it["raw"]).read_text()


def test_paste_reads_a_pdf(c, tmp_path, monkeypatch):
    base(c, FAILED)
    (tmp_path / "essay.pdf").write_bytes(b"%PDF-1.7 ...")
    monkeypatch.setattr(c, "pdf_text", lambda data: TEXT)
    c.cmd_paste(c.Catalog(), argparse.Namespace(id="a-paywall", file=str(tmp_path / "essay.pdf")))
    assert c.Catalog().items["a-paywall"]["meta"] == {"pasted": True, "format": "pdf"}


@pytest.mark.parametrize("item, text", [
    (FAILED, "too short"),  # a stray reply, not the source
    (FAILED | {"status": "ingested"}, TEXT),  # already fetched: refresh it instead
])
def test_paste_refuses(c, tmp_path, item, text):
    base(c, item)
    (tmp_path / "in.txt").write_text(text)
    with pytest.raises(SystemExit):
        c.cmd_paste(c.Catalog(), argparse.Namespace(id="a-paywall", file=str(tmp_path / "in.txt")))
    assert c.Catalog().items["a-paywall"]["status"] == item["status"]


def test_refresh_of_a_failed_item_sends_it_to_triage(c, monkeypatch):
    base(c, FAILED, {"id": "a-done", "url": "https://example.org/done", "type": "article", "status": "ingested"})
    monkeypatch.setattr(c, "capture_one", lambda cat, it: it.update(status="captured"))
    c.cmd_refresh(c.Catalog(), argparse.Namespace(ids=["a-paywall", "a-done"]))
    items = c.Catalog().items
    assert items["a-paywall"]["status"] == "captured" and items["a-done"]["status"] == "ingested"


def test_status_counts_skips_by_kind(c, capsys):
    skip = {"type": "article", "status": "skipped"}
    base(c, skip | {"id": "s1", "url": "https://a.org", "reason": "страница продукта → gh-a--a"},
         skip | {"id": "s2", "url": "https://b.org", "reason": "страница продукта → gh-b--b"},
         skip | {"id": "s3", "url": "https://c.org", "reason": "dead: HTTP 404"})
    c.cmd_status(c.Catalog(), argparse.Namespace())
    assert "пропуски: страница продукта 2, dead 1\n" in capsys.readouterr().out


@pytest.fixture()
def bot(c):
    return load("compost_bot_under_test", TOOL / "bin" / "bot")


@pytest.mark.parametrize("msg, want", [
    ({"text": TEXT}, (TEXT.strip(), None)),
    ({"text": "а что там было?"}, None),  # a question, not the source
    ({"document": {"file_id": "F1", "mime_type": "application/pdf", "file_size": 10}}, ("", "F1")),
    ({"document": {"file_id": "F2", "file_name": "essay.TXT"}}, ("", "F2")),
    ({"document": {"file_id": "F3", "mime_type": "image/png"}}, None),
    ({"document": {"file_id": "F4", "mime_type": "application/pdf", "file_size": 30_000_000}}, None),  # over getFile cap
])
def test_bot_takes_text_or_pdf_from_a_reply(bot, msg, want):
    assert bot.pasted(msg) == want
