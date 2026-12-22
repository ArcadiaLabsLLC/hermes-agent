"""Platform branches the bundle closure walk prunes for its target.

The walk skips imports behind a platform branch that cannot run on the target, or behind
``agent_runtime.install_roots.runs_here`` when the selected profile switches the feature off.
"""

from __future__ import annotations

import ast


#: Platform probes a branch test may read -> the marker-environment key that answers it for the target.
_PLATFORM_PROBES = {("os", "name"): "os_name", ("sys", "platform"): "sys_platform"}


def _platform_value(node: ast.expr, env: dict) -> str | tuple[str, ...] | None:
    """``os.name`` / ``sys.platform`` / ``platform.system()`` -> the target's value (a tuple when one walk serves
    several targets that differ on it), else None."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        key = _PLATFORM_PROBES.get((node.value.id, node.attr))
        return env.get(key) if key else None
    if (isinstance(node, ast.Call) and not node.args and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and (node.func.value.id, node.func.attr) == ("platform", "system")):
        return env.get("platform_system")
    return None


def _agreed(value: str | tuple[str, ...] | None, holds) -> bool | None:
    """What ``holds`` answers when every target's value gives the same answer, else None: both arms stay live."""
    if value is None:
        return None
    answers = {holds(one) for one in ((value,) if isinstance(value, str) else value)}
    return answers.pop() if len(answers) == 1 else None


def _compare_truth(test: ast.Compare, env: dict) -> bool | None:
    if not (len(test.ops) == 1 and isinstance(test.ops[0], (ast.Eq, ast.NotEq))
            and isinstance(test.comparators[0], ast.Constant) and isinstance(test.comparators[0].value, str)):
        return None
    wanted, equal = test.comparators[0].value, isinstance(test.ops[0], ast.Eq)
    return _agreed(_platform_value(test.left, env), lambda value: (value == wanted) == equal)


def _startswith_truth(test: ast.Call, env: dict) -> bool | None:
    if not (isinstance(test.func, ast.Attribute) and test.func.attr == "startswith"
            and len(test.args) == 1 and isinstance(test.args[0], ast.Constant) and isinstance(test.args[0].value, str)):
        return None
    prefix = test.args[0].value
    return _agreed(_platform_value(test.func.value, env), lambda value: value.startswith(prefix))


#: Where ``runs_here`` is published: its own door, and the harness plugin's, which hands on the same function.
_PROFILE_PROBE_DOORS = ("agent_runtime.install_roots", "agent_runtime.plugin_doors.harness")


def _uses_profile_probe(tree: ast.AST) -> bool:
    """Trust only an unambiguous import of the profile's own ``runs_here``."""
    found = False
    for node in ast.walk(tree):
        match node:
            case ast.Import(names=names) | ast.ImportFrom(names=names):
                for alias in names:
                    if (alias.asname or alias.name.split(".")[0]) != "runs_here":
                        continue
                    if not (isinstance(node, ast.ImportFrom) and not node.level
                            and node.module in _PROFILE_PROBE_DOORS and alias.name == "runs_here"):
                        return False
                    found = True
            case (ast.Name(id="runs_here", ctx=ast.Store() | ast.Del())
                  | ast.FunctionDef(name="runs_here") | ast.AsyncFunctionDef(name="runs_here")
                  | ast.ClassDef(name="runs_here") | ast.ExceptHandler(name="runs_here")
                  | ast.MatchAs(name="runs_here") | ast.MatchStar(name="runs_here")
                  | ast.MatchMapping(rest="runs_here") | ast.arg(arg="runs_here")):
                return False
    return found


def _not_truth(test: ast.UnaryOp, env: dict, switched_off: tuple[str, ...]) -> bool | None:
    if not isinstance(test.op, ast.Not):
        return None
    inner = _branch_truth(test.operand, env, switched_off)
    return None if inner is None else not inner


def _bool_truth(test: ast.BoolOp, env: dict, switched_off: tuple[str, ...]) -> bool | None:
    decisive = isinstance(test.op, ast.Or)
    values = [_branch_truth(value, env, switched_off) for value in test.values]
    if decisive in values:
        return decisive
    return None if None in values else not decisive


def _call_truth(test: ast.Call, env: dict, switched_off: tuple[str, ...]) -> bool | None:
    match test:
        case ast.Call(func=ast.Name(id="runs_here"), args=[ast.Constant(value=str(module))], keywords=[]):
            if any(module == off or module.startswith(off + ".") for off in switched_off):
                return False
            # A module that the profile permits might still be absent.
            return None
        case _:
            return _startswith_truth(test, env)


_BRANCH_TRUTH = {
    ast.UnaryOp: _not_truth,
    ast.BoolOp: _bool_truth,
    ast.Call: _call_truth,
    ast.Compare: lambda test, env, _off: _compare_truth(test, env),
}


def _branch_truth(test: ast.expr, env: dict, switched_off: tuple[str, ...]) -> bool | None:
    rule = _BRANCH_TRUTH.get(type(test))
    return None if rule is None else rule(test, env, switched_off)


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
