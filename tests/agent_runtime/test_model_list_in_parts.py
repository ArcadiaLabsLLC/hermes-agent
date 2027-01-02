"""The public list of models is the same list, read and written a part at a time and held once where it is equal."""

from __future__ import annotations

import importlib.util
import json
import types

import pytest

MODEL = {"id": "m", "name": "Ä \u2028 model", "modalities": {"input": ["text", "image"], "output": ["text"]}, "limit": {"context": 1000},
         "cost": {"input": 1.0, "output": 2}, "reasoning": True, "family": None}
LIST = {"one": {"id": "one", "env": ["A_KEY"], "models": {"m": MODEL, "n": {**MODEL, "cost": {"input": 1, "output": 2}}}},
        "two": {"id": "two", "name": "['text']", "models": {"m": {**MODEL, "name": "['text']", "tags": ["text"]}}}, "bare": {"id": "bare"}}


@pytest.fixture
def models_dev(tmp_path, monkeypatch):
    """``agent.models_dev`` of its own, so that nobody else's is changed."""
    import agent.models_dev as upstream
    from agent_runtime.serve.lifecycle.owner_model_list import read_the_model_list_in_parts

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    spec = importlib.util.spec_from_file_location("agent.models_dev_in_parts", upstream.__file__)
    own = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(__import__("sys").modules, spec.name, own)
    spec.loader.exec_module(own)
    for _profile in range(2):
        read_the_model_list_in_parts(own)
    return own


@pytest.mark.parametrize("spaces", [None, 1])
def test_it_reads_as_upstream_does(models_dev, spaces):
    models_dev._get_cache_path().write_text(json.dumps(LIST, indent=spaces), encoding="utf-8-sig")
    read = models_dev.fetch_models_dev(allow_network=False)
    assert json.dumps(read) == json.dumps(LIST)  # the order and 1 against 1.0 too
    one, two = read["one"]["models"]["m"], read["two"]["models"]["m"]
    # MUTATION: leave out what holds equal parts once and each model has lists of its own.
    assert one["modalities"] is two["modalities"] and one["id"] is two["id"] and two["tags"] == ["text"], (
        "agent.models_dev reads its list another way now: owner_model_list does nothing for it, 19 MB and 200 ms standstill are back")
    assert models_dev.get_model_info("one", "m").input_modalities == ("text", "image")
    assert json.dumps(read) == json.dumps(LIST)


@pytest.mark.parametrize("broken", ['{"one": {"id": 1}', '{"one" 1}', '{"a": {}} x', "[]", "", '{"a": 1}'])
def test_what_is_wrong_with_it_is_said_as_before(models_dev, broken):
    """A file that does not read is put aside; an entry that is no provider is upstream's to skip."""
    path = models_dev._get_cache_path()
    path.write_text(broken)
    good = broken == '{"a": 1}'
    assert models_dev.fetch_models_dev(allow_network=False) == ({"a": 1} if good else {})
    assert path.exists() is good and path.with_suffix(".json.corrupt").exists() is not good


def test_a_download_is_kept_and_written_in_parts(models_dev, monkeypatch):
    answer = types.SimpleNamespace(status_code=200, content=json.dumps(LIST).encode(), headers={"ETag": "e"}, raise_for_status=lambda: None)
    monkeypatch.setattr(models_dev.requests, "_requests", types.SimpleNamespace(get=lambda *_args, **_how: answer))
    longest, loads, dumps = [0], json.loads, json.dumps
    monkeypatch.setattr(json, "dumps", lambda value, **how: (longest.append(len(text := dumps(value, **how))), text)[1])
    monkeypatch.setattr(json, "loads", lambda text, **how: (longest.append(len(text)), loads(text, **how))[1])
    assert models_dev.fetch_models_dev() == LIST
    # MUTATION: write it in one piece and the longest is the whole list.
    assert max(longest) < len(dumps(LIST)) * 0.8 and loads(models_dev._get_cache_path().read_text(encoding="utf-8")) == LIST
    models_dev._save_disk_cache({"half": {"a": "\ud800"}})
    assert loads(models_dev._get_cache_path().read_text()) == {"half": {"a": "\ud800"}}


def test_a_serve_reads_it_so_before_its_chats_are_there(monkeypatch):
    """Eternia asks the serve for models while the chats' plugin, which puts the same in place, is still loading."""
    from agent_runtime import serve
    from hermes_cli.harness_parts import serve_commands

    came = []
    monkeypatch.setattr(serve, "hold_the_model_list_once", lambda: came.append(True))
    # MUTATION: leave the call out of `_cmd_serve` and nobody came: 27 MB stay (measured).
    monkeypatch.setattr(serve_commands, "_serve_args_refusal", lambda _args: 2)
    assert serve_commands._cmd_serve(types.SimpleNamespace()) == 2 and came == [True]
