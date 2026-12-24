"""Google Gemini with an API key, as a person uses it: the key saved, the models listed, an agent answering with it.

The other side is a stand-in on this computer, written from Google's documented frames and public reports of
them; the real service was never asked. Every case runs on both clients: the SDK's (computer) and raw HTTP (phone).
"""

from __future__ import annotations

import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agent_runtime.rpc_methods import provider as family

KEY = "AIza-fake-key-for-the-stand-in-0001"
MODEL = "gemini-3.8-flash"
THOUGHT = "**Weighing it up** the person must never read this"
PICTURE = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP4z8CAFWEXHbQSACj/P8Fu7N9hAAAAAElFTkSuQmCC"


def _refusal(code: int, status: str, message: str, *details: dict) -> tuple[int, list]:
    return code, [{"error": {"code": code, "message": message, "status": status, "details": list(details)}}]


def _quota(quota_id: str) -> tuple[int, list]:
    return _refusal(
        429, "RESOURCE_EXHAUSTED",
        "You exceeded your current quota, please check your plan and billing details. * Quota exceeded for metric: "
        "generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 50\nPlease retry in 34.07s.",
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
            "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
            "quotaId": quota_id, "quotaValue": "50"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "34s"})


class _Google(BaseHTTPRequestHandler):
    """``/v1beta/openai``: refuses what Google refuses, then answers two tool rounds and a text."""

    def log_message(self, *_args):
        pass

    def _send(self, status: int, body: str, kind: str = "application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _key_refused(self) -> bool:
        if self.headers.get("Authorization") == f"Bearer {KEY}":
            return False
        status, body = _refusal(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.", {
            "@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID",
            "domain": "googleapis.com"})
        self._send(status, json.dumps(body))
        return True

    def do_GET(self):
        if self._key_refused():
            return
        names = [MODEL, "gemini-4-neon", "gemini-embedding-2", "gemini-2.5-flash-image", "veo-3.1"]
        self._send(200, json.dumps({"object": "list", "data": [
            {"id": f"models/{name}", "object": "model", "owned_by": "google"} for name in names]}))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.path.endswith("/v1beta/openai/chat/completions"):
            return self._send(404, "{}")
        if self._key_refused():
            return
        self.server.asked.append(body)
        if self.server.refuse:
            status, refusal = self.server.refuse
            return self._send(status, json.dumps(refusal))
        for message in body["messages"]:
            calls = message.get("tool_calls") or []
            if calls and not calls[0].get("extra_content", {}).get("google", {}).get("thought_signature"):
                status, refusal = _refusal(400, "INVALID_ARGUMENT", "Function call is missing a thought_signature")
                return self._send(status, json.dumps(refusal))
        rounds = sum(1 for m in body["messages"] if m["role"] == "tool")
        google = {"thought": True}
        deltas = [
            {"role": "assistant", "content": THOUGHT, "extra_content": {"google": google}},
            {"role": "assistant", "content": f"<thought>{THOUGHT}", "extra_content": {"google": google}},
            {"role": "assistant", "content": [{"type": "thought", "text": THOUGHT}, {"kind": "new", "text": THOUGHT}]},
        ][: 1 if rounds < 2 else 3]
        if rounds < 2:
            deltas.append({"role": "assistant", "tool_calls": [{
                "index": 0, "id": f"call-{rounds}", "type": "function",
                "extra_content": {"google": {"thought_signature": f"signature-{rounds}"}},
                "function": {"name": "todo_list", "arguments": "{}"}}]})
        else:
            deltas += [{"content": "</thought>It is "}, {"content": "done."},
                       {"content": "", "extra_content": {"google": {"thought_signature": "signature-text"}}}]
        chunks = [{"id": "g", "object": "chat.completion.chunk", "created": 1, "model": MODEL,
                   "choices": [{"index": 0, "delta": delta}]} for delta in deltas]
        chunks[-1]["choices"][0]["finish_reason"] = "tool_calls" if rounds < 2 else "stop"
        chunks[-1]["usage"] = {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}
        self._send(200, "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n", "text/event-stream")


@pytest.fixture(scope="module")
def google():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Google)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(params=[True, False], ids=["computer", "phone"])
def person(request, google, monkeypatch):
    """A home of the build's kind, its Gemini key saved through Eternia's own door."""
    from hermes_constants import get_hermes_home

    google.asked, google.refuse, google.sdk = [], None, request.param
    monkeypatch.setattr("agent_runtime.rpc_methods.provider._on_phone", lambda: False)
    home = get_hermes_home()
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text(json.dumps({
        "agent": {"provider_sdks": request.param, "api_max_retries": 1},
        "model": {"provider": "gemini-api", "default": MODEL,
                  "base_url": f"http://127.0.0.1:{google.server_port}/v1beta/openai"},
        "tools": {"tool_search": {"enabled": "off"}}}), encoding="utf-8")
    _save(KEY)
    return google


def _save(key: str) -> None:
    frame = family._runtime_provider_key_set(1, {"provider": "gemini-api", "key": key})
    assert "error" not in frame and key not in json.dumps(frame), frame


def _ask(message, history=None):
    from hermes_cli.runtime_provider import resolve_runtime_provider
    from run_agent import AIAgent

    route = resolve_runtime_provider(requested="gemini-api")
    agent = AIAgent(base_url=route["base_url"], api_key=route["api_key"], provider=route["provider"], model=MODEL,
                    reasoning_config={"enabled": True, "effort": "high"}, enabled_toolsets=["todo"], quiet_mode=True,
                    skip_memory=True, skip_context_files=True, credential_pool=route["credential_pool"])
    shown: list[str] = []
    result = agent.run_conversation(
        message, conversation_history=history, stream_callback=lambda text: shown.append(text or ""))
    return result, "".join(shown), type(agent.client).__name__


def test_an_agent_answers_after_two_tool_rounds_and_no_thought_reaches_the_answer(person):
    other_model = [{"role": "user", "content": "before"},
                   {"role": "assistant", "content": "", "tool_calls": [{
                       "id": "old", "type": "function", "function": {"name": "todo_list", "arguments": "{}"}}]},
                   {"role": "tool", "tool_call_id": "old", "content": "{}"},
                   {"role": "assistant", "content": "ok"}]
    # the earlier tool row counts as a round, so one more follows here
    picture = [{"type": "text", "text": "what now?"}, {"type": "image_url", "image_url": {"url": PICTURE}}]
    result, shown, client = _ask(picture, other_model)

    assert result["final_response"] == "It is done.", result
    assert client == ("OpenAI" if person.sdk else "SdkFreeClient")
    assert shown.strip() == "It is done."
    assert THOUGHT not in json.dumps([m.get("content") for m in result["messages"]])
    last = person.asked[-1]
    assert last["model"] == MODEL and PICTURE in json.dumps(last["messages"])
    assert last["extra_body"]["google"]["thinking_config"] == {"include_thoughts": False, "thinking_level": "high"}
    assert "reasoning_effort" not in last
    signatures = [m["tool_calls"][0]["extra_content"]["google"]["thought_signature"]
                  for m in last["messages"] if m.get("tool_calls")]
    assert signatures == ["skip_thought_signature_validator", "signature-1"]


def test_the_list_holds_only_the_keys_chat_models(person):
    from providers import get_provider_profile

    models = get_provider_profile("gemini-api").fetch_models(
        api_key=KEY, base_url=f"http://127.0.0.1:{person.server_port}/v1beta/openai")
    assert models == [MODEL, "gemini-4-neon"]
    asks = get_provider_profile("gemini-api").get_max_tokens
    assert (asks(MODEL), asks("gemini-4-carbon"), asks("gemini-5-new")) == (65535, None, None)  # carbon ends at 32768


@pytest.mark.parametrize("quota_id, code, said", [
    ("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "google_free_limit_used", "free daily limit"),
    ("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", None, "rate"),
])
def test_a_used_up_limit_says_what_it_is(person, quota_id, code, said):
    person.refuse = _quota(quota_id)
    result, _shown, _client = _ask("hello")
    assert result["failed"] and said in result["final_response"].lower(), result
    assert ("aistudio.google.com/rate-limit" in result["final_response"]) is (code is not None)
    assert result["provider_error"].get("reason") == code, result["provider_error"]


def test_a_wrong_key_says_so_and_is_not_repeated(person):
    wrong = "AIza-another-fake-key-0002"
    _save(wrong)
    result, _shown, _client = _ask("hello")
    assert "Google does not accept this API key" in result["final_response"], result
    assert wrong not in json.dumps(result, default=str)
    assert result["failure_reason"] == "auth"
    # MUTATION: leave ``failure_reason`` out of ``_credential_health`` and the refused key reads as a used-up limit, red.
    lanes = family._runtime_provider_list(1, {})["result"]["lanes"]
    assert [lane["status"] for lane in lanes if lane["id"] == "gemini-api"] == ["sign_in_again"]


def test_beside_upstreams_plugin_the_two_geminis_have_two_names(monkeypatch):
    from agent_runtime.providers import login_catalog
    from hermes_cli import provider_catalog

    def names():
        return {row["id"]: row["name"] for row in login_catalog.provider_login_catalog() if "gemini" in row["id"]}

    assert names() == {"gemini-api": "Google Gemini"}
    ours = next(row for row in provider_catalog.provider_catalog() if row.slug == "gemini-api")
    theirs = dataclasses.replace(ours, slug="gemini", label="Google AI Studio")
    monkeypatch.setattr(provider_catalog, "provider_catalog", lambda: [ours, theirs])
    assert names() == {"gemini-api": "Google Gemini (built in)", "gemini": "Google Gemini (plugin)"}
