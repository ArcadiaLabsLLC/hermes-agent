"""The phone runs upstream's session authority with parts of it replaced by name
(``agent_runtime.phone.authority_stand_ins`` and the generated contract catalog). Each case imports the REAL upstream
module and goes red when upstream renames or reshapes what a stand-in answers for, which on a phone would only show as
a chat that never opens.
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[3]


def _names_read_from(module: str) -> set[str]:
    """Every name the gateway and its socket handler read off ``module``: imported from it, or taken from its
    ``sys.modules.get`` entry."""
    names: set[str] = set()
    for path in (p for folder in ("gateway", "tui_gateway") for p in (REPO / folder).rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if module not in source or "contracts" in path.relative_to(REPO).parts:
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom) and node.module == module:
                names |= {alias.name for alias in node.names}
            elif isinstance(node, ast.FunctionDef):
                held = {target.id for step in ast.walk(node) if isinstance(step, ast.Assign)
                        and ast.unparse(step.value) == f"sys.modules.get({module!r})" for target in step.targets}
                names |= {read.attr for read in ast.walk(node) if isinstance(read, ast.Attribute)
                          and isinstance(read.value, ast.Name) and read.value.id in held}
    return names


def _called_alike(real, stand_in) -> None:
    """``stand_in`` takes every call ``real`` takes, and is awaited when it is."""
    assert inspect.iscoroutinefunction(real) == inspect.iscoroutinefunction(stand_in)
    params = list(inspect.signature(real).parameters.values())
    inspect.signature(stand_in).bind(*[None for p in params if p.kind is p.POSITIONAL_OR_KEYWORD],
                                     **{p.name: None for p in params if p.kind is p.KEYWORD_ONLY})


@pytest.mark.parametrize("module, table", [("gateway.session_setup", "SESSION_SETUP"), ("gateway.cron_fire", "CRON_FIRE")])
def test_a_replaced_module_has_exactly_the_names_its_importers_read(module, table):
    import importlib

    from agent_runtime.phone import authority_stand_ins

    stand_in, real = getattr(authority_stand_ins, table), importlib.import_module(module)
    assert _names_read_from(module) == set(stand_in)
    for name, answer in stand_in.items():
        upstream = getattr(real, name)
        if callable(answer):
            _called_alike(upstream, answer)
        else:
            assert upstream == answer


@pytest.fixture
def replaced(monkeypatch):
    """What the phone's listener replaces, by name; put back after the case."""
    from agent_runtime.phone import listen_in_memory
    from gateway import run_api
    from gateway.control_socket import GatewayControlServer

    real = {name: getattr(run_api, name)
            for name in ("start_gateway_api", "stop_gateway_api", "warm_gateway_dashboard", "_ACTIVE_RUNNER")}
    for name, value in real.items():
        monkeypatch.setattr(run_api, name, value)
    monkeypatch.setattr(GatewayControlServer, "start", start := GatewayControlServer.start)
    listen_in_memory(lambda runner: None)
    return {**real, "start": start}


def test_the_listener_that_binds_no_port_is_called_as_the_real_one(replaced):
    from gateway import run_api
    from gateway.control_socket import GatewayControlServer

    real, start = replaced, replaced["start"]
    _called_alike(start, GatewayControlServer.start)
    for name in ("start_gateway_api", "stop_gateway_api", "warm_gateway_dashboard"):
        _called_alike(real[name], getattr(run_api, name))
    required = {f.name for f in dataclasses.fields(run_api.GatewayAPIHandle) if f.default is dataclasses.MISSING}
    assert required == {"api_origin", "server", "task", "app", "socket"}


def test_upstream_finds_a_chat_through_the_phones_listener_until_it_stops(replaced):
    from gateway import run_api
    from gateway.session_config import local_voice_enabled

    runner = SimpleNamespace(session_authority=SimpleNamespace(sessions={"chat": SimpleNamespace(source=None)}))

    async def life():
        handle = await run_api.start_gateway_api(runner)
        while_it_runs = local_voice_enabled("chat")
        await run_api.stop_gateway_api(handle)
        return while_it_runs, local_voice_enabled("chat")

    # MUTATION: name no runner in name_running_gateway and upstream answers None, "no owner in this process".
    assert asyncio.run(life()) == (False, None)


def test_the_catalog_answers_every_contract_name_the_authority_reads():
    from agent_runtime.serve_methods import contract_catalog

    assert _names_read_from("tui_gateway.contracts.registry") <= set(dir(contract_catalog))
    assert _names_read_from("tui_gateway.contracts.canonical_hello") == {"MAX_HELLO_SESSIONS"}


def test_the_phones_switch_keeps_the_kanban_dispatcher_out_of_its_gateway(monkeypatch, caplog):
    from hermes_constants import get_hermes_home
    from hermes_yaml import safe_dump

    from agent_runtime.install_roots import apply_to_config, load_profile
    from gateway.kanban_watchers import GatewayKanbanWatchersMixin

    monkeypatch.delenv("HERMES_KANBAN_DISPATCH_IN_GATEWAY", raising=False)
    config = apply_to_config(load_profile("bundled-phone"), {})
    (Path(get_hermes_home()) / "config.yaml").write_text(safe_dump(config), encoding="utf-8")
    with caplog.at_level("INFO"):
        assert GatewayKanbanWatchersMixin._kanban_dispatcher_boot(object()) is None
    assert "disabled via config kanban.dispatch_in_gateway=false" in caplog.text
