"""The serve argv lane is HANDED the harness parser by its entry, never an import or a process binding.

No harness part may import the entry, ``hermes_cli.harness_parts.entry`` (W0-G6), so the lane's parser
builder comes from the harness itself: ``hermes_cli.harness_parts.serve_verbs._cmd_serve_trampoline`` hands
``build_parser`` to ``serve.commands._cmd_serve``, which hands it to its serve. This file pins that
production wiring.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from agent_runtime.serve_process import argv_lane
from hermes_cli.harness_parts import serve_commands as serve_commands


def test_a_lane_handed_no_tree_refuses_by_name():
    with pytest.raises(argv_lane.HarnessParserUnbound):
        argv_lane.ArgvLane(None).dispatch(["harness", "status"])


def test_the_harness_serve_verb_hands_its_own_parser_to_its_serve(monkeypatch):
    """Positive control on the production seam: ``hermes harness serve`` hands its tree in."""

    from hermes_cli.harness_parts import parser as harness_parser
    from hermes_cli.harness_parts import serve_verbs

    seen: dict = {}

    def _fake_serve_loop(reader, writer, **kwargs) -> int:
        seen["builder"] = kwargs["harness"].add_tree
        return 0

    monkeypatch.setattr(
        serve_commands,
        "_claim_protocol_pipes",
        lambda: (os.open(os.devnull, os.O_RDONLY), os.open(os.devnull, os.O_WRONLY)),
    )
    monkeypatch.setattr(serve_commands, "serve_loop", _fake_serve_loop)

    code = serve_verbs._cmd_serve_trampoline(SimpleNamespace(ndjson=True, pool_size=1, no_socket=True))

    assert code == 0
    assert seen["builder"] is harness_parser.build_parser


def test_a_phone_serve_after_a_desktop_serve_parses_with_its_own_two_verbs():
    """Each serve's argv lane parses with the tree ITS entry handed in. The process-wide binding this
    replaced let the first serve's tree win: a phone serve started in a process whose desktop serve
    had bound the whole tree skipped its own (``if not harness_parser_bound()``) and parsed every verb.

    *Killing mutation:* ``ServeSession`` keeps the first lane it ever built (``ArgvLane`` shared across
    sessions) and the phone's ``harness status`` parses.
    """

    import io

    from hermes_cli.harness_parts.parser import build_parser
    from hermes_cli.harness_parts.chat_turn_argv import serve_harness
    from agent_runtime.serve_process import EmbeddedServe
    from agent_runtime.serve_process.session import ServeSession

    desktop = ServeSession(io.StringIO(), io.StringIO(), harness=serve_harness(build_parser))
    phone = ServeSession(io.StringIO(), io.StringIO(), **EmbeddedServe(lambda _line: None, harness=serve_harness())._options)

    assert desktop.argv_lane.parser().parse_args(["harness", "status"]).func
    with pytest.raises(SystemExit):
        phone.argv_lane.parser().parse_args(["harness", "status"])
    assert phone.argv_lane.parser().parse_args(
        ["harness", "mission-chat", "message", "--persona", "p", "--message", "hi"]).func


def test_the_serve_runs_with_the_cli_pieces_its_entry_handed_in(isolate_agent_runtime_root):
    """The entry's harness is the serve's only way to the CLI: it binds the mission-chat door before the
    first request runs, and a handler's error is answered with the harness's own envelope.

    *Killing mutations:* drop ``self.harness.bind_doors()`` from ``ServeSession._boot_and_serve`` and
    ``bound`` stays empty; answer a raising handler with ``1`` instead of ``render_error`` and the exit
    frame reads 1, not 7.
    """

    import io
    import json

    from agent_runtime.serve_process import ServeHarness, serve_loop

    events: list[str] = []

    def _boom(args) -> int:
        events.append("handler")
        raise RuntimeError("boom")

    def _add_tree(subparsers) -> None:
        subparsers.add_parser("harness").add_subparsers().add_parser("boom").set_defaults(func=_boom)

    def _render(exc, *, args) -> int:
        events.append(f"rendered {exc}")
        return 7

    harness = ServeHarness(add_tree=_add_tree, render_error=_render, bind_doors=lambda: events.append("bound"))
    out = io.StringIO()
    request = json.dumps({"id": "b", "argv": ["harness", "boom"]}) + "\n"
    assert serve_loop(iter([request, json.dumps({"op": "shutdown"}) + "\n"]), out, pool_size=1,
                      harness=harness) == 0

    frames = [json.loads(line) for line in out.getvalue().splitlines() if line]
    assert events == ["bound", "handler", "rendered boom"]
    assert [f for f in frames if f.get("event") == "exit" and f.get("id") == "b"] == [
        {"id": "b", "event": "exit", "code": 7}]
