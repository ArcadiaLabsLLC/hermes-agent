"""Slice C codemod (lane w1219ah-hmstores): agent_runtime/install_roots/paths.py -> roots.py, every importer repointed.

Row RT-PKG-EACH-STORES-FILE-LOCATIONS-LIVE-WITH-THE-FEATURE-THAT-OWNS-THE-STORE, slice 5.

From a checkout root:  python scripts/codemods/install_roots_paths_to_roots.py [--apply]

Without --apply it only reports. With --apply it rewrites every tracked file that still names the old module:
`from agent_runtime.install_roots import paths` becomes `... import roots` and each read of that module binding
(`paths.store_root()`) becomes `roots.store_root()`, scope-aware, so a local `paths` variable is left alone; a file
that already binds `roots` imports it `as install_roots_paths`. The `git mv` and door edit run only while the old
file still exists, so a lane that merged main after the move re-runs it on its own branch to fix its new importers.
Files it cannot rewrite safely (a module-level rebinding of `paths`) are listed under MANUAL.
"""
from __future__ import annotations

import ast
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

APPLY = "--apply" in sys.argv
OLD_MOD, NEW_MOD = "agent_runtime.install_roots.paths", "agent_runtime.install_roots.roots"
OLD_FILE, NEW_FILE = "agent_runtime/install_roots/paths.py", "agent_runtime/install_roots/roots.py"


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True)


def other_bindings(tree: ast.AST, name: str) -> bool:
    """`name` is bound in the file by anything but `from agent_runtime.install_roots import paths`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, (ast.Store, ast.Del)):
            return True
        if isinstance(node, ast.arg) and node.arg == name:
            return True
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return True
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if bound != name:
                    continue
                if isinstance(node, ast.ImportFrom) and node.module in ("agent_runtime.install_roots",) and alias.name == "paths" and not alias.asname:
                    continue
                if isinstance(node, ast.ImportFrom) and node.level and node.module is None and alias.name == "paths" and not alias.asname:
                    continue  # `from . import paths` inside install_roots
                return True
    return False


def binds_paths_module(tree: ast.AST, *, relative_ok: bool) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == "paths" and not a.asname for a in node.names):
            if node.module == "agent_runtime.install_roots" or (relative_ok and node.level and node.module is None):
                return True
    return False


class _Scopes(ast.NodeVisitor):
    """Positions of `paths` loads that read the module binding: not shadowed by a function-local binding."""

    def __init__(self) -> None:
        self.hits: list[tuple[int, int]] = []
        self.stack: list[bool] = []

    @staticmethod
    def _binds(node: ast.AST) -> bool:
        """`paths` is bound in this scope itself (args, a store, a comprehension target), nested scopes left out."""
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return any(isinstance(n, ast.Name) and n.id == "paths" for g in node.generators for n in ast.walk(g.target))
        args = node.args
        every = [*args.posonlyargs, *args.args, *args.kwonlyargs, *(a for a in (args.vararg, args.kwarg) if a)]
        if any(a.arg == "paths" for a in every):
            return True
        todo = list(node.body) if isinstance(node.body, list) else [node.body]
        while todo:
            cur = todo.pop()
            if isinstance(cur, ast.Name) and cur.id == "paths" and isinstance(cur.ctx, (ast.Store, ast.Del)):
                return True
            if isinstance(cur, (ast.Import, ast.ImportFrom)) and any((x.asname or x.name.split(".")[0]) == "paths" for x in cur.names):
                ours = isinstance(cur, ast.ImportFrom) and (cur.module == "agent_runtime.install_roots"
                                                             or (cur.level and cur.module is None))
                if not ours:
                    return True
            for child in ast.iter_child_nodes(cur):
                if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
                                          ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    todo.append(child)
        return False

    def _scope(self, node: ast.AST) -> None:
        self.stack.append(self._binds(node))
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_Lambda = _scope

    def visit_ListComp(self, node):  # noqa: N802
        self.stack.append(self._binds(node)); self.generic_visit(node); self.stack.pop()

    visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_ListComp

    def visit_Name(self, node: ast.Name) -> None:  # noqa: N802
        if node.id == "paths" and isinstance(node.ctx, ast.Load) and not any(self.stack):
            self.hits.append((node.lineno, node.col_offset))


def module_level_rebinds(tree: ast.Module) -> bool:
    for node in tree.body:
        for sub in ast.walk(node):
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.For, ast.With)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and sub.id == "paths" and isinstance(sub.ctx, ast.Store):
                    return True
    return False


def rename_module_uses(src: str, tree: ast.Module, new_name: str) -> str:
    finder = _Scopes()
    finder.visit(tree)
    lines = src.splitlines(keepends=True)
    for lineno, col in sorted(finder.hits, reverse=True):
        line = lines[lineno - 1]
        enc = line.encode("utf-8")
        assert enc[col:col + 5] == b"paths", (lineno, line)
        lines[lineno - 1] = (enc[:col] + new_name.encode() + enc[col + 5:]).decode("utf-8")
    return "".join(lines)


def rewrite_imports(src: str, *, relative_ok: bool, as_part: str) -> str:
    """Every `from agent_runtime.install_roots import ... paths [as x] ...` (one line or parenthesised) names roots."""
    tree = ast.parse(src)
    lines = src.splitlines(keepends=True)
    for node in sorted((n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)), key=lambda n: -n.lineno):
        if not (node.module == "agent_runtime.install_roots" or (relative_ok and node.level and node.module is None)):
            continue
        hit = [a for a in node.names if a.name == "paths"]
        if not hit:
            continue
        repl = "roots" + ("" if hit[0].asname else as_part)
        span = "".join(lines[node.lineno - 1:node.end_lineno])
        head, sep, tail = span.partition("import")
        span = head + sep + re.sub(r"\bpaths\b", repl, tail, count=1)
        lines[node.lineno - 1:node.end_lineno] = [span]
    return "".join(lines)


def binds_aliased(tree: ast.AST, *, relative_ok: bool) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == "paths" and a.asname for a in node.names):
            if node.module == "agent_runtime.install_roots" or (relative_ok and node.level and node.module is None):
                return True
    return False


def main() -> None:
    manual, changed = [], []
    me = Path(__file__).resolve()
    files = [f for f in git("ls-files", "*.py", "*.md", "*.yaml", "*.yml", "*.json", "*.toml").split()
             if Path(f).is_file() and Path(f).resolve() != me and not f.startswith("Harness_Brain/")]
    for f in files:
        src = Path(f).read_text(encoding="utf-8")
        new = src.replace(OLD_MOD, NEW_MOD).replace(OLD_FILE, NEW_FILE)
        if f.endswith(".py"):
            inside = f.startswith("agent_runtime/install_roots/")  # a relative `paths` names this module only here
            if inside:
                new = re.sub(r"from (\.+)paths import", r"from \1roots import", new)
            try:
                tree = ast.parse(src)
            except SyntaxError:
                tree = None
            if tree is not None and binds_paths_module(tree, relative_ok=inside):
                if module_level_rebinds(tree):
                    manual.append(f)
                else:
                    name = "install_roots_paths" if other_bindings(tree, "roots") else "roots"
                    renamed = rename_module_uses(new, ast.parse(new), name)
                    as_part = " as install_roots_paths" if name != "roots" else ""
                    new = rewrite_imports(renamed, relative_ok=inside, as_part=as_part)
            elif tree is not None and binds_aliased(tree, relative_ok=inside):
                new = rewrite_imports(new, relative_ok=inside, as_part="")
        if f.endswith(".py"):
            # Code inside a string (a child process's script): keep its own `paths` name, bound to the new module.
            new = re.sub(r"^from agent_runtime\.install_roots import paths$", "from agent_runtime.install_roots import roots as paths",
                         new, flags=re.M)
        if new != src:
            changed.append(f)
            if APPLY:
                Path(f).write_text(new, encoding="utf-8")
    if APPLY and Path(OLD_FILE).exists():
        door = Path("agent_runtime/install_roots/__init__.py")
        text = door.read_text(encoding="utf-8").replace('    "paths": "agent_runtime.install_roots.roots",', '    "roots": "agent_runtime.install_roots.roots",')
        text = text.replace("- ``paths``: the runtime root and the path catalogue of every store under it.",
                            "- ``roots``: the runtime root, its isolation gates and the safe path-name helpers.")
        door.write_text(text, encoding="utf-8")
        subprocess.check_call(["git", "mv", OLD_FILE, NEW_FILE])
    print(f"changed {len(changed)} files; MANUAL {len(manual)}:")
    print("\n".join(manual))


if __name__ == "__main__":
    main()
