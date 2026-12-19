"""The local command's argument and result boundary."""

import json
import math
import sys
from pathlib import Path

from agent_runtime.install_roots import paths
from agent_runtime.serve import recover_serve

__layer__ = "wiring"
__all__ = ["run_recovery"]


def _replacement_prefix() -> list[str]:
    checkout = Path(__file__).resolve().parents[3]
    if (checkout / "hermes_bootstrap.py").is_file():
        # Source launchers run against a checkout and dependency generation
        # the interpreter cannot import on its own.
        from hermes_cli._launchers import runtime_command
        return runtime_command(checkout, python=sys.executable)
    # A compiled desktop bundle supplies its modules through the interpreter.
    options = (["-I"] if sys.flags.isolated else []) + (["-B"] if sys.flags.dont_write_bytecode else [])
    return [sys.executable, *options, "-m", "hermes_cli.main"]


def run_recovery(args) -> int:
    stop = getattr(args, "stop", False)
    if_idle = getattr(args, "if_idle", False)
    mode = "stop" if stop else "restart" if args.restart else "status"
    ending = mode != "status"
    if (not math.isfinite(args.timeout) or not 0 < args.timeout <= 3600 or (stop and args.restart)
            or (if_idle and not ending)
            or (args.parent_pid is not None and (mode != "restart" or args.parent_pid <= 1))
            or (args.expected_boot_id is not None and (not ending or not args.expected_boot_id.strip()))):
        result = {"schema_version": 1, "ok": False, "status": "refused", "reason": "invalid_arguments"}
    else:
        result = recover_serve(
            paths.store_root(), mode=mode, if_idle=if_idle, expected_boot_id=args.expected_boot_id,
            parent_pid=args.parent_pid, timeout=args.timeout,
            replacement_prefix=_replacement_prefix() if mode == "restart" else (),
        )
    if args.json:
        print(json.dumps(result))
    else:
        print(result["status"] if result["reason"] is None else f'{result["status"]}: {result["reason"]}')
    return 0 if result["ok"] else 2
