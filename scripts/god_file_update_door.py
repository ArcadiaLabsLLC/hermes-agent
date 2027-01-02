"""W0-G6 contract for the source updater. Each dependency must still be used and resolve.

Only exact named imports in this one module leave the grandfather comparison.
The main hooks are reached through update_cmd._m(), not through an import
alias, so the ordinary private-attribute walk cannot enumerate them.
"""

from __future__ import annotations

import ast

if __package__:
    from .god_file_door_operations import partition
    from .god_file_scope import imports_of
else:  # python scripts/god_file_probe.py
    from god_file_door_operations import partition
    from god_file_scope import imports_of

DOOR = "agent_runtime/upstream_doors/install_and_update.py"
RECOVERY = "hermes_cli._early_recovery"
MAIN = "hermes_cli.main"

# FH-UP-THE-UPDATER-PUBLISHES-ITS-CHECKOUT-BACKUP-PAUSE-AND-COMPLETION-OPERATIONS.
# One contract for both the layer probe and the release-merge resolution test.
DEPENDENCIES = {
    "hermes_cli.update_cmd_pause_gate": {"_checkout_move"},
    "hermes_cli.update_cmd": {
        "_base_git_cmd",
        "_begin_update_receipt_and_plan",
        "_complete_source_update",
        "_git_run",
        "_m",
        "_map_ssl_cert_file_for_git",
        "_pause_gateways_for_update",
        "_record_pre_update_backup_outcome",
        "_record_snapshot_stage",
        "_refuse_before_commit_point",
        "_resolve_update_options",
        "_resume_paused_gateways_at_exit",
        "_source_completion_request",
    },
    MAIN: {
        "PROJECT_ROOT",
        "_desktop_dist_exists",
        "_desktop_packaged_executable",
        "_installed_desktop_apps",
        "_run_pre_update_backup",
    },
    # After a pull by hand: the folders it emptied, and where Windows keeps each browser Hermes can drive.
    "hermes_cli.main_web_build": {"_prune_dropped_directories"},
    "hermes_cli.browser_connect": {"_BROWSERS"},
    RECOVERY: {"git_operation_in_progress", "interrupted_pull_marker", "is_object_id"},
}


def declared_reaches() -> set[tuple[str, str, str]]:
    return {(DOOR, module, name) for module, names in DEPENDENCIES.items() for name in names}


def _main_call(node: ast.expr) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_m"


def observed_reaches(tree: ast.Module) -> set[tuple[str, str, str]]:
    """Count named CLI imports and the attributes of _m() or its function-local binding.

    Other private attributes are never implicit permissions. Report an unknown
    receiver too, so hiding a new private read behind another call fails closed.
    """
    tree, _ = partition(DOOR, tree)
    found = {
        (DOOR, module, name or "*")
        for module, name, _ in imports_of(DOOR, tree)
        if module.split(".")[0] == "hermes_cli"
    }
    for statement in tree.body:
        found.update(_main_reads(statement))
    return found


def _main_reads(statement: ast.stmt) -> set[tuple[str, str, str]]:
    body = statement.body if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) else ()
    bindings = {
        target.id for stmt in body if isinstance(stmt, ast.Assign) and _main_call(stmt.value)
        for target in stmt.targets if isinstance(target, ast.Name)
    }
    reads = set()
    for node in ast.walk(statement):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {
            "getattr", "hasattr", "__import__", "vars",
        }:
            # The contract requires statically visible reads, never computed hook names.
            reads.add((DOOR, "<dynamic>", ast.unparse(node)))
        if not isinstance(node, ast.Attribute):
            continue
        owner = node.value
        if _main_call(owner) or (isinstance(owner, ast.Name) and owner.id in bindings):
            reads.add((DOOR, MAIN, node.attr))
        elif node.attr.startswith("_"):
            reads.add((DOOR, ast.unparse(owner), node.attr))
    return reads
