"""The bot's morning digest: the message, silence on an empty day, and votes under it. Telegram and compost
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


def test_the_digest_is_one_message_with_a_vote_pair_per_link(bot, monkeypatch):
    answer(bot, monkeypatch, ["a1", "b2"])
    bot.morning(7)
    [m] = bot.sent
    assert m["text"].startswith("<b>Дайджест</b> · 2 из 40 новых в лентах")
    assert '1. <b><a href="https://ex.org/a1">Agents &amp; &lt;evals&gt;</a></b> · ▲120 💬30 · ' in m["text"]
    assert '<a href="https://news.ycombinator.com/item?id=a1">обсуждение</a>' in m["text"]
    assert "Что внутри\n<i>почему a1</i>" in m["text"] and "<i>релиз модели</i>" in m["text"]
    assert [[x["text"] for x in r] for r in m["rows"]] == [["1 👍", "1 👎"], ["2 👍", "2 👎"]]
    assert m["rows"][1][0]["callback_data"] == f"d:up:{bot.key('b2')}" and m["ctx"] == {"digest": ["a1", "b2"]}


def test_an_empty_day_is_silent_unless_asked(bot, monkeypatch):
    answer(bot, monkeypatch, [], new_today=12)
    bot.morning(7)
    assert bot.sent == []
    bot.morning(7, asked=True)
    assert bot.sent[0]["text"] == "Нового для дайджеста нет (новых в лентах: 12)."


def test_a_vote_marks_its_button_and_up_sends_the_card(bot, monkeypatch):
    votes, cards = [], []
    monkeypatch.setattr(bot, "apply_vote", lambda it, vote: votes.append((it["id"], vote)) or it)
    monkeypatch.setattr(bot, "send_card", lambda chat, it, reply_to=None, prefix="": cards.append((it["id"], reply_to)))
    rows = [[{"text": f"{n} {bot.VOTE[o]}", "callback_data": f"d:{o}:{bot.key(i)}"} for o in bot.VOTE]
            for n, i in ((1, "a1"), (2, "b2"))]
    cq = {"message": {"chat": {"id": 7}, "message_id": 55, "reply_markup": {"inline_keyboard": rows}}}
    bot.digest_vote(cq, "down", bot.key("b2"))
    bot.digest_vote(cq, "up", bot.key("b2"))  # changed the mind: the mark moves
    assert votes == [("b2", "down"), ("b2", "up")] and cards == [("b2", 55)]
    method, p = bot.calls[-1]
    assert method == "editMessageReplyMarkup" and p["message_id"] == 55
    assert [[x["text"] for x in r] for r in p["reply_markup"]["inline_keyboard"]] == [["1 👍", "1 👎"], ["✅ 2 👍", "2 👎"]]


def test_a_paper_without_signals_has_a_clean_line(bot):
    text = bot.digest_text([item("p1", "A Paper", signals={}, discussion=None)], 300)
    assert '1. <b><a href="https://ex.org/p1">A Paper</a></b>\n' in text
