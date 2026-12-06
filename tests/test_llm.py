"""Model routing (compost.toml) and the OpenAI-compatible provider, against a stub HTTP server.

Run: uvx pytest tests
"""

import importlib.machinery
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "string"}, "verdict": {"type": "string", "enum": ["read", "drop"]},
                                     "score": {"type": "integer"}},
    "required": ["id", "verdict", "score"]}}}, "required": ["items"]}
GOOD = {"items": [{"id": "a", "verdict": "read", "score": 8}]}


@pytest.fixture()
def c(tmp_path, monkeypatch):
    (tmp_path / "profile.md").write_text("# Профиль\n")
    monkeypatch.setenv("COMPOST_HOME", str(tmp_path))
    loader = importlib.machinery.SourceFileLoader("compost_llm_under_test", str(TOOL / "bin" / "compost"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


@pytest.fixture()
def server():
    """A /v1/chat/completions stub: answers from `replies` in turn, keeps each request body and header."""
    state = {"replies": [], "requests": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["requests"].append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
            content, cost = state["replies"].pop(0)
            out = json.dumps({"choices": [{"message": {"content": content}}], "usage": {"cost": cost}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{httpd.server_port}/v1"
    yield state
    httpd.shutdown()


def config(c, text):
    (c.ROOT / "compost.toml").write_text(text)


def test_without_config_every_task_runs_on_claude(c):
    assert c.model_label("triage") == "claude:haiku"
    assert c.model_label("summarize") == "claude:sonnet"
    assert c.model_label("triage", "opus") == "claude:opus"  # a bare --model is a Claude model, as before


def test_config_routes_tasks_and_the_flag_overrides_it(c):
    config(c, '[llm]\ntriage = "local:qwen3:8b"\n\n[providers.local]\nbase_url = "http://localhost:11434/v1"\n')
    assert c.model_label("triage") == "local:qwen3:8b"  # only the first ":" splits
    assert c.model_label("summarize") == "claude:sonnet"  # tasks not in [llm] keep the default
    assert c.model_label("triage", "claude:haiku") == "claude:haiku"


def test_unknown_provider_and_missing_base_url_stop_with_a_message(c):
    config(c, '[llm]\ntriage = "nowhere:x"\n')
    with pytest.raises(SystemExit, match="nowhere"):
        c.route("triage")
    config(c, '[llm]\ntriage = "or:x"\n\n[providers.or]\napi_key_env = "K"\n')
    with pytest.raises(SystemExit, match="base_url"):
        c.route("triage")


def test_claude_provider_calls_the_cli(c, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "claude_p", lambda prompt, model, system, **kw: calls.append((model, kw)) or
                        {"structured_output": GOOD, "total_cost_usd": 0.02})
    assert c.llm("triage", "p", "s", SCHEMA) == (GOOD, 0.02)
    assert calls == [("haiku", {"schema": SCHEMA})]


def test_openai_provider_sends_the_schema_and_reads_cost(c, server, monkeypatch):
    monkeypatch.setenv("COMPOST_TEST_KEY", "sk-test")
    config(c, f'[llm]\ntriage = "or:vendor/model:free"\n\n[providers.or]\nbase_url = "{server["url"]}"\n'
              'api_key_env = "COMPOST_TEST_KEY"\nextra = { usage = { include = true } }\n')
    server["replies"] = [("```json\n" + json.dumps(GOOD) + "\n```", 0.004)]
    assert c.llm("triage", "prompt", "system", SCHEMA) == (GOOD, 0.004)
    req = server["requests"][0]
    assert req["path"] == "/v1/chat/completions" and req["auth"] == "Bearer sk-test"
    assert req["body"]["model"] == "vendor/model:free"
    assert req["body"]["response_format"]["json_schema"]["schema"] == SCHEMA
    assert req["body"]["usage"] == {"include": True}  # extra goes into the body as is
    assert [m["role"] for m in req["body"]["messages"]] == ["system", "user"]


def test_an_answer_off_the_schema_is_sent_back_once(c, server):
    config(c, f'[llm]\ntriage = "local:m"\n\n[providers.local]\nbase_url = "{server["url"]}"\njson = "prompt"\n')
    bad = {"items": [{"id": "a", "verdict": "maybe"}]}
    server["replies"] = [("<think>hmm</think>" + json.dumps(bad), 0), (json.dumps(GOOD), 0)]
    assert c.llm("triage", "prompt", "system", SCHEMA) == (GOOD, 0)
    first, second = (r["body"] for r in server["requests"])
    assert "response_format" not in first and "JSON Schema" in first["messages"][0]["content"]
    assert server["requests"][0]["auth"] is None  # a local server needs no key
    complaint = second["messages"][-1]["content"]
    assert "$.items[0].verdict" in complaint and "$.items[0].score: нет поля" in complaint


def test_two_wrong_answers_fail_and_a_missing_key_fails_before_the_call(c, server):
    config(c, f'[llm]\ntriage = "local:m"\n\n[providers.local]\nbase_url = "{server["url"]}"\n')
    server["replies"] = [("not json", 0), ('{"items": "x"}', 0)]
    with pytest.raises(RuntimeError, match="не по схеме"):
        c.llm("triage", "p", "s", SCHEMA)
    config(c, f'[llm]\ntriage = "or:m"\n\n[providers.or]\nbase_url = "{server["url"]}"\napi_key_env = "COMPOST_NO_SUCH_KEY"\n')
    with pytest.raises(RuntimeError, match="COMPOST_NO_SUCH_KEY"):
        c.llm("triage", "p", "s", SCHEMA)
    assert len(server["requests"]) == 2


def test_schema_errors(c):
    assert c.schema_errors(GOOD, SCHEMA) == []
    assert c.schema_errors({"items": [{"id": "a", "verdict": "read", "score": True}]}, SCHEMA) == ["$.items[0].score: нужен integer"]
    assert c.schema_errors([], SCHEMA) == ["$: нужен object"]
