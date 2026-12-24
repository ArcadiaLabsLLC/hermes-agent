"""``hermes harness``: the command's entry, and nothing else.

``plugins/eternia-harness/plugin.yaml`` names :func:`setup_harness_parser` on its ``harness`` row (``setup:``),
so ``hermes harness …`` builds its command line by importing this one function instead of running the plugin's
whole ``register(ctx)`` (``RT-HARNESS-PARSER-PLUGIN-LOAD-TWICE``); the plugin registers the same function
through ``agent_runtime.plugin_doors.harness``. It builds the whole tree (``hermes_cli.harness_parts.parser``)
and wraps every handler with :func:`_harness_entry` (the start-time setup and the harness error envelope for an
exception escaping a handler). The unwrapped tree, for the contract dump and tests, is
``hermes_cli.harness_parts.parser.build_parser``.

The tree is imported inside :func:`setup_harness_parser`, so the boot clock's ``harness_parser_ms`` counts its
import and its build, and nothing here binds another module's callable (W0-G4). No other part imports this module (W0-G6).
"""

from __future__ import annotations

import argparse
import sys
import time

__layer__ = "wiring"
__all__ = ["setup_harness_parser"]


def _harness_entry(fn):
    """Wrap one harness handler: run the start-time setup, hold an agent's terminal to what it may do
    (``agent_terminal``) and render an exception escaping the handler as the harness error envelope (exit code from
    ``emit_harness_error``). Idempotent."""

    import functools

    from hermes_cli.harness_parts.parser import lazy as harness_lazy

    if isinstance(fn, harness_lazy.LazyHandler):
        return fn.wrapped(_harness_entry)  # wrapped when its verb resolves it, imported then
    if getattr(fn, "__harness_entry__", False):
        return fn

    @functools.wraps(fn)
    def entry(args, *rest, **kwargs):
        # A verb's work that must not wait behind the start-time setup below starts first
        # (``serve``'s build-stamp git probes, RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER).
        early_start = getattr(fn, "__harness_early_start__", None)
        if early_start is not None:
            early_start(args)
        # The start-time profile seed and process globals the plugin's ``register(ctx)`` also runs: the
        # command line is built with no plugin load (``plugin.yaml`` ``setup:``), so the verb asks here.
        from hermes_cli.harness_parts.start_time_setup import run_start_time_setup
        from agent_runtime.vocabulary import ServeScope, current_serve_scope, serve_scope_bound

        # A verb run from the command line gets a one-call serve scope (its listeners hear its own writes and go
        # with it); a verb a serve's argv lane runs keeps that serve's scope.
        one_call = ServeScope("cli") if current_serve_scope() is None else None
        with serve_scope_bound(one_call or current_serve_scope()):
            try:
                run_start_time_setup()
                try:
                    from hermes_cli.harness_parts.agent_terminal import agent_at_the_terminal, record_agent_change

                    agent = agent_at_the_terminal(fn.__name__)
                    code = fn(args, *rest, **kwargs)
                    if agent is not None and not code:
                        record_agent_change(agent, fn.__name__, args)
                    return code
                except Exception as exc:
                    from hermes_cli.harness_parts.errors import emit_harness_error

                    sys.exit(emit_harness_error(exc, args=args))
            finally:
                if one_call is not None:
                    one_call.close()

    entry.__harness_entry__ = True
    return entry


def _install_harness_entries(parser) -> None:
    """Wrap every ``func=`` default in ``parser``'s tree with :func:`_harness_entry`."""

    stack, seen = [parser], set()
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue  # aliases share one parser
        seen.add(id(node))
        func = node._defaults.get("func")
        if func is not None:
            node._defaults["func"] = _harness_entry(func)
        for action in node._actions:
            if isinstance(action, argparse._SubParsersAction):
                stack.extend(action.choices.values())


def _record_harness_parser_ms(started: float) -> None:
    """The fork's boot-clock field (``harness_parser_ms``: the tree's import + build)."""
    try:
        from hermes_cli import fork_install as _boot_clock
    except ImportError:  # stock upstream has no boot clock
        return
    _boot_clock.record_harness_parser_ms(int(max(0.0, time.monotonic() - started) * 1000))


def setup_harness_parser(parser) -> None:
    """The ``harness`` command's parser setup: the tree, every handler behind :func:`_harness_entry`."""
    started = time.monotonic()
    try:
        from hermes_cli.harness_parts import parser as harness_tree

        harness_tree.populate_parser(parser)
        _install_harness_entries(parser)
    finally:
        _record_harness_parser_ms(started)
