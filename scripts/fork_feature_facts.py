"""What the fork feature map reads out of one source file, kept on disk by the file's content.

The map asks three things of every production file: the imports that can run, the string literals that name
a module, and the methods it registers. Those depend on the file's path and text alone, so an answer holds
for as long as the text does, in every work tree and branch of this clone. The key is the path and the whole
text; the store is dropped when the code that reads the answers, or Python itself, changes. A lost or broken
store costs time and nothing else.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import warnings
from pathlib import Path
from typing import NamedTuple

from scripts.god_file_domain_layers import run_imports
from scripts.god_file_scope import resolve_from

DOTTED = re.compile(r"^[A-Za-z_][\w]*(?:\.[A-Za-z_][\w-]*)+(?::[\w.]+)?$")
#: Answers kept at once: some three trees' worth. Over it only what the last run used stays.
MOST_KEPT = 16_000
#: The code whose change forgets every kept answer.
_READERS = ("fork_feature_facts.py", "god_file_domain_layers.py", "god_file_scope.py")


class Facts(NamedTuple):
    imports: list[tuple[str, int]]  # (dotted target, line), TYPE_CHECKING left out
    literals: list[str]  # module names spelled in strings
    methods: list[str]  # names registered with ``@method("...")``


def read_facts(path: str, source: str) -> Facts | None:
    """The file's facts, or None when it does not parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            module = ast.parse(source, filename=path)
    except SyntaxError:
        return None
    literals, methods = [], []
    for node in ast.walk(module):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and DOTTED.match(node.value):
                literals.append(node.value.split(":")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for deco in node.decorator_list:
                if (isinstance(deco, ast.Call) and getattr(deco.func, "id", getattr(deco.func, "attr", "")) == "method"
                        and deco.args and isinstance(deco.args[0], ast.Constant) and isinstance(deco.args[0].value, str)):
                    methods.append(deco.args[0].value)
    return Facts(list(run_imports(path, module, resolve_from)), literals, methods)


def store_path(root: Path) -> Path:
    """In the clone's own git folder, which all its work trees share."""
    out = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True, check=True, timeout=30)
    return Path(out.stdout.strip()) / "fork-feature-facts.json"


class KeptFacts:
    """:func:`read_facts` with its answers kept at ``path`` between runs."""

    def __init__(self, path: Path):
        self._path, self._used, self.read = path, {}, 0
        here = Path(__file__).resolve().parent
        code = b"\0".join((here / name).read_bytes() for name in _READERS)
        self._reader = hashlib.sha256(sys.version.encode() + b"\0" + code).hexdigest()
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            self._kept = kept["rows"] if kept["reader"] == self._reader else {}
        except (OSError, ValueError, KeyError, TypeError):
            self._kept = {}

    def __call__(self, path: str, source: str) -> Facts | None:
        # MUTATION: leave ``source`` out of the key and test_a_kept_answer_is_never_given_for_an_edited_file reddens.
        key = hashlib.sha256(f"{path}\0{source}".encode("utf-8", "surrogatepass")).hexdigest()
        if key not in self._used:
            if key in self._kept:
                self._used[key] = self._kept[key]
            else:
                self.read += 1
                self._used[key] = read_facts(path, source)
        row = self._used[key]
        return None if row is None else Facts([(dotted, line) for dotted, line in row[0]], row[1], row[2])

    def save(self) -> None:
        """Keep this run's answers beside the older ones; a store that cannot be written is no failure."""
        if not self.read:
            return
        rows = {**self._kept, **self._used}
        text = json.dumps({"reader": self._reader, "rows": rows if len(rows) <= MOST_KEPT else self._used})
        temporary = self._path.with_suffix(f".{os.getpid()}.tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(text, encoding="utf-8")
            temporary.replace(self._path)  # another run reads the old store or the new one, never half
        except OSError:
            temporary.unlink(missing_ok=True)
