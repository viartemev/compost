"""The bot's morning digest: a heading and a card per link, silence on an empty day. Telegram and compost
subprocesses are stubbed.

Run: uvx pytest tests
"""

import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent


def item(iid, title, gist="", **scout):
    return {"id": iid, "url": f"https://ex.org/{iid}", "type": "article", "status": "triaged", "verdict": "summary",
            "title": title, "gist": gist, "scout": {"source": "hn", "score": 7, "why": f"почему {iid}",
                                                    "signals": {"points": 120, "comments": 30},
                                                    "discussion": f"https://news.ycombinator.com/item?id={iid}"} | scout}


@pytest.fixture()
def bot(tmp_path, monkeypatch):
    (tmp_path / "profile.md").write_text("# Профиль\n")
    items = [item("a1", "Agents & <evals>", "Что внутри"), item("b2", "Qwen5", why="релиз модели")]
    (tmp_path / "catalog.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_bot_under_test", str(TOOL / "bin" / "bot"))
    b = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(b)
    b.sent, b.calls = [], []
    monkeypatch.setattr(b, "send", lambda chat, text, reply_to=None, buttons=None, rows=None, **ctx:
                        b.sent.append({"text": text, "reply_to": reply_to, "rows": rows, "ctx": ctx}) or {"message_id": 1})
    monkeypatch.setattr(b, "tg", lambda method, **p: b.calls.append((method, p)))
    return b


def answer(b, monkeypatch, ids, new_today=40):
    monkeypatch.setattr(b, "compost_cmd", lambda *a, **k: json.dumps({"ids": ids, "new_today": new_today})
                        if a[0] == "digest" else "")


def test_the_digest_is_a_heading_and_a_card_per_link(bot, monkeypatch):
    answer(bot, monkeypatch, ["a1", "b2"])
    bot.morning(7)
    head, a1, b2 = bot.sent
    assert head["text"] == "<b>Дайджест</b> · 2 из 40 новых в лентах"
    assert a1["text"].startswith('<b><a href="https://ex.org/a1">Agents &amp; &lt;evals&gt;</a></b>\nстатья · ▲120 💬30 · ')
    assert '<a href="https://news.ycombinator.com/item?id=a1">обсуждение</a>' in a1["text"]
    assert a1["ctx"] == {"id": "a1"} and b2["ctx"] == {"id": "b2"}


def test_a_digest_card_carries_its_held_summary_and_the_usual_votes(bot, tmp_path):
    (tmp_path / "digest").mkdir()
    (tmp_path / "digest" / "Qwen5.md").write_text("---\nid: b2\n---\n\n# Qwen5\n\n**TL;DR:** Новая модель.\n\n"
                                                  "## Главное\n- открытые веса\n\n## Связи\n\n- —\n")
    it = item("b2", "Qwen5") | {"page": "digest/Qwen5.md", "reason": "по профилю"}
    text, buttons = bot.card(it)
    assert "<b>TL;DR:</b> Новая модель." in text and "• открытые веса" in text and "Связи" not in text
    assert [b["callback_data"] for b in buttons] == [f"v:up:{bot.key('b2')}", f"v:down:{bot.key('b2')}"]


def test_an_empty_day_is_silent_unless_asked(bot, monkeypatch):
    answer(bot, monkeypatch, [], new_today=12)
    bot.morning(7)
    assert bot.sent == []
    bot.morning(7, asked=True)
    assert bot.sent[0]["text"] == "Нового для дайджеста нет (новых в лентах: 12)."


def test_a_paper_without_signals_has_a_clean_line(bot):
    _, sub = bot.title_lines(item("p1", "A Paper", signals={}, discussion=None))
    assert sub == "статья"
