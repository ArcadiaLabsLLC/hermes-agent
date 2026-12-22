"""What a serve's entry lends it from the command line (:func:`serve_harness`).

The argv lane (``serve_process.argv_lane.ArgvLane``) parses with the tree its serve's entry handed in: a desktop serve
gets the whole ``hermes harness`` tree from its ``serve`` trampoline. The embedded serve (the phone entry,
``serve_process.in_memory.EmbeddedServe``) gets one with no verb in it: a phone calls methods, and the whole tree would
make its bundle ship every verb family (RT-PHONE-TURN-NEEDS-THE-HARNESS-PARSER).

The file keeps its name because Eternia's phone entry imports :func:`serve_harness` from it.
"""

from __future__ import annotations

from typing import Any

__layer__ = "wiring"

__all__ = ["serve_harness"]


def _no_verbs(parent_subparsers: Any) -> None:
    parent_subparsers.add_parser("harness", help="Experimental Agent Runtime Harness")


def serve_harness(add_tree: Any = _no_verbs) -> Any:
    """``serve_process.argv_lane.ServeHarness``: *add_tree* (no verb by default; the desktop ``serve`` trampoline
    passes the whole tree), the harness error envelope (``errors.emit_harness_error``) and what the serve binds at boot
    inside its scope: the same start setup as any harness entry (``start_time_setup.run_start_time_setup``). The serve
    imports none of these itself."""

    from hermes_cli.harness_parts.errors import emit_harness_error
    from hermes_cli.harness_parts.start_time_setup import run_start_time_setup
    from agent_runtime.serve_process import ServeHarness

    return ServeHarness(add_tree=add_tree, render_error=emit_harness_error, bind_doors=run_start_time_setup)
