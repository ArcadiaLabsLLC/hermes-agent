"""Profile gate: may a bundle profile ship to its targets? — over the whole-wheel import closure.

Replaces the July ``mobile_core/tools/import_gate.py``, which scanned one
vendored package and banned the ``agent_runtime`` / config / auth code phones
now import from the real wheel (architecture §4, "Profile gate"). This gate
reads the profile manifest and walks what the profile PACKAGES — its roots, its
bundled plugins, the enclosing packages of every kept module (their
``__init__`` runs on import), never into ``packaging.switched_off_modules`` —
with the closure walk of ``scripts/bundle_profile_closure.py`` (one walk, one
set of shipping rules; this module only judges the result).

Refused (each a row with the evidence that convicts it):

* ``provider_sdk`` — a provider SDK ships (architecture §6: raw HTTP only);
* ``native`` — a compiled distribution ships (no pure-Python wheel in
  ``uv.lock`` — Rust-backed ``pydantic-core`` / ``jiter`` are the headline
  cases) and ``packaging.admitted_native`` does not admit it;
* ``unproven`` — a shipped distribution has no wheel in ``uv.lock`` to judge;
* ``process`` — ``psutil`` / pty packages ship, or a kept module imports the
  stdlib ``pty`` / ``tty`` / ``termios`` outside an ImportError guard;
* ``browser`` — a browser or computer-use tool module is kept, or a browser
  automation distribution ships;
* ``subprocess_call`` — a kept module CALLS a process spawner (the stdlib
  import alone is allowed: the auth path reaches it);
* ``pinned`` — a switched-off (absent) module that a kept module imports at
  module level, unguarded: the profile cannot leave it out without a seam. The
  loop's lifecycle placeholders are such a seam: a module whose every imported
  name resolves on the placeholder the embedded entry registers — asked in a
  child interpreter with the switched-off modules absent — is reported as
  answered, not pinned. So is a module the packager's plan ships in the
  profile's sibling tree (``packaging.forced_sibling_tree``: ``phone_forced/``,
  which the embedded entry mounts on ``tools.__path__`` / ``plugins.__path__``),
  read from the plan itself (:func:`forced_tree_seams`);
* ``closure`` — the closure's own packaging refusals (an omitted distribution
  imported unguarded, …);
* ``stale_site`` — a shipped distribution installed here at a version
  ``uv.lock`` does not pin: the plan followed its old requirements, so the
  other findings may blame the closure for this environment.

Pure-Python dependencies (``requests``, ``httpx``, …) are allowed. A profile
that names no ``packaging.targets`` is judged for the desktop interpreter.

The refusal list is the work list, not an embarrassment: ``--markdown`` writes
it for the doc the Stage 2 row points at, and the exit code is 1 while it is
non-empty.
"""

from __future__ import annotations

import argparse
import ast
import importlib.metadata as md
import json
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.bundle_profile_closure import (  # after the path insert, like the closure's own callers
    TARGET_ENV,
    TARGETS,
    GraphFacts,
    WalkFacts,
    _guarded_ids,
    _lock,
    _norm,
    refusals as closure_refusals,
    stale_against_lock,
    walking_for,
)
from scripts.bundles.phone_wheels import alignment_problems, loaded_by, pinned_wheel, with_companions

#: Provider SDKs: architecture §6 — phones call every provider over raw HTTP.
PROVIDER_SDKS = frozenset({
    "openai", "anthropic", "elevenlabs", "mcp", "google-genai", "google-generativeai",
    "google-cloud-aiplatform", "mistralai", "cohere", "groq", "boto3", "botocore",
    "azure-identity", "litellm", "fal-client", "together", "replicate",
})
#: Process-table / pseudo-terminal distributions.
PROCESS_DISTRIBUTIONS = frozenset({"psutil", "ptyprocess", "pexpect", "pywinpty"})
#: Stdlib pseudo-terminal modules (a phone has no terminal to allocate).
PTY_MODULES = frozenset({"pty", "tty", "termios"})
#: Browser automation distributions.
BROWSER_DISTRIBUTIONS = frozenset({"playwright", "selenium", "browser-use", "pyppeteer"})
#: First-party browser / computer-use tool modules (prefixes).
BROWSER_MODULE_PREFIXES = ("tools.browser", "tools.computer_use", "plugins.browser", "browser.")
#: Process spawners, by dotted call name. ``subprocess`` itself may be imported.
SPAWN_CALLS = frozenset({
    *(f"subprocess.{n}" for n in ("run", "Popen", "call", "check_call", "check_output",
                                   "getoutput", "getstatusoutput")),
    *(f"os.{n}" for n in ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp",
                           "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve",
                           "spawnvp", "spawnvpe", "execl", "execle", "execlp", "execlpe",
                           "execv", "execve", "execvp", "execvpe", "startfile")),
    "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell",
})


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value)
        return f"{head}.{node.attr}" if head else None
    return None


def _parse(path: Path) -> ast.AST | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return None


def module_findings(module: str, path: Path) -> list[dict]:
    """Spawn calls and unguarded pty imports in one kept module's source."""
    return _file_facts(module, path)["findings"]


def _file_facts(module: str, path: Path) -> dict:
    """:func:`_read_facts` of the file at ``path`` (``scripts/bundles/kept_reads.py`` keeps its answers)."""
    try:
        source = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return {"findings": [], "eager": []}
    return _read_facts(module, path.name == "__init__.py", source)


def _read_facts(module: str, is_pkg: bool, source: str) -> dict:
    """What the gate asks of one file, from one parse: its ``findings``, and its unguarded module-level imports,
    ``eager``: ``[module, None]`` for ``import module``, ``[base, names]`` for ``from base import names``."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source, filename=module)
    except SyntaxError:
        return {"findings": [], "eager": []}
    guarded = _guarded_ids(tree)
    package = module if is_pkg else module.rpartition(".")[0]
    eager: list[list] = []
    for node in tree.body:
        if id(node) in guarded:
            continue
        if isinstance(node, ast.Import):
            eager += [[alias.name, None] for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            eager.append([_import_from_base(node, package), [alias.name for alias in node.names]])
    return {"findings": _findings_in(tree, module, guarded), "eager": eager}


def _findings_in(tree: ast.AST, module: str, guarded: set[int]) -> list[dict]:
    # Local names bound to a spawner or its module: ``from subprocess import run as r``,
    # ``import subprocess as sp``.
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ("subprocess", "os", "asyncio"):
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module in ("subprocess", "os", "asyncio") \
                and not node.level:
            for alias in node.names:
                if f"{node.module}.{alias.name}" in SPAWN_CALLS:
                    aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _dotted(node.func)
            if name is None:
                continue
            head, _, rest = name.partition(".")
            resolved = aliases.get(name) or (f"{aliases[head]}.{rest}" if rest and head in aliases else None)
            if resolved in SPAWN_CALLS:
                found.append({"kind": "subprocess_call", "subject": resolved, "module": module,
                              "line": node.lineno})
        elif isinstance(node, (ast.Import, ast.ImportFrom)) and id(node) not in guarded:
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if not node.level else []
            for name in names:
                if name.split(".")[0] in PTY_MODULES:
                    found.append({"kind": "process", "subject": name.split(".")[0], "module": module,
                                  "line": node.lineno})
    return found


def is_pure(lock_entry: dict) -> bool | None:
    """True: a pure-Python wheel exists; False: only compiled wheels; None: no wheel to judge."""
    wheels = [w.get("url", "") for w in lock_entry.get("wheels", [])]
    if not wheels:
        return None
    return any(url.endswith("-none-any.whl") for url in wheels)


#: phone target -> the platform-tag fragments of the compiled wheel the pool would install there
#: (``uv pip install --python-platform`` takes the most specific wheel, never the pure one beside it).
_TARGET_WHEEL_TAGS = {"android_arm64": ("-android_", "_arm64_v8a.whl"), "ios_arm64": ("-ios_", "_arm64_iphoneos.whl")}


def installs_pure(lock_entry: dict, target: str | None, *, pure_only: bool = False) -> bool | None:
    """The wheel the TARGET's pool installs: True when it is the pure one, False when a compiled one, None
    when the lock has no wheel. ``pure_only`` (``packaging.pure_wheels``): the pool keeps only the
    ``none-any`` hash (``scripts/bundles/requirement_blocks.py``), so the pure wheel is what installs.
    A desktop target (``None``) keeps :func:`is_pure`'s reading."""
    pure = is_pure(lock_entry)
    if pure is None or target not in _TARGET_WHEEL_TAGS or pure_only:
        return pure
    platform, arch = _TARGET_WHEEL_TAGS[target]
    python = f"-cp{TARGETS[target]['python_version'].replace('.', '')}-"
    compiled = [url for url in (w.get("url", "") for w in lock_entry.get("wheels", []))
                if platform in url and url.endswith(arch) and (python in url or "-abi3-" in url)]
    return pure and not compiled


def distribution_findings(shipped, lock: dict[str, dict], admitted_native, target: str | None = None,
                          pure_wheels=()) -> list[dict]:
    admitted = {_norm(d) for d in admitted_native}
    pure_only = {_norm(d) for d in pure_wheels}
    out = []
    for name in sorted(shipped):
        if name in PROVIDER_SDKS:
            out.append({"kind": "provider_sdk", "subject": name})
        if name in PROCESS_DISTRIBUTIONS:
            out.append({"kind": "process", "subject": name})
        if name in BROWSER_DISTRIBUTIONS:
            out.append({"kind": "browser", "subject": name})
        pinned = pinned_wheel(name, target)
        if pinned is not None:  # a phone pin replaces uv.lock's block on this target: judge the pinned wheel
            if not pinned.endswith("-none-any.whl") and name not in admitted:
                out.append({"kind": "native", "subject": name})
            continue
        entry = lock.get(name)
        if entry is None:
            out.append({"kind": "unproven", "subject": name, "detail": "not in uv.lock"})
            continue
        pure = installs_pure(entry, target, pure_only=name in pure_only)
        if pure is None:
            out.append({"kind": "unproven", "subject": name, "detail": "no wheel in uv.lock"})
        elif not pure and name not in admitted:
            out.append({"kind": "native", "subject": name})
    return out


def _import_from_base(node: ast.ImportFrom, package: str) -> str:
    """The absolute module an ``ImportFrom`` names, a relative one resolved against ``package``."""
    base = node.module or ""
    if not node.level:
        return base
    anchor = package.split(".")[: len(package.split(".")) - (node.level - 1)]
    return ".".join([*anchor, base] if base else anchor)


def _record_eager_imports(eager: list[list], out: dict[str, set[str] | None],
                          facades: dict[str, dict[str, str]]) -> None:
    """Fold one kept module's unguarded module-level imports of pinned modules into ``out``; a name
    imported from a lazy door counts against the module the door's table says defines it, as
    :func:`scripts.bundle_profile_closure.resolve_owner` resolves it (a door name equal to its
    module binds the module itself)."""
    for base, names in eager:
        if names is None:
            if base in out:
                out[base] = None
            continue
        if base in out and out[base] is not None:
            out[base].update(names)
        for name in names if base in facades else ():
            target = facades[base].get(name)
            if target not in out or out[target] is None:
                continue
            if target == f"{base}.{name}":
                out[target] = None
            else:
                out[target].add(name)


def eager_imported_names(pinned: set[str], kept, index: dict[str, Path],
                         facades: dict[str, dict[str, str]]) -> dict[str, set[str] | None]:
    """pinned module -> the names kept modules import from it at module level, unguarded; None
    when some kept module binds the module itself (``import m``), whose later uses no name list
    can bound."""
    out: dict[str, set[str] | None] = {m: set() for m in pinned}
    for module in kept:
        _record_eager_imports(_file_facts(module, index[module])["eager"], out, facades)
    return out


#: Run in a child interpreter: the profile's switched-off modules and omitted libraries absent, the loop's placeholders
#: registered as the embedded entry registers them, then each name the kept code imports at module
#: level asked of the module that is actually in ``sys.modules``.
_PLACEHOLDER_PROBE = r"""
import json, sys
root, off, wanted = sys.argv[1], tuple(json.loads(sys.argv[2])), json.loads(sys.argv[3])
sys.path.insert(0, root)

class Absent:
    def find_spec(self, name, path=None, target=None):
        if any(name == m or name.startswith(m + ".") for m in off):
            raise ModuleNotFoundError(f"not on this profile: {name}", name=name)

sys.meta_path.insert(0, Absent())
from agent_runtime.chat_tools import ensure_lifecycle_placeholders, is_lifecycle_placeholder

ensure_lifecycle_placeholders()
answered = {}
for module, names in wanted.items():
    stand_in = sys.modules.get(module)
    ok = stand_in is not None and is_lifecycle_placeholder(stand_in)
    for name in names:
        try:
            getattr(stand_in, name)  # a table name resolves (a stand-in callable or value); any other raises
        except Exception:
            ok = False
    answered[module] = ok
print(json.dumps(answered))
"""


def placeholder_seams(manifest, walk, index: dict[str, Path]) -> dict[str, list[str]]:
    """The pinned modules the loop's placeholders (``agent_runtime.chat_tools.loop_tool_lifecycles``) answer:
    every name kept code imports from them at module level resolves on the placeholder the embedded
    entry registers. Proven at run time in a child interpreter, never by reading the placeholder
    table's spelling: a name the table lacks raises there, and the module stays pinned."""
    import subprocess

    from scripts.bundle_profile_closure import facade_exports

    names = eager_imported_names(set(walk.pinned), walk.kept, index, facade_exports())
    wanted = {m: sorted(n) for m, n in names.items() if n}
    if not wanted:
        return {}
    # A library the profile leaves out is absent too: a stand-in may stand where only that library is missing.
    absent = [*manifest.switched_off_modules, *(top for row in manifest.omitted_distributions for top in row["imports"])]
    done = subprocess.run(
        [sys.executable, "-c", _PLACEHOLDER_PROBE, str(ROOT), json.dumps(absent),
         json.dumps(wanted)],
        capture_output=True, text=True, timeout=300, cwd=ROOT, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"placeholder probe failed: {done.stderr[-2000:]}")
    answered = json.loads(done.stdout.strip().splitlines()[-1])
    return {m: wanted[m] for m in sorted(wanted) if answered.get(m)}


#: Run in a child interpreter: the phone's absences, placeholders and SDK shim in place, a Hermes home
#: holding the profile's config, then the phone entry's ``ensure_spawn_stand_ins``. Every table row's
#: module is imported and its function must BE a stand-in for that exact row (a stale name raises and
#: the probe fails); then each finding's enclosing ``def`` chain is asked of the live module.
_SPAWN_PROBE = r"""
import json, os, sys, tempfile
root, off, config, sites, table_ref, out = (sys.argv[1], tuple(json.loads(sys.argv[2])), sys.argv[3],
                                           json.loads(sys.argv[4]), sys.argv[5], sys.argv[6])
sys.path.insert(0, root)
home = tempfile.mkdtemp(prefix="spawn-seams-")
with open(os.path.join(home, "config.yaml"), "w", encoding="utf-8") as fh:
    fh.write(config)  # JSON is YAML
os.environ["HERMES_HOME"] = home

class Absent:
    def find_spec(self, name, path=None, target=None):
        if any(name == m or name.startswith(m + ".") for m in off):
            raise ModuleNotFoundError(f"switched off: {name}", name=name)

sys.meta_path.insert(0, Absent())
import importlib
from agent_runtime.chat_tools import ensure_lifecycle_placeholders
from agent_runtime.phone import ensure_provider_sdk_shim
from agent_runtime.phone import ensure_spawn_stand_ins, spawn_stand_in_of

ensure_lifecycle_placeholders()
ensure_provider_sdk_shim()
table_module, _, table_name = table_ref.partition(":")
table = getattr(importlib.import_module(table_module), table_name) if table_name else None
installed = ensure_spawn_stand_ins(table)
if not installed:  # a profile with a provider SDK (desktop) is not the phone: nothing is answered
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"answered": [], "unimportable": {}}, fh)
    sys.exit(0)
for row in (table if table is not None else importlib.import_module("agent_runtime.phone").SPAWN_STAND_INS):
    obj = importlib.import_module(row.module)
    for part in row.qualname.split("."):
        obj = obj.__dict__[part] if isinstance(obj, type) else getattr(obj, part)
    if spawn_stand_in_of(obj) != (row.module, row.qualname):
        sys.exit(f"table row {row.module}.{row.qualname} is not bound to its stand-in")
answered, unimportable = [], {}
for module, line, chain in sites:
    if module in unimportable:
        continue
    try:
        obj, prefix = importlib.import_module(module), []
    except Exception as exc:  # a kept module the profile cannot import is a finding, not a probe crash
        unimportable[module] = f"{type(exc).__name__}: {exc}"
        continue
    for part in chain:
        obj = (obj.__dict__.get(part) if isinstance(obj, type) else getattr(obj, part, None))
        prefix.append(part)
        if spawn_stand_in_of(obj) == (module, ".".join(prefix)):
            answered.append([module, line, ".".join(prefix)])
            break
        if obj is None:
            break
with open(out, "w", encoding="utf-8") as fh:  # a file, not stdout: imported modules may rebind sys.stdout
    json.dump({"answered": answered, "unimportable": unimportable}, fh)
"""


def _enclosing_defs(tree: ast.AST, line: int) -> list[str]:
    """The ``def`` / ``class`` names enclosing ``line``, outermost first."""
    chain: list[str] = []
    node = tree
    while True:
        inner = next((child for child in ast.iter_child_nodes(node)
                      if hasattr(child, "lineno") and child.lineno <= line <= (child.end_lineno or child.lineno)), None)
        if inner is None:
            return chain
        if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            chain.append(inner.name)
        node = inner


def spawn_seams(manifest, findings: list[dict], index: dict[str, Path], *,
                table: str = "") -> tuple[list[dict], dict[str, list[str]]]:
    """``findings`` minus the ``subprocess_call`` rows whose enclosing function the phone entry rebinds
    to a stand-in (``agent_runtime.phone.spawn_stand_ins``), and module -> the answered ``line: function``.

    Proven at run time in a child interpreter with the phone's absences in place: every table row
    must resolve to a real function that the entry really rebound, or the probe FAILS (a stale row is
    an error, never a silent skip); a site counts as answered only when a stand-in marked for exactly
    that function encloses it. A kept module that cannot import under the profile's absences is a
    ``closure`` finding naming the error, and the probe goes on to the next module.
    that function encloses it. ``table`` (``module:NAME``) replaces the table, for the gate's tests."""
    import subprocess

    from agent_runtime.install_roots import apply_to_config

    sites = []
    for row in findings:
        if row["kind"] == "subprocess_call":
            tree = _parse(index[row["module"]])
            chain = _enclosing_defs(tree, row["line"]) if tree is not None else []
            if chain:
                sites.append([row["module"], row["line"], chain])
    import tempfile

    with tempfile.TemporaryDirectory(prefix="spawn-seams-") as scratch:
        out = Path(scratch) / "answered.json"
        done = subprocess.run(
            [sys.executable, "-c", _SPAWN_PROBE, str(ROOT), json.dumps(list(manifest.switched_off_modules)),
             json.dumps(apply_to_config(manifest, {})), json.dumps(sites), table, str(out)],
            capture_output=True, text=True, timeout=600, cwd=ROOT, check=False)
        if done.returncode != 0 or not out.is_file():
            raise RuntimeError(f"spawn stand-in probe failed ({done.returncode}): "
                               f"{(done.stderr or done.stdout)[-2000:]}")
        probed = json.loads(out.read_text(encoding="utf-8-sig"))
    answered: dict[str, list[str]] = {}
    hit = set()
    for module, line, function in probed["answered"]:
        hit.add((module, line))
        answered.setdefault(module, []).append(f"{line}: {function}")
    kept = [row for row in findings if (row.get("module"), row.get("line")) not in hit
            or row["kind"] != "subprocess_call"]
    # FH-PHONE-GATE-UNIMPORTABLE-KEPT-MODULE-IS-A-FINDING: a kept module whose import fails under
    # the profile's absences would fail on the device too; it is refused, and the probe goes on.
    kept += [{"kind": "closure", "subject": f"kept module {module} does not import on this profile: {error}",
              "module": module} for module, error in sorted(probed["unimportable"].items())]
    return kept, {m: sorted(v, key=lambda s: int(s.partition(":")[0])) for m, v in sorted(answered.items())}


def _registered_method(tree: ast.AST, line: int) -> str | None:
    """The RPC name of the top-level ``@method("<name>")`` handler enclosing ``line``, else None."""
    for node in getattr(tree, "body", ()):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.lineno <= line <= (node.end_lineno or node.lineno):
            for deco in node.decorator_list:
                if (isinstance(deco, ast.Call) and _dotted(deco.func) == "method" and len(deco.args) == 1
                        and isinstance(deco.args[0], ast.Constant) and isinstance(deco.args[0].value, str)):
                    return deco.args[0].value
    return None


def dropped_method_seams(manifest, findings: list[dict], index: dict[str, Path], *,
                         dropped=None) -> tuple[list[dict], dict[str, list[str]]]:
    """``findings`` minus the ``subprocess_call`` rows inside a gateway handler the phone unregisters
    (``agent_runtime.phone.spawn_stand_ins.PHONE_DROPPED_METHODS``, dropped by ``drop_phone_methods`` on the
    phone's ``agent.provider_sdks: false``), and module -> the answered ``line: method``. A profile that
    keeps its provider SDKs (desktop) drops nothing, so nothing is answered for it."""
    from agent_runtime.install_roots import apply_to_config

    if apply_to_config(manifest, {}).get("agent", {}).get("provider_sdks", True) is not False:
        return findings, {}
    if dropped is None:
        from agent_runtime.phone import PHONE_DROPPED_METHODS as dropped
    kept, answered = [], {}
    for row in findings:
        tree = _parse(index[row["module"]]) if row["kind"] == "subprocess_call" else None
        name = _registered_method(tree, row["line"]) if tree is not None else None
        if name in dropped:
            answered.setdefault(row["module"], []).append(f"{row['line']}: {name}")
            continue
        kept.append(row)
    return kept, answered


def forced_tree_seams(manifest, walk, index: dict[str, Path], answered=()) -> list[str]:
    """The pinned modules (not already ``answered``) that the packager's plan ships in the sibling
    tree: present on the phone, resolvable once the embedded entry mounts the tree, and out of the
    directory scans' reach. Read from the plan (``scripts/bundles/plan.py``), never
    restated here — a module the plan keeps in ``app/``, or a profile without the tree, stays pinned."""
    from scripts.bundles.plan import _with_parents, forced_modules, forced_tree_plan

    loaded = forced_modules(walk, index)
    sibling = forced_tree_plan(manifest, _with_parents(set(walk.kept) | loaded, index), loaded)
    return sorted(m for m in walk.pinned if m not in answered and m in sibling)


def lazy_into_unshipped(walk, index: dict[str, Path]) -> list[dict]:
    """Every lazy, unguarded first-party import in a module the bundle ships whose target it does not
    ship: an ImportError when that line runs on the device. Kept code's lazy edges into switched-off
    modules force their targets in (``scripts/bundles/plan.forced_modules``), so what is left is a lazy
    edge INSIDE a forced module (``hermes_cli.local_runtime.endpoint`` -> ``recovery``, seen on the
    emulator, RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS). Each is judged in the profile
    (``packaging.forced_modules``), put behind its feature's switch or a seam, or counted here."""
    from scripts.bundle_profile_closure import _imports, facade_exports, resolve_owner
    from scripts.bundles.plan import _with_parents, forced_modules

    shipped = _with_parents(set(walk.kept) | forced_modules(walk, index), index)
    facades = facade_exports()
    seen: set[tuple[str, int, str]] = set()
    out: list[dict] = []
    for module in sorted(shipped):
        path = index.get(module)
        if path is None:
            continue
        for dotted, eager, guarded, line in _imports(path, module, path.name == "__init__.py",
                                                    switched_off=getattr(walk, "switched_off", ())):
            owner = resolve_owner(dotted, index, facades)
            # MUTATION: count guarded imports too and test_bundle_profile_gate's lazy-edge case reddens.
            if eager or guarded or owner is None or owner in shipped or (module, line, owner) in seen:
                continue
            seen.add((module, line, owner))
            out.append({"kind": "lazy_unshipped", "subject": f"{module}:{line} -> {owner}", "module": module})
    return out


def judged_distributions(shipped: set[str], kept, target: str | None) -> set[str]:
    """What a target's bundle ships: the closure's distributions, the pinned libraries the kept modules load
    and every pinned wheel's companions (``scripts/bundles/phone_wheels.py``)."""
    return with_companions(set(shipped) | loaded_by(set(kept), target), target) if target else set(shipped)


def gate(profile: str) -> dict:
    """Judge ``profile``: the kept modules once, the shipped distributions per target."""
    from agent_runtime.chat_tools import refuse_unknown_profile_toolsets
    from agent_runtime.install_roots import load_profile

    manifest = load_profile(profile)
    refuse_unknown_profile_toolsets(manifest)
    unknown = sorted(set(manifest.packaging_targets) - set(TARGETS))
    if unknown:
        raise ValueError(f"packaging.targets names no known target: {unknown}")
    with walking_for(manifest.packaging_targets):
        return _profile_report(manifest)


def _profile_report(manifest) -> dict:
    # One walk for the kept modules AND every target's distribution half (the packager's own
    # WalkFacts / GraphFacts): the full closure() report re-walked per target and added the
    # excludable walk and the size facts, which the gate never reads (5m23s cold, 2026-11-16;
    # RT-PHONE-PACKAGER-TESTS-NEVER-RUN-THE-REAL-CLOSURE runs this in a test).
    facts_walk = WalkFacts(manifest, parents=True)
    walk, index = facts_walk.result, facts_walk.index
    seams = placeholder_seams(manifest, walk, index)
    in_tree = forced_tree_seams(manifest, walk, index, seams)
    findings: list[dict] = [{"kind": "pinned", "subject": m, "module": m}
                            for m in sorted(walk.pinned) if m not in seams and m not in in_tree]
    for module in sorted(walk.kept):
        if module.startswith(BROWSER_MODULE_PREFIXES):
            findings.append({"kind": "browser", "subject": module, "module": module})
        findings += module_findings(module, index[module])
    findings, dropped = dropped_method_seams(manifest, findings, index)
    findings, spawned = spawn_seams(manifest, findings, index)
    findings += lazy_into_unshipped(walk, index)
    spawned = {m: sorted({*spawned.get(m, ()), *dropped.get(m, ())}, key=lambda s: int(s.partition(":")[0]))
               for m in sorted({*spawned, *dropped})}
    lock = _lock()
    targets = manifest.packaging_targets or (None,)
    per_target = {}
    for target in targets:
        facts = GraphFacts(facts_walk, TARGETS[target] if target is not None else TARGET_ENV)
        selected, classes, shipped = facts.select()
        # A pinned phone wheel ships its companions, and a pinned library ships with the first-party module
        # that loads it (phone_wheels.loaded_by): the gate judges them as the plan ships them.
        # MUTATION: judge ``shipped`` alone and an unadmitted pinned library ships unjudged
        # (test_phone_wheels: test_the_gate_judges_the_pinned_library_its_kept_module_loads).
        shipped = judged_distributions(shipped, walk.kept, target)
        per_target[target or "win_amd64"] = {
            "shipped": sorted(shipped),
            "findings": distribution_findings(shipped, lock, manifest.admitted_native, target,
                                              manifest.packaging_pure_wheels)
            + [{"kind": "closure", "subject": reason}
               for reason in closure_refusals(facts.refusal_facts(selected, shipped))],
            "reached_via": {d: row["via"] for d, row in sorted(classes.items())},
            "pinned_switched_off_modules": sorted(walk.pinned),
            "unguarded_switched_off_imports": sorted(walk.unguarded_into_pruned,
                                                     key=lambda r: (r["target"], r["module"], r["line"])),
        }
    # The plan read this interpreter's metadata: a distribution there that lags uv.lock followed its OLD
    # requirements, so the per-target findings above blame the closure for the stale site
    # (RT-PHONE-BUILD-STALE-SEED-BLAMES-AN-EXTRA: croniter 6.0.0 read as needing pytz, "not in uv.lock").
    findings += [{"kind": "page_alignment", "subject": line} for line in alignment_problems()]
    shipped_anywhere = {name for row in per_target.values() for name in row["shipped"]}
    findings += [{"kind": "stale_site", "subject": line, "detail": "sync this environment from uv.lock"}
                 for line in stale_against_lock(md.distributions(), shipped_anywhere)]
    refused = findings + [dict(f, target=t) for t, row in per_target.items() for f in row["findings"]]
    return {"profile": manifest.profile, "targets": list(per_target), "kept_modules": len(walk.kept), "kept": sorted(walk.kept),
            "placeholder_seams": seams, "forced_tree_seams": in_tree, "spawn_seams": spawned, "module_findings": findings, "targets_detail": per_target, "refusals": refused,
            "passed": not refused}


def summary(result: dict) -> dict[str, list[str]]:
    """kind -> sorted distinct subjects (a subject refused on every target is listed once)."""
    out: dict[str, set[str]] = {}
    for row in result["refusals"]:
        out.setdefault(row["kind"], set()).add(row["subject"])
    return {kind: sorted(subjects) for kind, subjects in sorted(out.items())}


def render_markdown(result: dict) -> str:
    rows = summary(result)
    lines = [f"Profile `{result['profile']}`, targets {', '.join(result['targets'])}; "
             f"{result['kept_modules']} first-party modules kept. "
             f"Verdict: **{'PASS' if result['passed'] else 'REFUSED'}** "
             f"({len(result['refusals'])} findings).", "",
             "| kind | distinct subjects | subjects |", "|---|---:|---|"]
    for kind, subjects in rows.items():
        if kind == "subprocess_call":
            modules = sorted({r["module"] for r in result["module_findings"] if r["kind"] == kind})
            lines.append(f"| {kind} | {len(modules)} modules | "
                         f"{', '.join(f'`{m}`' for m in modules)} |")
        else:
            lines.append(f"| {kind} | {len(subjects)} | {', '.join(f'`{s}`' for s in subjects)} |")
    lines += ["", "How each shipped distribution is first reached (first target):", "",
              "| distribution | via |", "|---|---|"]
    first = next(iter(result["targets_detail"].values()), {})
    flagged = {r["subject"] for r in result["refusals"]}
    for dist, via in sorted(first.get("reached_via", {}).items()):
        if dist in flagged:
            lines.append(f"| {dist} | `{' → '.join(via)}` |")
    seams = result.get("placeholder_seams") or {}
    if seams:
        lines += ["", "Switched-off modules kept code imports at module level that the loop's placeholders "
                  "(`agent_runtime/chat_tools/loop_tool_lifecycles.py`) answer — proven at run time, not pinned: "
                  + "; ".join(f"`{m}` ({', '.join(f'`{n}`' for n in names)})" for m, names in seams.items()) + "."]
    in_tree = result.get("forced_tree_seams") or []
    if in_tree:
        lines += ["", "Switched-off modules kept code imports at module level that the packager's plan ships in the "
                  "sibling tree (`phone_forced/`, mounted by the embedded entry; "
                  "`agent_runtime/install_roots/bundle_profiles/forced_tree.py`) — present, out of the directory scans' reach, "
                  "not pinned: " + ", ".join(f"`{m}`" for m in in_tree) + "."]
    lazy = first.get("unguarded_switched_off_imports", [])
    lines += ["", f"Lazy, unguarded imports into switched-off modules (an ImportError if the line runs "
              f"on a phone; each must sit behind its feature's own switch or a seam): {len(lazy)} sites, "
              f"into {len({r['target'] for r in lazy})} modules."]
    return "\n".join(lines) + "\n"


#: The CPython the bundle ships (PM's pin, copied for the installer). The gate's count depends on the
#: interpreter it runs under — the AST it parses with, the stdlib it resolves, the child probes it
#: spawns — so one run is comparable with another only under the same one: this one's major.minor.
INTERPRETER_LOCK = ROOT / "agent_runtime" / "install_roots" / "bundle_profiles" / "interpreters.lock.json"


def pinned_interpreter() -> tuple[str, tuple[int, int]]:
    """``(full pin, (major, minor))`` from :data:`INTERPRETER_LOCK`, e.g. ``("3.14.7+20260901", (3, 14))``."""
    version = json.loads(INTERPRETER_LOCK.read_text(encoding="utf-8-sig"))["version"]
    major, minor = version.split("+")[0].split(".")[:2]
    return version, (int(major), int(minor))


def _same_file(a: str | Path, b: str | Path) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve() or Path(a).samefile(b)
    except OSError:
        return False


def interpreter_refusal(explicit: str | None, *, executable: str | None = None,
                        implementation: str | None = None, version: tuple[int, int] | None = None) -> str | None:
    """Why the gate must not run under this interpreter, or ``None``: it runs under the bundle's pinned
    CPython (major.minor of :data:`INTERPRETER_LOCK`), or under the interpreter ``--interpreter`` names."""
    executable = executable or sys.executable
    implementation = implementation or sys.implementation.name
    version = version or tuple(sys.version_info[:2])
    if explicit is not None:
        if _same_file(explicit, executable):
            return None
        return f"--interpreter names {explicit}, but the gate is running under {executable}"
    pin, want = pinned_interpreter()
    if implementation == "cpython" and version == want:
        return None
    return (f"the gate runs under the bundle's pinned CPython {want[0]}.{want[1]} ({pin}, "
            f"{INTERPRETER_LOCK.relative_to(ROOT).as_posix()}) so counts compare like with like; this is "
            f"{implementation} {version[0]}.{version[1]} at {executable}. Run it with a {want[0]}.{want[1]} "
            f"interpreter that has the dev dependencies, or name this one with --interpreter to override")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="bundled-phone")
    parser.add_argument("--json", type=Path, help="write the full result here")
    parser.add_argument("--markdown", type=Path, help="write the report table here")
    parser.add_argument("--interpreter", help="run under this interpreter although it is not the pinned CPython "
                        "(it must be the one running the gate; the count is then not comparable with pinned runs)")
    args = parser.parse_args(argv)
    print(f"interpreter: {sys.executable} ({sys.implementation.name} {sys.version.split()[0]})"
          + (" — explicit --interpreter override" if args.interpreter else ""), flush=True)
    refusal = interpreter_refusal(args.interpreter)
    if refusal:
        print(f"GATE NOT RUN: {refusal}", file=sys.stderr)
        return 2
    result = gate(args.profile)
    if args.json:
        args.json.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8", newline="")
    if args.markdown:
        args.markdown.write_text(render_markdown(result), encoding="utf-8", newline="")
    for kind, subjects in summary(result).items():
        print(f"REFUSED {kind}: {len(subjects)} — {', '.join(subjects[:12])}{' …' if len(subjects) > 12 else ''}")
    print("PASS" if result["passed"] else f"REFUSED ({len(result['refusals'])} findings)")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
