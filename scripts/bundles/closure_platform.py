"""Platform branches the bundle closure walk prunes for its target.

The walk skips imports behind a platform branch that cannot run on the target, or behind
``agent_runtime.install_roots.runs_here`` when the selected profile switches the feature off.
"""

from __future__ import annotations

import ast


#: Platform probes a branch test may read -> the marker-environment key that answers it for the target.
_PLATFORM_PROBES = {("os", "name"): "os_name", ("sys", "platform"): "sys_platform"}


def _platform_value(node: ast.expr, env: dict) -> str | None:
    """``os.name`` / ``sys.platform`` / ``platform.system()`` -> the target's value, else None."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        key = _PLATFORM_PROBES.get((node.value.id, node.attr))
        return env.get(key) if key else None
    if (isinstance(node, ast.Call) and not node.args and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and (node.func.value.id, node.func.attr) == ("platform", "system")):
        return env.get("platform_system")
    return None


def _compare_truth(test: ast.Compare, env: dict) -> bool | None:
    if not (len(test.ops) == 1 and isinstance(test.ops[0], (ast.Eq, ast.NotEq))
            and isinstance(test.comparators[0], ast.Constant) and isinstance(test.comparators[0].value, str)):
        return None
    value = _platform_value(test.left, env)
    if value is None:
        return None
    return (value == test.comparators[0].value) == isinstance(test.ops[0], ast.Eq)


def _startswith_truth(test: ast.Call, env: dict) -> bool | None:
    if not (isinstance(test.func, ast.Attribute) and test.func.attr == "startswith"
            and len(test.args) == 1 and isinstance(test.args[0], ast.Constant) and isinstance(test.args[0].value, str)):
        return None
    value = _platform_value(test.func.value, env)
    return None if value is None else value.startswith(test.args[0].value)


#: Branch-test node type -> the rule that reads it as a platform test.
_TRUTH_BY_NODE = {ast.Compare: _compare_truth, ast.Call: _startswith_truth}


def _platform_truth(test: ast.expr, env: dict) -> bool | None:
    """Whether a branch test on the platform holds for the target; None when it is not one.

    ``os.name == "nt"``, ``sys.platform != "win32"``, ``platform.system() == "Windows"``,
    ``sys.platform.startswith("win")``."""
    rule = _TRUTH_BY_NODE.get(type(test))
    return None if rule is None else rule(test, env)


_NAMED_BINDINGS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)


def _uses_profile_probe(tree: ast.AST) -> bool:
    """Trust only an unambiguous import of the profile's own ``runs_here``."""
    found = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if (alias.asname or alias.name.split(".")[0]) != "runs_here":
                    continue
                if (not isinstance(node, ast.ImportFrom) or node.level
                        or node.module != "agent_runtime.install_roots" or alias.name != "runs_here"):
                    return False
                found = True
        elif isinstance(node, ast.Name) and node.id == "runs_here" and not isinstance(node.ctx, ast.Load):
            return False
        elif isinstance(node, _NAMED_BINDINGS) and node.name == "runs_here":
            return False
        elif isinstance(node, ast.arg) and node.arg == "runs_here":
            return False
        elif isinstance(node, ast.MatchMapping) and node.rest == "runs_here":
            return False
    return found


def _branch_truth(test: ast.expr, env: dict, switched_off: tuple[str, ...]) -> bool | None:
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        inner = _branch_truth(test.operand, env, switched_off)
        return None if inner is None else not inner
    if isinstance(test, ast.BoolOp):
        decisive = isinstance(test.op, ast.Or)
        values = [_branch_truth(value, env, switched_off) for value in test.values]
        if decisive in values:
            return decisive
        return None if None in values else not decisive
    if (switched_off and isinstance(test, ast.Call) and isinstance(test.func, ast.Name)
            and test.func.id == "runs_here" and len(test.args) == 1 and not test.keywords
            and isinstance(test.args[0], ast.Constant) and isinstance(test.args[0].value, str)):
        module = test.args[0].value
        if any(module == off or module.startswith(off + ".") for off in switched_off):
            return False
        # A module that the profile permits might still be absent.
    return _platform_truth(test, env)


def _terminates(body: list[ast.stmt]) -> bool:
    return bool(body) and isinstance(body[-1], (ast.Return, ast.Raise))


def dead_for_target(tree: ast.AST, env: dict, switched_off: tuple[str, ...] = ()) -> set[int]:
    """Ids of every node a platform or profile branch makes unreachable: the untaken arm of an
    ``if`` on the platform, and the statements after an arm that holds and always returns/raises
    (``if os.name == "posix": ...; return`` then the Windows path). A lazy ``import portalocker`` on
    the Windows path is no load a Linux bundle must satisfy (PKG-CLOSURE-PLATFORM-GUARDED-IMPORTS)."""
    off = switched_off if switched_off and _uses_profile_probe(tree) else ()
    dead: set[int] = set()

    def bury(stmts) -> None:
        for stmt in stmts:
            dead.update(id(n) for n in ast.walk(stmt))

    for node in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(node, field, None)
            if not isinstance(stmts, list):
                continue
            for index, stmt in enumerate(stmts):
                if not isinstance(stmt, ast.If) or (truth := _branch_truth(stmt.test, env, off)) is None:
                    continue
                live, gone = (stmt.body, stmt.orelse) if truth else (stmt.orelse, stmt.body)
                bury(gone)
                if _terminates(live):
                    bury(stmts[index + 1:])
    return dead
