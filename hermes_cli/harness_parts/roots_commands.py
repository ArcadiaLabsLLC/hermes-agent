"""``hermes harness roots``: list, set and unset the machine roots.

Separate because the machine-root registry (``agent_runtime.install_roots.machine_roots``) is
its own store; these verbs are its operator door and hold no rule of their own.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.vocabulary import NotFound
from hermes_cli.harness_parts.errors import emit_harness_error
from agent_runtime.vocabulary import object_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = [
    "_cmd_roots_list",
    "_cmd_roots_set",
    "_cmd_roots_unset",
]


def _cmd_roots_list(args) -> int:
    from agent_runtime.install_roots import load_machine_roots, machine_roots_registry_paths

    roots = load_machine_roots(refresh=True)
    payload = roots.row()
    payload["registry_paths"] = [str(path) for path in machine_roots_registry_paths()]
    emit_envelope(object_envelope("machine_roots", payload), args=args, default_output="json")
    return 0


def _cmd_roots_set(args) -> int:
    from agent_runtime.install_roots import load_machine_roots, write_machine_roots

    path = Path(str(args.path)).expanduser()
    if not path.is_absolute():
        return emit_harness_error(
            ValueError(f"'{args.path}' is not absolute"),
            args=args,
            code="invalid_payload",
            message="A machine root must be an ABSOLUTE local path — relative bindings are exactly the portability bug this replaces.",
        )
    if not path.exists() and not getattr(args, "allow_missing", False):
        return emit_harness_error(
            FileNotFoundError(str(path)),
            args=args,
            code="not_found",
            message=f"{path} does not exist on this machine. Re-run with --allow-missing to bind it anyway.",
        )
    roots = dict(load_machine_roots(refresh=True).roots)
    roots[str(args.name)] = str(path)
    result = write_machine_roots(roots, dry_run=bool(getattr(args, "dry_run", False)))
    emit_envelope(object_envelope("machine_roots", result), args=args, default_output="json")
    return 0


def _cmd_roots_unset(args) -> int:
    from agent_runtime.install_roots import load_machine_roots, write_machine_roots

    roots = dict(load_machine_roots(refresh=True).roots)
    if str(args.name) not in roots:
        return emit_harness_error(
            NotFound(str(args.name)), args=args, message=f"Machine root '{args.name}' is not bound."
        )
    roots.pop(str(args.name))
    result = write_machine_roots(roots, dry_run=bool(getattr(args, "dry_run", False)))
    emit_envelope(object_envelope("machine_roots", result), args=args, default_output="json")
    return 0
