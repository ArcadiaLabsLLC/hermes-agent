"""The bundle closure's shipping rules: extras ship only when the profile names them, and a base
distribution may be omitted only when every import site of it tolerates its absence.

Killing mutations (applied, red recorded, reverted — see the commit message):

* ``classify`` ships every extra (``set(homes) & set(selected)`` -> ``homes``)
  -> ``test_an_extra_ships_only_when_the_profile_names_it`` red.
* ``_guarded_ids`` returns an empty set (no import is ever guarded)
  -> ``test_omitting_a_distribution_needs_every_import_site_guarded`` red (its positive control).
* ``_catches_import_error`` returns True for any handler
  -> ``test_omitting_a_distribution_needs_every_import_site_guarded`` red (a ``ValueError`` guard passes).
* ``_guarded_ids`` drops its ``TYPE_CHECKING`` arm
  -> ``test_an_import_under_type_checking_is_an_annotation_not_a_load`` red.
* ``_is_type_checking`` answers True for any test
  -> the same test red (its ``if DEBUG:`` positive control).
* the stand-in probe's ``answers`` returns True for any name
  -> ``test_an_omitted_distributions_stand_in_answers_only_the_names_it_binds`` red.
* ``"tools.connectors"`` dropped from ``FACADE_TABLES``
  -> ``test_every_facade_is_read_from_its_own_table`` and
  ``test_every_computed_import_facade_is_read_or_named_with_a_reason`` red.
* ``Walk`` drops ``scanned_modules`` from its dynamic edges
  -> ``test_a_scanned_facade_keeps_every_public_module_its_scan_imports`` red.
"""

from __future__ import annotations

import textwrap
import types

from scripts.bundle_profile_closure import (
    Graph,
    Walk,
    classify,
    module_index,
    omitted_import_sites,
    refusals,
    requested_extras,
    shipped_distributions,
    stand_in_answered,
)


def test_an_extra_ships_only_when_the_profile_names_it():
    base, extras = {"httpx"}, {"bedrock": {"boto3", "botocore"}, "anthropic": {"anthropic"}}
    direct = {"httpx": ["a"], "botocore": ["b"], "anthropic": ["c"], "pip": ["d"], "pillow-heif": ["e"]}

    rows = classify(direct, base, extras, selected=("anthropic",), omitted={"pillow-heif"})

    assert {d: r["status"] for d, r in rows.items()} == {
        "httpx": "ship", "anthropic": "ship", "botocore": "optional", "pip": "ship-undeclared",
        "pillow-heif": "omitted"}
    assert rows["botocore"]["extras"] == ["bedrock"]
    # Positive control: name the extra and the same distribution ships.
    assert classify(direct, base, extras, selected=("anthropic", "bedrock"), omitted=set())["botocore"]["status"] \
        == "ship"


def _tree(tmp_path, **modules):
    root = tmp_path / "pkg"
    root.mkdir(parents=True)
    (root / "__init__.py").write_text("", encoding="utf-8")
    for name, body in modules.items():
        (root / f"{name}.py").write_text(textwrap.dedent(body), encoding="utf-8")
    return module_index(tmp_path)


def _unguarded(tmp_path, **modules):
    index = _tree(tmp_path, **modules)
    walk = Walk(("pkg",), (), index, {"pkg"})
    manifest = types.SimpleNamespace(omitted_distributions=(
        {"distribution": "heavy", "imports": ("heavy",), "degrades": "x"},))
    sites = omitted_import_sites(manifest, walk)
    result = {"omitted_unguarded_import_sites": {d: [s for s in ss if not s["guarded"]] for d, ss in sites.items()},
              "omitted_but_required": [], "unknown_extras": []}
    return sites["heavy"], refusals(result)


def test_omitting_a_distribution_needs_every_import_site_guarded(tmp_path):
    guarded = """
        from contextlib import suppress

        def a():
            try:
                import heavy
            except ImportError:
                return None

        def b():
            with suppress(Exception):
                import heavy.sub
    """
    sites, problems = _unguarded(tmp_path / "ok", guarded=guarded)
    assert len(sites) == 2 and problems == []  # positive control: both sites seen, both guarded

    wrong_guard = """
        def c():
            try:
                import heavy
            except ValueError:
                return None
    """
    sites, problems = _unguarded(tmp_path / "bad", guarded=guarded, wrong=wrong_guard)
    assert len(sites) == 3
    assert len(problems) == 1 and "pkg.wrong" in problems[0]


def test_an_import_under_type_checking_is_an_annotation_not_a_load(tmp_path):
    annotated = """
        import typing
        from typing import TYPE_CHECKING

        if TYPE_CHECKING:
            import heavy

        if typing.TYPE_CHECKING:
            from heavy import thing
    """
    sites, problems = _unguarded(tmp_path / "ok", annotated=annotated)
    assert sites and all(site["guarded"] for site in sites) and problems == []

    runs = """
        DEBUG = False

        if DEBUG:
            import heavy
    """
    sites, problems = _unguarded(tmp_path / "bad", runs=runs)
    assert len(sites) == 1 and len(problems) == 1  # positive control: any other ``if`` is a load


def test_a_target_excluded_or_guard_only_distribution_is_optional_not_undeclared():
    """``ptyprocess; sys_platform != 'win32'`` on Windows, and ``distlib`` behind try/except ImportError."""
    direct = {"ptyprocess": ["a"], "distlib": ["b"], "mystery": ["c"]}
    rows = classify(direct, set(), {}, selected=(), omitted=set(),
                    not_for_target={"ptyprocess"}, guarded_only={"distlib"})
    assert {d: r["status"] for d, r in rows.items()} == {
        "ptyprocess": "optional", "distlib": "optional", "mystery": "ship-undeclared"}
    # Positive control: without the two facts the same inputs ship undeclared.
    assert {r["status"] for r in classify(direct, set(), {}, selected=(), omitted=set()).values()} \
        == {"ship-undeclared"}


def test_a_requested_extra_of_a_base_declaration_ships_its_requirements():
    """``httpx[socks]``: ``socksio`` is loaded only for a SOCKS proxy, so no static import reaches it."""
    assert requested_extras()["httpx"] == {"socks"}
    lock = {"fakehttpx": {"dependencies": [{"name": "anyio"}],
                          "optional-dependencies": {"socks": [{"name": "fakesocksio"}]}}}
    assert "fakesocksio" in Graph(lock, {"fakehttpx": {"socks"}}).closure({"fakehttpx"})
    # Positive control: the same lock without the requested extra leaves it out.
    assert "fakesocksio" not in Graph(lock).closure({"fakehttpx"})
    # The installed-metadata path (the packager reads the pool's dist-info): the same rule.
    graph = Graph({}, {"httpx": {"socks"}})
    if "httpx" in graph.installed:
        assert "socksio" in graph.requires("httpx")
        assert "socksio" not in Graph({}).requires("httpx")


class _Graph:
    def __init__(self, requires):
        self._requires = requires

    def closure(self, roots):
        found, stack = set(), list(roots)
        while stack:
            name = stack.pop()
            if name not in found:
                found.add(name)
                stack.extend(self._requires.get(name, ()))
        return found


def test_a_dynamically_reached_base_distribution_ships():
    """``tzdata``: stdlib ``zoneinfo`` loads it, so the walk never reaches it."""
    classes = {"httpx": {"status": "ship"}, "botocore": {"status": "optional"}}
    graph = _Graph({"httpx": ["anyio"]})
    assert shipped_distributions(graph, classes, {"tzdata"}, {"httpx", "tzdata"}) == {"httpx", "anyio", "tzdata"}
    # Positive control: undeclared as a dynamic distribution, it does not ship.
    assert "tzdata" not in shipped_distributions(graph, classes, set(), {"httpx", "tzdata"})
    # A name that is not a base dependency never ships through this door, and is refused.
    assert "left-pad" not in shipped_distributions(graph, classes, {"left-pad"}, {"httpx"})
    result = {"omitted_unguarded_import_sites": {}, "omitted_but_required": [], "unknown_extras": [],
              "dynamic_not_base": ["left-pad"]}
    assert refusals(result) == ["packaging.dynamic_distributions names no base dependency: left-pad"]


def test_the_bundled_desktop_profile_ships_tzdata():
    from agent_runtime.install_roots import load_profile

    assert "tzdata" in load_profile("bundled-desktop", validate=False).dynamic_distributions


def test_a_placeholder_requirement_is_never_followed_or_shipped():
    """A declared placeholder (once ``av`` under ``faster-whisper``) is never followed or shipped."""
    lock = {"fw": {"dependencies": [{"name": "fakeav"}, {"name": "numpy"}]}}
    assert Graph(lock, placeholders={"fakeav"}).closure({"fw"}) == {"fw", "numpy"}
    # Positive control: without the declaration the requirement ships.
    assert "fakeav" in Graph(lock).closure({"fw"})
    result = {"omitted_unguarded_import_sites": {}, "omitted_but_required": [], "unknown_extras": [],
              "placeholder_imported": ["fakeav"], "placeholder_is_base": ["httpx"]}
    assert refusals(result) == ["placeholder distribution fakeav is imported by kept first-party code",
                                "placeholder distribution httpx is a base dependency"]


def test_the_bundled_desktop_profile_stands_no_placeholder_in_since_faster_whisper_left():
    from agent_runtime.install_roots import load_profile

    """PyAV's placeholder existed for faster-whisper, which the speech pack no longer ships (Whisper
    runs on onnx-asr). Mutation: restore the ``av`` entry -> red."""
    assert load_profile("bundled-desktop", validate=False).placeholder_distributions == {}


def test_the_declared_dynamic_imports_are_the_registries_own_tables():
    """``DYNAMIC_IMPORTS`` is a copy of three tables the AST walk cannot read; it is held to the
    tables themselves, asked at run time, in both directions."""
    from agent import transports
    from agent.secret_sources import registry as secret_registry
    from hermes_cli import plugins as plugin_context
    from scripts.bundles.closure_tables import DYNAMIC_IMPORTS

    registrars = plugin_context._SCOPED_PROVIDER_REGISTRARS
    assert set(DYNAMIC_IMPORTS["hermes_cli.plugins"]) == (
        {row[2] for row in registrars} | {row[3].partition(":")[0] for row in registrars})
    assert set(DYNAMIC_IMPORTS["agent.secret_sources.registry"]) == {row[0] for row in secret_registry._BUILTIN_SOURCES}
    assert set(DYNAMIC_IMPORTS["agent.transports"]) == {
        f"agent.transports.{name}" for name in transports._TRANSPORT_MODULES}
    assert set(DYNAMIC_IMPORTS) == {"hermes_cli.plugins", "agent.secret_sources.registry", "agent.transports"}


def test_every_facade_is_read_from_its_own_table():
    """Held at run time: the walk follows exactly the names each facade's ``__getattr__`` resolves,
    and each name to a module that exists (RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS:
    only ``pm`` was read, and the phone left out ``tools.connectors.dispatch``)."""
    import pm
    import tools.connectors
    from scripts.bundle_profile_closure import facade_exports
    from scripts.bundles.closure_tables import FACADE_TABLES

    facades = facade_exports()
    index = module_index()
    assert set(FACADE_TABLES) < set(facades)
    # a lazy door read off its ``__getattr__``, never listed: ten left out of a hand list shipped a phone
    # with no ``agent_runtime.runtime_config.schema``
    assert facades["agent_runtime.runtime_config"]["AgentRuntimeConfig"] == "agent_runtime.runtime_config.schema"
    assert facades["pm"] == pm._HOME
    assert set(facades["tools.connectors"]) == set(tools.connectors._LAZY_EXPORTS)
    assert facades["tools.connectors"]["dispatch_connector_call"] == "tools.connectors.dispatch"
    assert facades["gateway"]["SessionStore"] == "gateway.session"  # a relative value
    assert facades["hermes_cli.local_runtime"]["resolve_llamacpp_endpoint"] == "hermes_cli.local_runtime.endpoint"
    assert facades["agent_runtime.serve.socket.serve_socket"]["ServeSocketClient"] == "agent_runtime.serve.socket.serve_socket.client"
    assert facades["agent_runtime.plugin_doors.harness"]["rewrite_request_safety_sentence"] == "agent_runtime.turn_context.prompt_guidance"
    unknown = {(f, name, m) for f, table in facades.items() for name, m in table.items() if m not in index}
    assert unknown == set()


def _computed_import_getattr(tree) -> bool:
    """A module-level ``__getattr__`` that imports a module whose name is computed (a facade table),
    or one bound from ``lazy_door``. A function body's literal import the walk already follows."""
    import ast

    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "__getattr__" for t in node.targets):
            return True
        if isinstance(node, ast.FunctionDef) and node.name == "__getattr__":
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and call.args and not isinstance(call.args[0], ast.Constant):
                    name = getattr(call.func, "attr", None) or getattr(call.func, "id", None)
                    if name in {"import_module", "__import__"}:
                        return True
    return False


def test_every_computed_import_facade_is_read_or_named_with_a_reason():
    """A negative source walk (over-approximating is the safe side): a new PEP 562 facade the walk does
    not read reds here until it is read (a ``lazy_door`` one by itself, any other added to ``FACADE_TABLES``)
    or named in ``FACADES_NOT_READ`` with why."""
    import ast

    from scripts.bundle_profile_closure import facade_exports
    from scripts.bundles.closure_tables import FACADES_NOT_READ, SCANNED_FACADES

    found = set()
    for module, path in module_index().items():
        if module.startswith("tests."):
            continue
        try:
            text = path.read_text(encoding="utf-8")
            # Only a module naming ``__getattr__`` can define one: parsing the other ~5,000 took the test past
            # its per-test timeout on a loaded box (25 s alone, 2026-12-03).
            tree = ast.parse(text) if "__getattr__" in text else None
        except (SyntaxError, UnicodeDecodeError):
            continue
        if tree is not None and _computed_import_getattr(tree):
            found.add(module)
    assert found - set(facade_exports()) - set(FACADES_NOT_READ) - SCANNED_FACADES == set()
    assert "tools.connectors" in found and "pm" in found  # positive control: the walk sees the known facades


def test_a_name_imported_through_a_facade_reaches_its_defining_module(tmp_path, monkeypatch):
    """Runtime-queue row (w5-rt): switching ``pm.extras`` off passed the gate while every
    ``from pm import install_hint`` then failed on the phone. A facade name now walks to the
    module that defines it, so an eager import of it pins the switched-off module."""
    import scripts.bundle_profile_closure as closure

    files = {"fac/__init__.py": "", "fac/extras.py": "", "fac/heavy.py": "",
             "user.py": "from fac import hint\n"}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    index = module_index(tmp_path)
    tops = {"fac", "user"}
    monkeypatch.setattr(closure, "facade_exports", lambda: {"fac": {"hint": "fac.extras", "big": "fac.heavy"}})
    walk = Walk(("user",), ("fac.extras", "fac.heavy"), index, tops)
    assert walk.pinned == {"fac.extras"}  # the name's own module, and not the facade's others
    monkeypatch.setattr(closure, "facade_exports", dict)  # positive control: the old blind spot
    assert Walk(("user",), ("fac.extras", "fac.heavy"), index, tops).pinned == set()


def test_a_scanned_facade_keeps_every_public_module_its_scan_imports(tmp_path, monkeypatch):
    """Upstream v0.23.6's ``persistence.sqlite`` registers its repositories only in the directory scan its
    ``__getattr__`` runs; a phone wheel staged from the static closure left them out and every turn failed
    on ``'SQLiteStore' object has no attribute 'sessions'``. The walk keeps every public module under a
    scanned facade (lazily: a switched-off one is recorded like any lazy import into one), never a private one."""
    import scripts.bundle_profile_closure as closure

    files = {"fac/__init__.py": "", "fac/_backend.py": "", "fac/repo/__init__.py": "", "fac/repo/sessions.py": "",
             "fac/repo/_store/core.py": "", "fac/off.py": "", "user.py": "import fac\n"}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    index = module_index(tmp_path)
    monkeypatch.setattr(closure, "SCANNED_FACADES", frozenset({"fac"}))
    walk = Walk(("user",), ("fac.off",), index, {"fac", "user"}, parents=True)
    assert {"fac.repo.sessions", "fac.repo"} <= walk.kept
    assert not {"fac._backend", "fac.repo._store.core"} & walk.kept
    assert walk.unguarded_into_pruned == [{"module": "fac", "line": 0, "target": "fac.off"}]
    monkeypatch.setattr(closure, "SCANNED_FACADES", frozenset())  # positive control: the scan unread
    assert Walk(("user",), ("fac.off",), index, {"fac", "user"}, parents=True).kept == {"user", "fac"}


def test_persistence_sqlite_is_the_scanned_facade():
    from scripts.bundle_profile_closure import scanned_modules
    from scripts.bundles.closure_tables import SCANNED_FACADES

    assert SCANNED_FACADES == {"persistence.sqlite"}
    found = scanned_modules("persistence.sqlite", module_index())
    assert "persistence.sqlite.conversation.sessions" in found
    assert not [m for m in found if "._" in m]


def test_a_kept_registry_keeps_what_it_imports_by_name(tmp_path, monkeypatch):
    import scripts.bundle_profile_closure as closure

    for rel, text in {"reg.py": "TABLE = ('impl',)\n", "impl.py": "", "off/__init__.py": "", "other.py": ""}.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    index = module_index(tmp_path)
    monkeypatch.setattr(closure, "DYNAMIC_IMPORTS", {"reg": ("impl", "off")})
    walk = Walk(("reg",), ("off",), index, {"reg", "impl", "off", "other"})
    assert walk.kept == {"reg", "impl"}
    assert walk.unguarded_into_pruned == [{"module": "reg", "line": 0, "target": "off"}]
    monkeypatch.setattr(closure, "DYNAMIC_IMPORTS", {})  # positive control: undeclared, unreached
    assert Walk(("reg",), ("off",), index, {"reg", "impl", "off", "other"}).kept == {"reg"}


def test_a_nested_web_package_is_indexed_and_the_top_level_frontend_is_not(tmp_path):
    for rel in ("plugins/web/provider.py", "web/build.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("", encoding="utf-8")
    index = module_index(tmp_path)
    assert "plugins.web.provider" in index
    assert "web.build" not in index


def test_an_omitted_distributions_stand_in_answers_only_the_names_it_binds(tmp_path):
    """The phone's ``openai`` shim answers upstream's unguarded ``from openai import OpenAI`` at run
    time (a child interpreter with ``openai`` unfindable); a name it does not bind stays refused, and
    the same site with no ``stand_in`` on the row is refused (positive control for the refusal)."""
    index = _tree(tmp_path, use="""
        from openai import OpenAI
        from openai.types.chat.chat_completion_message_tool_call import Function

        def later():
            from openai import NotBoundByTheShim
    """)
    walk = Walk(("pkg",), (), index, {"pkg"})
    row = {"distribution": "openai", "imports": ("openai",), "degrades": "x"}

    def judged(row):
        manifest = types.SimpleNamespace(omitted_distributions=(row,))
        sites = {d: [s for s in ss if not s["guarded"]] for d, ss in omitted_import_sites(manifest, walk).items()}
        answered = stand_in_answered(manifest, sites)
        left = {d: [s for s in ss if s["dotted"] not in answered.get(d, ())] for d, ss in sites.items()}
        return sorted(s["dotted"] for s in left["openai"])

    assert "openai.OpenAI" in judged(row)  # no stand-in: every unguarded site is refused
    assert judged({**row, "stand_in": "agent_runtime.phone.provider_sdk_shim"}) == ["openai.NotBoundByTheShim"]


def test_a_handler_the_harness_parser_binds_by_name_is_an_import(tmp_path):
    """``hermes harness`` binds its handlers through ``lazy_module("…")`` (w3-perf), so
    the parser no longer imports them; the walk must still reach them, or a bundle
    could omit a distribution only a handler needs."""
    from scripts.bundle_profile_closure import _imports

    path = tmp_path / "wiring.py"
    path.write_text(
        'doctor = lazy_module("pkg.doctor_commands")\n'
        'other = lazy_widget("pkg.not_an_import")\n',  # positive control: another call is not an import
        encoding="utf-8",
    )
    reached = {(dotted, eager) for dotted, eager, _guarded, _line in _imports(path, "pkg.wiring", False)}
    assert reached == {("pkg.doctor_commands", False)}


def test_a_builtin_dunder_import_with_a_literal_name_is_an_import(tmp_path):
    """The ``# fork seam`` lines in upstream files spell
    ``__import__("hermes_cli.fork_install", fromlist=["is_read_only_invocation"])``
    (RT-SESSIONS-EXPORT-HOME-WRITES); a walk blind to it left the module out of the phone wheel and
    every ``save_env_value`` raised ModuleNotFoundError (RT-WINDOWS-BASELINE-REGRESSIONS). A literal
    ``fromlist`` name is a ``from pkg import name``, so a facade's table resolves it to its module.

    Killing mutation: drop the ``_literal_fromlist`` loop in ``_parse_imports`` -> the door name's row
    ``pkg.door.is_read_only`` is missing, red."""
    from scripts.bundle_profile_closure import _imports

    path = tmp_path / "config.py"
    path.write_text(
        'def ensure():\n'
        '    if __import__("pkg.read_only").is_read_only():\n'
        '        return\n'
        'other = __widget__("pkg.not_an_import")\n'  # positive control: another dunder call is not an import
        'def door():\n'
        '    return __import__("pkg.door", fromlist=["is_read_only"]).is_read_only()\n',
        encoding="utf-8",
    )
    reached = {(dotted, eager) for dotted, eager, _guarded, _line in _imports(path, "pkg.config", False)}
    assert reached == {("pkg.read_only", False), ("pkg.door", False), ("pkg.door.is_read_only", False)}


def test_planning_the_core_and_every_pack_over_two_site_sets_is_one_walk_and_one_parse_per_file(tmp_path):
    """Lane h-bundle-speed (2026-10-16): the packager plans the core and every engine pack with
    ``plan_jobs`` — ONE walk and one parse per file however many selections and site sets it
    answers (the build used to walk the tree 22 times, ~3 min each on a busy box). Positive control:
    the selections really differ — ``boto3`` ships only in the ``bedrock`` selection — so the single
    walk is not answering one selection for all of them.

    Killing mutation: build ``WalkFacts`` inside ``plan_jobs``' job loop (a walk per site set, the
    old per-call recompute) -> ``walks`` is 2, red."""
    from types import SimpleNamespace

    import scripts.bundle_profile_closure as closure_script

    (tmp_path / "keep.py").write_text("import httpx\n\ndef f():\n    import boto3\n", encoding="utf-8")
    (tmp_path / "helper.py").write_text("import keep\n", encoding="utf-8")
    index = module_index(tmp_path)
    manifest = SimpleNamespace(profile="t", packaging_roots=("keep", "helper"), packaging_plugins=(),
                               switched_off_modules=(), placeholder_distributions={}, omitted_distributions=(),
                               dynamic_distributions={}, packaging_extras=())
    jobs = [{"sites": [], "selections": {"": [], "bedrock": ["bedrock"], "vertex": ["vertex"]}},
            {"sites": [], "selections": {"": [], "bedrock": ["bedrock"]}}]
    import sys

    import packaging.markers  # loaded before the venv leaves sys.path
    import packaging.requirements

    # No installed metadata at all: every fact comes from uv.lock, so the answer cannot depend on
    # what the test interpreter happens to have installed (or on a broken dist-info in it).
    bare = [p for p in sys.path if "site-packages" not in p.lower()]
    before = dict(closure_script.COUNTS)
    out = closure_script.plan_jobs(manifest, jobs, closure_script.TARGET_ENV, index=index, base_path=bare)
    assert closure_script.COUNTS["walks"] - before["walks"] == 1
    assert closure_script.COUNTS["parses"] - before["parses"] == 2  # keep.py and helper.py, once each
    core, bedrock = set(out[0][""]["needed"]), set(out[0]["bedrock"]["needed"])
    assert "httpx" in core and "boto3" not in core and "boto3" in bedrock  # positive control
    assert out[1] == {key: out[0][key] for key in ("", "bedrock")}  # same metadata, same answers


def test_a_file_rewritten_between_walks_is_parsed_again(tmp_path):
    """The parse cache keys on the file's size and mtime: a test (or a tool) that edits a module
    between two walks in one process sees the edit. Positive control: an unchanged file is not
    re-parsed."""
    import os

    import scripts.bundle_profile_closure as closure_script

    path = tmp_path / "mod.py"
    path.write_text("import alpha\n", encoding="utf-8")
    first = {row[0] for row in closure_script._imports(path, "mod", False)}
    parses = closure_script.COUNTS["parses"]
    assert {row[0] for row in closure_script._imports(path, "mod", False)} == first
    assert closure_script.COUNTS["parses"] == parses  # positive control: served from the cache
    path.write_text("import beta_gamma\n", encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert {row[0] for row in closure_script._imports(path, "mod", False)} == {"beta_gamma"}


def _dist(site, name: str, files: list[str], requires: tuple[str, ...] = ()) -> None:
    """An installed distribution ``name`` in ``site``: its files and a dist-info listing them."""
    for file in files:
        (site / file).parent.mkdir(parents=True, exist_ok=True)
        (site / file).write_text("", encoding="utf-8")
    info = site / f"{name.replace('-', '_')}-1.0.dist-info"
    info.mkdir()
    meta = [f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0"] + [f"Requires-Dist: {r}" for r in requires]
    (info / "METADATA").write_text("\n".join(meta) + "\n", encoding="utf-8")
    (info / "RECORD").write_text("".join(f"{f},,\n" for f in files), encoding="utf-8")


def test_a_namespace_top_two_distributions_share_resolves_by_its_dotted_import(tmp_path):
    """Lane h-packs (2026-10-16): ``import azure.identity`` reached ``packages_distributions()["azure"][0]``
    — azure-core — so the provider-azure-identity pack shipped azure-core alone. Two distributions
    share the namespace top ``nsx`` here; the site that imports ``nsx.ident`` must ship
    ``nsx-ident`` (and its requirement ``nsx-core``). Positive control: the site that imports
    ``nsx.core`` alone ships ``nsx-core`` alone.

    Killing mutation: ``dist_for_import`` returns ``self.dist_for_top(top)`` first (the old
    first-entry answer) -> ``nsx-ident`` missing from the plan, red."""
    from types import SimpleNamespace

    import scripts.bundle_profile_closure as closure_script

    site = tmp_path / "site"
    _dist(site, "nsx-core", ["nsx/core/__init__.py"])
    _dist(site, "nsx-ident", ["nsx/ident/__init__.py"], requires=("nsx-core",))
    code = tmp_path / "code"
    code.mkdir()
    (code / "uses_ident.py").write_text("def f():\n    import nsx.ident\n", encoding="utf-8")
    (code / "uses_core.py").write_text("def f():\n    import nsx.core\n", encoding="utf-8")
    index = module_index(code)
    import sys

    import packaging.markers  # loaded before the venv leaves sys.path
    import packaging.requirements

    bare = [p for p in sys.path if "site-packages" not in p.lower()]

    def plan(root: str) -> set[str]:
        manifest = SimpleNamespace(profile="t", packaging_roots=(root,), packaging_plugins=(),
                                   switched_off_modules=(), placeholder_distributions={},
                                   omitted_distributions=(), dynamic_distributions={}, packaging_extras=())
        out = closure_script.plan_jobs(manifest, [{"sites": [str(site)], "selections": {"": []}}],
                                       closure_script.TARGET_ENV, index=index, base_path=bare)
        return {d for d in out[0][""]["needed"] if d.startswith("nsx")}

    assert plan("uses_ident") == {"nsx-ident", "nsx-core"}
    assert plan("uses_core") == {"nsx-core"}  # positive control


def test_a_graph_reads_each_distributions_requirements_once_across_walks(monkeypatch):
    """FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS: the provider-pack check walks one graph four
    times; re-reading every distribution's requirements per walk made it a CPU-bound test that
    ran past the 30 s timeout on a starved core. Each name is read once per graph, the RECORD
    scan (``packages_distributions``) waits for its first use, and uv.lock is parsed once per
    file version."""
    import importlib.metadata as md

    from scripts import bundle_profile_closure as closure_script

    lock = {"fakeroot": {"dependencies": [{"name": "fakeleaf"}]}, "fakeleaf": {}}
    graph = Graph(lock)
    reads = []
    real = Graph._requires
    monkeypatch.setattr(Graph, "_requires", lambda self, name: reads.append(name) or real(self, name))
    first = graph.closure({"fakeroot"})
    assert graph.closure({"fakeroot"}) == first == {"fakeroot", "fakeleaf"}
    assert sorted(reads) == ["fakeleaf", "fakeroot"]
    graph.requires("fakeroot").append("mutated")  # a caller's list is its own
    assert graph.requires("fakeroot") == ["fakeleaf"]

    scans = []
    monkeypatch.setattr(md, "packages_distributions", lambda: scans.append(1) or {"fakeleaf": ["fakeleaf"]})
    lazy = Graph(lock)
    lazy.closure({"fakeroot"})
    assert scans == []
    assert lazy.dist_for_top("fakeleaf") == "fakeleaf" and scans == [1]

    import tomllib

    parses = []
    real_loads = tomllib.loads
    monkeypatch.setattr(tomllib, "loads", lambda text: parses.append(1) or real_loads(text))
    closure_script._parsed_lock.cache_clear()
    one, two = closure_script._lock(), closure_script._lock()
    assert one == two and one is not two
    assert parses == [1]
