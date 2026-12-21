"""The ``hermes harness serve`` verbs' handlers: start the serve with the whole harness tree, connect to a live
one, recover one.

They sit outside the parser, which only names them (``parser.lazy.lazy_module``) as it names every other verb's
handler, so the serve verb can hand the argv lane the tree the parser builds without the parser importing itself
back (row RT-PKG-THE-HARNESS-COMMAND-TREE-IMPORTS-NO-HANDLER-BACK). Each one imports the serve package lazily:
serve is the process's main loop, owns the ``sys.stdout``/``sys.stderr`` swaps, and every other verb would pay its
import weight.
"""

from __future__ import annotations

__layer__ = "wiring"
__all__ = ["_cmd_serve_connect", "_cmd_serve_recover", "_cmd_serve_trampoline"]


def _serve_early_start(args) -> None:
    """Start the ready frame's build stamp (git work) before the harness entry's start-time setup.

    RT-HARNESS-SERVE-COLD-BOOT moved it off the boot's critical path onto a thread started here in
    the trampoline; RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER starts that thread from the
    harness entry instead (``__harness_early_start__``), ahead of the start-time setup and the serve
    package's imports — ~0.4 s sooner on a cold Windows boot, where the stamp's git was what the
    boot waited on.
    """

    if getattr(args, "ndjson", False):
        from agent_runtime.build_identity import prefetch_build_stamp

        prefetch_build_stamp()


def _cmd_serve_trampoline(args) -> int:
    # Already started by the harness entry; a caller that skipped the entry starts it here.
    _serve_early_start(args)
    from hermes_cli.harness_parts.chat_turn_argv import serve_harness
    from hermes_cli.harness_parts.parser import build_parser
    from hermes_cli.harness_parts.serve_commands import _cmd_serve as _run_serve

    # The argv lane parses with the harness tree, and the serve renders a handler's error and binds the
    # mission-chat door with the CLI's own: the serve part imports none of them.
    return _run_serve(args, harness=serve_harness(build_parser))


_cmd_serve_trampoline.__harness_early_start__ = _serve_early_start


def _cmd_serve_connect(args) -> int:
    from hermes_cli.harness_parts.serve_commands import _cmd_serve_connect as _run_connect

    return _run_connect(args)


def _cmd_serve_recover(args) -> int:
    from hermes_cli.harness_parts.serve_recover_command import run_recovery

    return run_recovery(args)
