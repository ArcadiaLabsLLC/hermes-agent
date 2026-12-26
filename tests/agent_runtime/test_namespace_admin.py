"""``hermes namespace list | seed | reset | delete`` (row RT-NAMESPACE-CLI). Temp roots only."""

from __future__ import annotations

from functools import partial

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.namespace_admin import namespace_admin as admin
from agent_runtime import agents
from agent_runtime.namespace_admin import namespace_seed as seeding
from agent_runtime.namespace_admin.namespace_seed import SeedReaders
from agent_runtime.vocabulary import try_lock_exclusive, unlock
from agent_runtime.serve import register_serve_instance
from agent_runtime.serve import socket_lock_path
from agent_runtime.install_roots import namespace_layout as ns
from agent_runtime.install_roots import ensure_manifest
from hermes_cli.namespace_cmd import serve_evidence

SERVE = serve_evidence()  # the desktop CLI's serve marks (socket lock and registry)
READERS = SeedReaders(placed_instance_ids=agents.placed_persona_instance_ids, shipped_agent=agents.shipped_agent_reference)

REPO = Path(__file__).resolve().parents[2]
QA = "stagec-smoke"
ACCT = "acct-0123456789abcdef"
_REAL_LONG_PATHS = ns.long_paths_enabled  # the CLI child reads the real registry


@pytest.fixture(autouse=True)
def _long_paths(monkeypatch):
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)


@pytest.fixture
def base(tmp_path: Path) -> Path:
    """A base root shaped like a Developer Edition root: definitions, secrets, runtime state, borrowed code."""
    root = tmp_path / ".hermes"
    files = {
        "config.yaml": "model: x\n", "SOUL.md": "soul\n", "skills/s1/SKILL.md": "s\n",
        "skills/s1/token.txt": "password = fixture-not-real\n",
        "skills/s1/references/token-budget.md": "how to budget tokens\n", "skills/s1/credentials/key.txt": "SECRET",
        "skins/dark.yaml": "k\n", "machine_roots.json": "{}",
        "auth.json": "SECRET", ".env": "SECRET", "state.db": "x", "install_id": "id", "kanban.db": "x",
        "config.yaml.bak-1": "old\n", "memories/MEMORY.md": "m\n", "logs/agent.log": "l\n",
        "cron/jobs.json": "{}", "active_profile": "coder",
        "shared/skills/team/SKILL.md": "t\n", "shared/characters/golem/character.json": "{}",
        "installs/x/marker": "x", "venvs/v/marker": "x", "bin/hermes": "x", "builds/b/marker": "x",
        "tools/node/marker": "x", "runtimes/python/marker": "x",
        "profiles/coder/config.yaml": "p\n", "profiles/coder/profile.yaml": "display_name: C\n",
        "profiles/coder/auth.json": "SECRET", "profiles/coder/.env": "SECRET", "profiles/coder/state.db": "x",
        "profiles/coder/memories/MEMORY.md": "m\n", "profiles/coder/personas/neko.md": "prompt\n",
        "profiles/.deleted/x/config.yaml": "gone\n",
        "agent-runtime/agents/neko.json": "{}", "agent-runtime/realms/r.json": "{}",
        "agent-runtime/active_realm.json": "{}", "agent-runtime/prefabs/coder/p.json": "{}",
        "agent-runtime/persona_instances/personainst_neko.json": "{}", "agent-runtime/boards/b/board.json": "{}",
        "agent-runtime/sessions/s.json": "{}", "agent-runtime/realm_sync/r/remote": "https://u:pw@host",
        "agent-runtime/gateway/pairing.json": "SECRET", "agent-runtime/events.jsonl": "{}",
        # owner ruling 2026-10-19: pets, flow graphs and workspace slots seed; code and work state never do
        "profiles/coder/pets/fluff/pet.json": "{}", "agent-runtime/flow_graphs/runtime_personainst_neko.json": "{}",
        "agent-runtime/workspace_slots/ws_default.json": "{}", "profiles/coder/cron/jobs.json": "{}",
        "profiles/coder/hooks/h/hook.py": "x", "profiles/coder/plugins/p/plugin.py": "x",
        "profiles/coder/scripts/s.py": "x", "kanban/boards/b.json": "{}",
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def _env(base: Path, **extra: str) -> dict[str, str]:
    return {"HERMES_DEPENDENCY_ROOT": str(base), **extra}


def _files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def _refused(fn, *args) -> str:
    with pytest.raises(ns.NamespaceRefused) as caught:
        fn(*args)
    return caught.value.reason.value


#: What a seed of the ``base`` fixture copies: config, SOUL, skills (the root's, each profile's and the
#: shared library), skins, the character library, persona definitions and prompts, world definitions.
SEEDED = {
    "namespace.json", "config.yaml", "SOUL.md", "skills/s1/SKILL.md", "skills/s1/references/token-budget.md",
    "skins/dark.yaml", "machine_roots.json", "shared/skills/team/SKILL.md", "shared/characters/golem/character.json",
    "profiles/coder/config.yaml", "profiles/coder/profile.yaml", "profiles/coder/personas/neko.md",
    "agent-runtime/agents/neko.json", "agent-runtime/realms/r.json", "agent-runtime/active_realm.json",
    "agent-runtime/prefabs/coder/p.json", "profiles/coder/pets/fluff/pet.json",
    "agent-runtime/flow_graphs/runtime_personainst_neko.json", "agent-runtime/workspace_slots/ws_default.json",
}
#: What ``--with-memories`` adds (the root's and each profile's memory).
MEMORY_FILES = {"memories/MEMORY.md", "profiles/coder/memories/MEMORY.md"}


def test_seed_copies_the_allowlist_and_never_a_secret(base: Path):
    out = seeding.seed(QA, "base", _env(base), serve=SERVE, readers=READERS)
    root = base.parent / "hermes-namespaces" / QA
    assert _files(root) == SEEDED
    skipped = {row["path"]: row["reason"] for row in out["skipped"]}
    # inside an allowlisted tree a secret-word FILE is judged by its value; a word-named directory never copies
    assert skipped["skills/s1/token.txt"] == "secret_value" and skipped["skills/s1/credentials"] == "never_seed"
    manifest = json.loads((root / "namespace.json").read_text(encoding="utf-8"))
    assert manifest["seeded_from"] == "base" and manifest["seeded_at"] and manifest["id"] == QA
    assert manifest["seeded"] == out["copied"] and manifest["skipped"] == out["skipped"]


def test_every_source_entry_is_copied_skipped_with_a_reason_or_borrowed(base: Path):
    """The plan is total: no entry of the source's root, store, shared libraries or profiles goes unaccounted."""
    out = seeding.seed(QA, "base", _env(base), serve=SERVE, readers=READERS)
    skipped = {row["path"]: row["reason"] for row in out["skipped"]}
    assert out["borrowed"] == ["installs", "venvs", "bin", "builds", "tools", "runtimes"]
    for secret in ("auth.json", ".env", "state.db", "install_id", "profiles/coder/auth.json",
                   "profiles/coder/.env", "profiles/coder/state.db",
                   "agent-runtime/sessions", "agent-runtime/realm_sync",
                   "agent-runtime/gateway", "logs"):
        assert skipped[secret] == "never_seed", secret
    for other in ("config.yaml.bak-1", "active_profile", "profiles/.deleted", "agent-runtime/events.jsonl"):
        assert skipped[other] == "not_allowlisted", other
    instances = [row["path"] for row in [*out["instances"]["carried"], *out["instances"]["skipped"]]]
    assert instances == ["agent-runtime/persona_instances/personainst_neko.json"]  # "{}" is no record: skipped
    tops = {rel.split("/")[0] for rel in [*out["copied"], *skipped, *out["borrowed"]]}
    assert tops == {p.name for p in base.iterdir()}
    sections = {"profiles": base / "profiles", "agent-runtime": base / "agent-runtime", "shared": base / "shared"}
    for name, folder in sections.items():
        named = {rel.split("/")[1] for rel in [*out["copied"], *skipped, *instances] if rel.startswith(f"{name}/")}
        assert named == {p.name for p in folder.iterdir()}, name


def test_the_dry_run_names_the_owner_s_rulings_as_skip_reasons(base: Path):
    """Owner ruling 2026-10-19: code and work state never seed, memories only on opt-in — and the plan says so."""
    plan = seeding.seed(QA, "base", _env(base), dry_run=True, serve=SERVE, readers=READERS)
    skipped = {row["path"]: row["reason"] for row in plan["skipped"]}
    code, work, opt_in = ("owner ruled 2026-10-19: runs or schedules code", "owner ruled 2026-10-19: work state",
                          "opt-in: --with-memories, acct- namespaces only")
    assert {p: skipped[p] for p in ("cron", "profiles/coder/cron", "profiles/coder/hooks", "profiles/coder/plugins",
                                    "profiles/coder/scripts")} == dict.fromkeys(
        ("cron", "profiles/coder/cron", "profiles/coder/hooks", "profiles/coder/plugins", "profiles/coder/scripts"), code)
    assert {p: skipped[p] for p in ("kanban", "kanban.db", "agent-runtime/boards")} == dict.fromkeys(
        ("kanban", "kanban.db", "agent-runtime/boards"), work)
    assert skipped["memories"] == skipped["profiles/coder/memories"] == opt_in
    assert plan["with_memories"] is False


def test_memories_seed_only_with_the_flag_and_only_into_an_account_namespace(base: Path):
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    assert not MEMORY_FILES & _files(base.parent / "hermes-namespaces" / QA)
    assert _refused(lambda: seeding.seed("qa-two", "base", env, with_memories=True, serve=SERVE, readers=READERS)) == "namespace_memories_not_account"
    assert not (base.parent / "hermes-namespaces" / "qa-two").exists()
    out = seeding.seed(ACCT, "base", env, with_memories=True, serve=SERVE, readers=READERS)
    root = base.parent / "hermes-namespaces" / ACCT
    assert _files(root) == SEEDED | MEMORY_FILES
    assert {"memories", "profiles/coder/memories"} <= set(out["copied"])
    assert json.loads((root / "namespace.json").read_text(encoding="utf-8"))["with_memories"] is True


def test_a_dry_run_prints_the_real_plan_and_writes_nothing(base: Path):
    env = _env(base)
    before = _files(base.parent)
    plan = seeding.seed(QA, "base", env, dry_run=True, serve=SERVE, readers=READERS)
    assert _files(base.parent) == before and not (base.parent / "hermes-namespaces").exists()
    assert plan["dry_run"] is True and plan["copied"] and plan["skipped"]
    real = seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    assert {k: plan[k] for k in ("copied", "skipped", "borrowed")} == {k: real[k] for k in ("copied", "skipped", "borrowed")}
    assert _refused(partial(seeding.seed, serve=SERVE, readers=READERS), QA, "base", env) == "namespace_already_seeded"
    with pytest.raises(ns.NamespaceRefused):  # a dry run refuses exactly as the real seed would
        seeding.seed(QA, "base", env, dry_run=True, serve=SERVE, readers=READERS)


def test_the_allowlists_carry_no_never_seed_entry():
    allowlists = seeding.HOME_SEED + seeding.STORE_SEED + seeding.ROOT_SEED + seeding.SHARED_SEED
    assert seeding.allowlist_violations(allowlists) == []
    assert seeding.allowlist_violations(("auth.json", ".env.local", "state.db", "persona_instances", "a/b", "..")) == [
        "auth.json", ".env.local", "state.db", "persona_instances", "a/b", ".."]


def test_a_namespace_is_seeded_at_most_once_and_only_at_creation(base: Path):
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    assert _refused(partial(seeding.seed, serve=SERVE, readers=READERS), QA, "base", env) == "namespace_already_seeded"
    used = ns.layout(ACCT, env)
    ensure_manifest(used)
    (used.root / "profiles" / "base").mkdir(parents=True)
    assert _refused(partial(seeding.seed, serve=SERVE, readers=READERS), ACCT, "base", env) == "namespace_not_fresh"
    admin.reset(QA, env, serve=SERVE)  # a reseed is an explicit operator act: reset, then seed
    assert seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)["ok"] is True


def test_a_seed_source_is_named_never_discovered(base: Path):
    env = _env(base)
    assert _refused(partial(seeding.seed, serve=SERVE, readers=READERS), QA, ACCT, env) == "namespace_not_found"
    seeding.seed(ACCT, "base", env, serve=SERVE, readers=READERS)
    assert seeding.seed(QA, ACCT, env, serve=SERVE, readers=READERS)["from"] == ACCT
    assert _refused(partial(seeding.seed, serve=SERVE, readers=READERS), ACCT, ACCT, env) == "namespace_seed_source"


def _hold_lock(item) -> object:
    lock = socket_lock_path(item.store_root)
    lock.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock, "a+b")
    try_lock_exclusive(handle)
    return handle


@pytest.mark.parametrize("verb", [partial(admin.reset, serve=SERVE), partial(admin.delete, serve=SERVE)])
def test_reset_and_delete_are_refused_while_a_serve_holds_the_namespace(base: Path, verb):
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)
    handle = _hold_lock(item)
    try:
        assert _refused(verb, QA, env) == "namespace_busy"
    finally:
        unlock(handle)
        handle.close()
    register_serve_instance(item.store_root, pid=os.getpid(), argv=["hermes", "harness", "serve"])
    assert _refused(verb, QA, env) == "namespace_busy"  # a live registered serve without the socket lane
    assert (item.root / "config.yaml").is_file()  # nothing was removed


def test_an_ended_serve_s_row_frees_the_namespace_without_the_dependency_environment(base: Path, monkeypatch):
    """A worktree's launcher under a borrowed ``HERMES_HOME`` boots the bare store Python, where
    ``gateway.status`` cannot import (``ruamel``): a dead serve's row must still read dead, and a
    live one still busy (RT-NAMESPACE-BUSY-ON-AN-ENDED-SERVE-UNDER-A-WORKTREE-LAUNCHER)."""
    from agent_runtime.serve import list_serve_instances

    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait()
    register_serve_instance(item.store_root, pid=ended.pid, argv=["hermes", "harness", "serve"])
    with monkeypatch.context() as bare:
        for name in ("gateway.status", "psutil"):  # the bare store Python has neither
            bare.setitem(sys.modules, name, None)
        rows = list_serve_instances(item.store_root)
        assert [(r["pid"], r["classification"]) for r in rows] == [(ended.pid, "stale_dead_pid")]
        assert admin.busy_reason(item, serve=SERVE) is None
        admin.reset(QA, env, serve=SERVE)
    assert _files(item.root) == {"namespace.json"}
    register_serve_instance(item.store_root, pid=os.getpid(), argv=["hermes", "harness", "serve"])
    with monkeypatch.context() as bare:
        for name in ("gateway.status", "psutil"):
            bare.setitem(sys.modules, name, None)
        assert _refused(partial(admin.reset, serve=SERVE), QA, env) == "namespace_busy"  # a live one still holds it


def test_an_unclassifiable_serve_row_holds_its_namespace(base: Path):
    """Which registry rows hold a namespace is the namespace verbs' rule: live or unclassifiable holds it, proven
    stale frees it, whatever the caller's evidence hands in; the words are the serve registry's own."""
    from agent_runtime.serve.registry.serve_liveness import CLASSIFICATION_LIVE, CLASSIFICATION_UNKNOWN

    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)

    def evidence(classification: str) -> admin.ServeEvidence:
        row = {"pid": 4242, "classification": classification}
        return admin.NO_SEPARATE_SERVE._replace(rows=lambda _root: [row])

    assert admin.busy_reason(item, serve=evidence("unknown")) == "serve_instance_unknown:4242"
    assert admin.busy_reason(item, serve=evidence("live")) == "serve_instance_live:4242"
    assert admin.busy_reason(item, serve=evidence("stale_dead_pid")) is None
    assert admin.BUSY_CLASSIFICATIONS == {CLASSIFICATION_LIVE, CLASSIFICATION_UNKNOWN}


def test_delete_refuses_base_and_this_process_s_own_namespace(base: Path):
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    assert _refused(partial(admin.delete, serve=SERVE), "base", env) == "namespace_reserved"
    assert _refused(partial(admin.delete, serve=SERVE), QA, {**env, "HERMES_NAMESPACE": QA}) == "namespace_in_use_by_this_process"
    assert _refused(partial(admin.delete, serve=SERVE), "nothing-here", env) == "namespace_not_found"


def test_reset_empties_and_delete_removes(base: Path):
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    root = base.parent / "hermes-namespaces" / QA
    admin.reset(QA, env, serve=SERVE)
    assert _files(root) == {"namespace.json"}
    assert "seeded_at" not in json.loads((root / "namespace.json").read_text(encoding="utf-8"))
    admin.delete(QA, env, serve=SERVE)
    assert not root.exists()
    assert (base / "auth.json").is_file()  # the base root is never touched


def _lane_folder(env: dict[str, str], ns_id: str = QA) -> Path:
    """What an Eternia QA launch writes before any seed: no manifest (RT-QA-LANE-FOLDER-NEITHER-SEEDABLE-…)."""
    root = ns.layout(ns_id, env).root
    for rel in ("profiles/base/config.yaml", "shared/skills/lane/SKILL.md", ".qa_serve_code_root.json"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("lane\n", encoding="utf-8")
    return root


def test_reset_makes_a_manifest_less_lane_folder_a_fresh_namespace_the_seed_then_fills(base: Path):
    """Gate (mutation: ``_resettable`` answers NOT_FOUND for every manifest-less folder -> red, the reset
    is refused ``namespace_not_found`` as before the ruling)."""
    env = _env(base)
    root = _lane_folder(env)
    assert _refused(partial(seeding.seed, serve=SERVE, readers=READERS), QA, "base", env) == "namespace_not_fresh"  # the seed never judges it fresh
    reply = admin.reset(QA, env, serve=SERVE)
    assert (reply["ok"], reply.get("made_now")) == (True, True)
    assert _files(root) == {"namespace.json"}
    assert json.loads((root / "namespace.json").read_text(encoding="utf-8"))["id"] == QA
    assert seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)["ok"] is True
    assert "made_now" not in admin.reset(QA, env, serve=SERVE)  # a namespace's own reset says nothing new


def test_reset_of_a_manifest_less_folder_keeps_the_guards(base: Path, tmp_path: Path):
    env = _env(base)
    assert _refused(partial(admin.reset, serve=SERVE), "nothing-here", env) == "namespace_not_found"  # no folder: nothing to reset
    assert _refused(partial(admin.reset, serve=SERVE), "base", env) == "namespace_reserved"
    root = _lane_folder(env)
    assert _refused(partial(admin.reset, serve=SERVE), QA, {**env, "HERMES_NAMESPACE": QA}) == "namespace_in_use_by_this_process"
    handle = _hold_lock(ns.layout(QA, env))
    try:
        assert _refused(partial(admin.reset, serve=SERVE), QA, env) == "namespace_busy"
    finally:
        unlock(handle)
        handle.close()
    assert (root / "profiles/base/config.yaml").is_file()  # nothing was removed while refused
    foreign = _lane_folder(env, "foreign-manifest")
    (foreign / "namespace.json").write_text(json.dumps({"id": "someone-else"}), encoding="utf-8")
    assert _refused(partial(admin.reset, serve=SERVE), "foreign-manifest", env) == "namespace_not_found"
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "keep.txt").parent.mkdir(parents=True)
    (elsewhere / "keep.txt").write_text("keep\n", encoding="utf-8")
    (ns.layout("linked", env).root).symlink_to(elsewhere, target_is_directory=True)
    assert _refused(partial(admin.reset, serve=SERVE), "linked", env) == "namespace_not_found"
    assert (elsewhere / "keep.txt").is_file() and (foreign / "profiles/base/config.yaml").is_file()


def test_list_reports_each_namespace_and_skips_what_is_not_one(base: Path):
    env = _env(base)
    seeding.seed(ACCT, "base", env, serve=SERVE, readers=READERS)
    ensure_manifest(ns.layout(QA, env))
    (base.parent / "hermes-namespaces" / "Not_An_Id").mkdir()
    (base.parent / "hermes-namespaces" / "no-manifest").mkdir()
    rows = {row["id"]: row for row in admin.list_namespaces(env, serve=SERVE)["namespaces"]}
    assert set(rows) == {ACCT, QA}
    assert rows[ACCT]["kind"] == "account" and rows[QA]["kind"] == "profile"
    assert rows[ACCT]["size_bytes"] > rows[QA]["size_bytes"] > 0
    assert rows[ACCT]["seeded_from"] == "base" and rows[ACCT]["busy"] is None and rows[ACCT]["last_serve_at"] is None


def test_the_cli_prints_json_and_exits_2_on_a_refusal(base: Path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("HERMES_NAMESPACE")}
    env.update(_env(base, HERMES_NAMESPACES_DIR=str(base.parent / "hermes-namespaces")))
    if len(str(base.parent / "hermes-namespaces" / QA)) > ns.ROOT_BUDGET and not _REAL_LONG_PATHS():
        pytest.skip("tmp_path is over the namespace path budget and this box has no long paths")

    def run(*args):
        return subprocess.run([sys.executable, "-m", "hermes_cli.main", "namespace", *args], cwd=REPO, env=env,
                              capture_output=True, text=True, timeout=180, check=False)

    planned = run("seed", QA, "--from", "base", "--dry-run")
    assert planned.returncode == 0, planned.stderr[-2000:]
    assert json.loads(planned.stdout)["dry_run"] is True and not (base.parent / "hermes-namespaces").exists()
    seeded = run("seed", QA, "--from", "base")
    assert seeded.returncode == 0, seeded.stderr[-2000:]
    assert json.loads(seeded.stdout)["copied"]
    listed = json.loads(run("list").stdout)
    assert [row["id"] for row in listed["namespaces"]] == [QA]
    refused = run("delete", "base")
    assert refused.returncode == 2 and json.loads(refused.stdout)["reason"] == "namespace_reserved"


# --- move (row RT-PKG-HERMES-MOVES-AN-ACCOUNT-FOLDER-ITSELF) ---------------------------------------


def test_a_move_lands_and_a_held_namespace_is_refused(base: Path, tmp_path: Path):
    """Under a serve's hold the move is refused ``namespace_busy`` and nothing moves; idle, every file lands under
    the new namespaces dir, the source is gone and the answer names the new root."""
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)
    elsewhere = tmp_path / "moved-namespaces"
    handle = _hold_lock(item)
    before = _files(item.root)
    try:
        assert _refused(partial(admin.move, serve=SERVE), QA, str(elsewhere), env) == "namespace_busy"
    finally:
        unlock(handle)
        handle.close()
    assert _files(item.root) == before and not elsewhere.exists()

    answer = admin.move(QA, str(elsewhere), env, serve=SERVE)

    assert answer["root"] == str(elsewhere / QA) and answer["namespaces_dir"] == str(elsewhere)
    lock_rel = socket_lock_path(item.store_root).relative_to(item.root).as_posix()
    assert _files(elsewhere / QA) == before - {lock_rel}
    assert not item.root.exists()
    assert admin.existing_namespace(QA, {**env, "HERMES_NAMESPACES_DIR": str(elsewhere)}).root == elsewhere / QA


def test_a_move_that_keeps_its_source_leaves_it_whole(base: Path, tmp_path: Path):
    """The app saves the new folder after the move: until then the old one is the person's data. The copy is the same but
    for its manifest, which knows where the account lived."""
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)
    before = {name: (item.root / name).read_bytes() for name in _files(item.root)}
    answer = admin.move(QA, str(tmp_path / "moved"), env, serve=SERVE, keep=True)
    assert answer["kept"] == str(item.root)
    moved = tmp_path / "moved" / QA
    assert {name: (item.root / name).read_bytes() for name in before} == before
    assert {name for name in before if (moved / name).read_bytes() != before[name]} == {"namespace.json"}
    assert json.loads((moved / "namespace.json").read_text(encoding="utf-8")) == {
        **json.loads(before["namespace.json"]), "former_roots": [str(item.root)]}


def test_a_removal_names_the_copies_a_move_kept(base: Path, tmp_path: Path):
    """What five moves left behind is named by the removal, stays named after a new start in the empty folder, and goes one
    by one, each only when asked for by name."""
    env, places = _env(base), [tmp_path / f"disk{n}" for n in range(5)]
    ensure_manifest(ns.layout(ACCT, env))
    olds = [str(ns.layout(ACCT, env).root)]
    for place in places:
        (Path(olds[-1]) / "chats.txt").write_text("words\n", encoding="utf-8")
        olds.append(admin.move(ACCT, str(place), env, serve=SERVE, keep=True)["root"])
        env["HERMES_NAMESPACES_DIR"] = str(place)
    now, stranger = Path(olds.pop()), tmp_path / "other" / ACCT
    stranger.mkdir(parents=True)
    (stranger / "namespace.json").write_text(json.dumps({"id": ACCT}), encoding="utf-8")
    (Path(olds[1]) / "namespace.json").write_text(json.dumps({"id": "acct-ffffffffffffffff"}), encoding="utf-8")
    delete = partial(admin.delete, ACCT, env, serve=SERVE)

    # MUTATION: leave ``copies`` out of the probe and nobody can be told of them before the removal.
    assert sorted(admin.probe_namespace(env, ACCT)["copies"]) == sorted([olds[0], *olds[2:]])
    assert all((Path(old) / "chats.txt").is_file() for old in olds)
    assert sorted(delete()["copies"]) == sorted([olds[0], *olds[2:]])  # the one that is another account's now is not named
    assert _files(now) == {"namespace.json"} and all((Path(old) / "chats.txt").is_file() for old in olds)
    assert _refused(partial(delete, copy=str(stranger))) == _refused(partial(delete, copy=str(now))) == "namespace_containment"
    assert delete(copy=olds[1])["gone"] and (Path(olds[1]) / "chats.txt").is_file()

    handle = _hold_lock(ns.layout(ACCT, {**env, "HERMES_NAMESPACES_DIR": str(Path(olds[2]).parent)}))
    try:
        assert _refused(partial(delete, copy=olds[2])) == "namespace_busy"
    finally:
        unlock(handle)
        handle.close()
    Path(olds[3]).rename(tmp_path / "by hand")
    elsewhere = tmp_path / "elsewhere" / ACCT
    elsewhere.mkdir(parents=True)
    (elsewhere / "namespace.json").write_text(json.dumps({"id": ACCT}), encoding="utf-8")
    Path(olds[3]).symlink_to(elsewhere, target_is_directory=True)
    assert _refused(partial(delete, copy=olds[3])) == "namespace_containment" and (elsewhere / "namespace.json").is_file()
    Path(olds[3]).unlink()
    answer = delete(copy=olds[3])
    assert answer["gone"] and sorted(answer["copies"]) == sorted([olds[0], olds[2], olds[4]])
    (now / "chats.txt").write_text("a new start\n", encoding="utf-8")
    for old in (olds[0], olds[2], olds[4]):
        left = delete(copy=old)["copies"]
        assert old not in left and not Path(old).exists()
    assert left == [] and (now / "chats.txt").is_file() and (stranger / "namespace.json").is_file()
    assert "copies" not in delete() and not now.exists()


def test_a_move_says_so_when_the_old_folder_stays(base: Path, tmp_path: Path, monkeypatch):
    """The copy is whole and checked, then a file of the old folder can not go: the move is done and says what stayed; the
    rest goes with ``delete``."""
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item, elsewhere, before = ns.layout(QA, env), tmp_path / "moved", _files(ns.layout(QA, env).root)
    remove = admin._rm

    def held(path: Path) -> None:
        if path == item.root / "config.yaml":
            raise PermissionError(13, "in use")
        remove(path)

    monkeypatch.setattr(admin, "_rm", held)
    answer = admin.move(QA, str(elsewhere), env, serve=SERVE)
    assert (answer["ok"], answer["root"]) == (True, str(elsewhere / QA))
    assert (answer["kept"], answer["not_removed"]) == (str(item.root), "PermissionError")
    assert _files(elsewhere / QA) == before
    monkeypatch.setattr(admin, "_rm", remove)
    assert admin.delete(QA, env, serve=SERVE)["ok"] and not item.root.exists() and _files(elsewhere / QA) == before


def test_a_move_is_fenced(base: Path, tmp_path: Path, monkeypatch):
    """KILLING MUTATION: drop the namespaces-dir arm in ``_move_destination`` -> a move into another namespace lands."""
    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    seeding.seed(ACCT, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)
    move = partial(admin.move, serve=SERVE)
    assert _refused(move, QA, str(ns.layout(ACCT, env).root), env) == "namespace_containment"
    assert _refused(move, QA, "relative/dir", env) == "namespace_containment"
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real, target_is_directory=True)
    assert _refused(move, QA, str(tmp_path / "link"), env) == "namespace_destination_unusable"
    full = tmp_path / "full"
    (full / QA / "something").parent.mkdir(parents=True)
    (full / QA / "something").write_text("x", encoding="utf-8")
    assert _refused(move, QA, str(full), env) == "namespace_destination_unusable"
    assert _refused(move, QA, str(tmp_path / "x"), {**env, "HERMES_NAMESPACE": QA}) == "namespace_in_use_by_this_process"
    deep = tmp_path / ("d" * (ns.CHOSEN_ROOT_BUDGET - len(str(tmp_path / QA)) - 1))
    assert admin._move_destination(item, f"{deep}d", env).root_length > ns.CHOSEN_ROOT_BUDGET  # only Windows minds
    monkeypatch.setattr(admin.sys, "platform", "win32")  # long paths are on in this file: they do not help here
    assert admin._move_destination(item, str(deep), env).root_length == ns.CHOSEN_ROOT_BUDGET
    assert _refused(admin._move_destination, item, f"{deep}d", env) == "namespace_root_too_long"
    assert ns.layout(QA, {**env, "HERMES_NAMESPACES_DIR": f"{deep}d"}).root_length > ns.CHOSEN_ROOT_BUDGET  # a start's
    assert (item.root / "config.yaml").is_file()


def test_a_move_that_copies_short_leaves_the_source(base: Path, tmp_path: Path, monkeypatch):
    """A copy that differs from its source is undone and refused; the namespace stays where it was.
    KILLING MUTATION: skip the verify in ``move`` -> the short copy lands and the source is deleted."""
    import shutil

    env = _env(base)
    seeding.seed(QA, "base", env, serve=SERVE, readers=READERS)
    item = ns.layout(QA, env)
    real_copy = shutil.copytree

    def short_copy(src, dst, *args, **kwargs):
        out = real_copy(src, dst, *args, **kwargs)
        if Path(src) == item.root:  # the top-level call; copytree recurses through itself
            (Path(dst) / "config.yaml").unlink()
        return out

    monkeypatch.setattr(shutil, "copytree", short_copy)
    assert _refused(partial(admin.move, serve=SERVE), QA, str(tmp_path / "dest"), env) == "namespace_move_failed"
    assert (item.root / "config.yaml").is_file() and not (tmp_path / "dest" / QA).exists()
