"""The local command's argument and result boundary."""

import json
import math

from agent_runtime.install_roots import paths
from agent_runtime.serve_lifecycle import recover_serve

__layer__ = "wiring"
__all__ = ["run_recovery"]


def run_recovery(args) -> int:
    if (not math.isfinite(args.timeout) or not 0 < args.timeout <= 3600
            or (args.parent_pid is not None and (not args.restart or args.parent_pid <= 1))
            or (args.expected_boot_id is not None and (not args.restart or not args.expected_boot_id.strip()))):
        result = {"schema_version": 1, "ok": False, "status": "refused", "reason": "invalid_arguments"}
    else:
        result = recover_serve(
            paths.store_root(), restart=args.restart, expected_boot_id=args.expected_boot_id,
            parent_pid=args.parent_pid, timeout=args.timeout,
        )
    if args.json:
        print(json.dumps(result))
    else:
        print(result["status"] if result["reason"] is None else f'{result["status"]}: {result["reason"]}')
    return 0 if result["ok"] else 2
