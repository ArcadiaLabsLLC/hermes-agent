"""OpenAI's library, its names handed out when asked, is the library as it was built: every name of every list, and what
a client sends, gets and makes of it."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("openai")

_ROOT = Path(__file__).resolve().parents[2]

_START = """
import json, sys
if sys.argv[1] == "asked":
    from agent_runtime.providers import hand_out_openais_names_when_asked
    hand_out_openais_names_when_asked(); hand_out_openais_names_when_asked()
"""

# One program for each way: what is loaded, and when, is the whole point.
_TALK = _START + '''
import asyncio, pickle, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import openai

asked = []
TOOL = {"index": 0, "id": "c1", "type": "function", "function": {"name": "look", "arguments": "{\\"at\\": 1}"}}
def chunk(delta, end=None): return {"id": "x", "created": 1, "model": "m", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": delta, "finish_reason": end}]}
CHAT = {"id": "x", "created": 1, "model": "m", "object": "chat.completion", "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": "hi", "tool_calls": [{k: v for k, v in TOOL.items() if k != "index"}]}}]}
REPLY = {"id": "r", "created_at": 1, "model": "m", "object": "response", "output": [{"id": "o", "type": "message", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": "hi", "annotations": []}]}], "parallel_tool_calls": False, "tool_choice": "auto", "tools": []}
class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); asked.append([self.path, body])
        new = self.path.split("?")[0].endswith("/responses")
        if body.get("stream"):
            events = [{"type": "response.output_text.delta", "item_id": "o", "output_index": 0, "content_index": 0, "delta": "hi", "sequence_number": 1, "logprobs": []}, {"type": "response.completed", "response": REPLY, "sequence_number": 2}] if new else [chunk({"role": "assistant", "content": "hi"}), chunk({"tool_calls": [TOOL]}), chunk({}, "tool_calls")]
            out = "".join(f"data: {json.dumps(each)}\\n\\n" for each in events).encode() + b"data: [DONE]\\n\\n"; kind = "text/event-stream"
        else: out, kind = json.dumps(REPLY if new else CHAT).encode(), "application/json"
        self.send_response(200); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    def log_message(self, *_): pass
server = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_address[1]}/v1"
def shown(x): return [type(x).__module__, type(x).__qualname__, x.model_dump(mode="json")]
TALK = {"model": "m", "messages": [{"role": "user", "content": "hello"}], "tools": [{"type": "function", "function": {"name": "look", "parameters": {"type": "object", "properties": {"at": {"type": "integer"}}}}}]}
told = {}
def talk(name, client):
    told[name] = [shown(client.chat.completions.create(**TALK)), [shown(each) for each in client.chat.completions.create(**TALK, stream=True)],
                  shown(client.responses.create(model="m", input="hello")), [shown(each) for each in client.responses.create(model="m", input="hello", stream=True)]]
loaded = []
plain = openai.OpenAI(base_url=url, api_key="k"); first = plain.chat.completions.create(**TALK); loaded.append(len([m for m in sys.modules if m.startswith("openai")]))
talk("plain", plain)
talk("azure", openai.AzureOpenAI(azure_endpoint=url, api_version="v", api_key="k"))
talk("bedrock", openai.BedrockOpenAI(base_url=url, api_key="k", aws_region="us-east-1"))
with plain.chat.completions.stream(**TALK) as stream: told["helper"] = [[type(each).__qualname__ for each in stream], shown(stream.get_final_completion())]
async def beside():
    async with openai.AsyncOpenAI(base_url=url, api_key="k") as client:
        whole = await client.chat.completions.create(**TALK)
        return [shown(whole), [shown(each) async for each in await client.chat.completions.create(**TALK, stream=True)], shown(await client.responses.create(model="m", input="hello"))]
told["async"] = asyncio.run(beside())
from openai.types.chat import ChatCompletion, ChatCompletionMessageFunctionToolCall
from openai.types.chat.chat_completion import ChatCompletion as by_its_module
from openai.types.responses import Response, ResponseStreamEvent
import pydantic
kept = pickle.loads(pickle.dumps(first))
told["types"] = [ChatCompletion is by_its_module, type(first) is ChatCompletion, isinstance(first.choices[0].message.tool_calls[0], ChatCompletionMessageFunctionToolCall),
                 kept == first and type(kept) is ChatCompletion, ChatCompletion.model_rebuild(force=True), Response.model_rebuild(force=True),
                 ChatCompletion.model_json_schema(), str(pydantic.TypeAdapter(ResponseStreamEvent).json_schema())]
told["asked"] = asked
print(json.dumps({"loaded": loaded, "told": told}, sort_keys=True, default=str))
'''

_EVERY_NAME = _START + '''
import importlib, pkgutil, types
import openai
told = {}
for root in ("openai.types", "openai.resources", "openai.lib.streaming"):
    for each in [root, *(m.name for m in pkgutil.walk_packages(importlib.import_module(root).__path__, root + ".") if m.ispkg)]:
        door = importlib.import_module(each); star = {}
        exec(f"from {each} import *", star); star.pop("__builtins__")
        told[each] = {name: [getattr(getattr(door, name), "__module__", ""), getattr(getattr(door, name), "__qualname__", repr(getattr(door, name)))]
                      for name in sorted({*dir(door), *star}) if not name.startswith("_") and name != "annotations" and not isinstance(getattr(door, name), types.ModuleType)}
print(json.dumps(told, sort_keys=True))
'''


def _told(program: str, way: str, tmp_path: Path) -> dict:
    env = {name: value for name, value in os.environ.items() if not name.startswith(("OPENAI_", "AWS_", "AZURE_"))}
    done = subprocess.run([sys.executable, "-c", program, way], capture_output=True, text=True, timeout=60, cwd=_ROOT,
                          env={**env, "HERMES_HOME": str(tmp_path), "PYTHONPATH": str(_ROOT), "AWS_EC2_METADATA_DISABLED": "true"})
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.splitlines()[-1])


@pytest.mark.timeout(60)
def test_every_name_of_every_list_is_the_one_it_was(tmp_path):
    asked, built = _told(_EVERY_NAME, "asked", tmp_path), _told(_EVERY_NAME, "built", tmp_path)
    assert len(built) > 60 and {each: names for each, names in asked.items() if names != built[each]} == {}
    assert asked.keys() == built.keys()


@pytest.mark.timeout(60)
def test_a_client_sends_and_gets_what_it_did_and_loads_a_part(tmp_path):
    asked, built = _told(_TALK, "asked", tmp_path), _told(_TALK, "built", tmp_path)
    for what in built["told"]:
        # Each run has its server's own port.
        assert re.sub(r"127\.0\.0\.1:\d+", "", json.dumps(asked["told"][what])) == re.sub(
            r"127\.0\.0\.1:\d+", "", json.dumps(built["told"][what])), what
    # MUTATION: run each list as it was written and both load the same.
    assert asked["loaded"][0] < 300 < 1000 < built["loaded"][0], (asked["loaded"], built["loaded"])


def _a_library(tmp_path, monkeypatch, version):
    from agent_runtime.providers import library_doors

    package = tmp_path / "a_speaking_library"
    (package / "types").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "_version.py").write_text(f'__version__ = "{version}"\n')
    (package / "types" / "__init__.py").write_text("from .one import One as One\nfrom .two import Two, Gone\n")
    (package / "types" / "one.py").write_text("class One: pass\n")
    (package / "types" / "two.py").write_text("class Two: pass\nGone = 1\n")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(library_doors, "_LIBRARY", package.name)
    monkeypatch.setattr(library_doors, "_LISTS", (f"{package.name}.types",))
    monkeypatch.setattr(sys, "meta_path", [each for each in sys.meta_path if not isinstance(each, library_doors._Lists)])
    monkeypatch.setattr(sys, "modules", {**sys.modules})
    library_doors.hand_out_openais_names_when_asked()
    return package


def test_a_name_that_is_missing_is_said(tmp_path, monkeypatch):
    import importlib

    from agent_runtime.providers.library_doors import _TRIED_WITH

    package = _a_library(tmp_path, monkeypatch, _TRIED_WITH)
    (package / "types" / "two.py").write_text("class Two: pass\n")
    types = importlib.import_module("a_speaking_library.types")
    assert "a_speaking_library.types.one" not in sys.modules
    assert types.One.__name__ == "One" and types.two.Two is types.Two
    with pytest.raises(ImportError, match="a_speaking_library.types lists 'Gone' from .two"):
        types.Gone
    with pytest.raises(AttributeError, match="has no attribute 'Three'"):
        types.Three


def test_another_version_loads_as_it_was_built(tmp_path, monkeypatch):
    import importlib

    _a_library(tmp_path, monkeypatch, "99.0.0")
    importlib.import_module("a_speaking_library.types")
    assert "a_speaking_library.types.one" in sys.modules


def test_it_is_tried_with_the_version_we_ship():
    from agent_runtime.providers.library_doors import _TRIED_WITH

    assert f'"openai=={_TRIED_WITH};' in (_ROOT / "pyproject.toml").read_text()
