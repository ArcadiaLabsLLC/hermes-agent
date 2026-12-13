"""Contract tests for the machine-root path-token chokepoint.

The bug class this feature exists to prevent is a SILENT dead path: a config
that names a location which does not exist on this machine, resolved into
something plausible-looking, and handed to a spawn/workdir where it fails much
later with an unrelated-sounding error. Every "loud" assertion below is
therefore a contract, not a nicety — sabotage-verified by deleting the guard
and confirming the test goes red.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_runtime.install_roots import machine_roots
from agent_runtime.install_roots import (
    ISSUE_INVALID_ROOT_TOKEN,
    ISSUE_MCP_TEMPLATE_DRIFT,
    ISSUE_PLATFORM_UNSUPPORTED,
    ISSUE_ROOT_TARGET_MISSING,
    ISSUE_UNBOUND_ROOT,
    MACHINE_ROOTS_FILENAME,
    MachineRootError,
    MachineRoots,
    contains_path_tokens,
    expand_config_paths,
    load_machine_roots,
    machine_roots_cache_clear,
    path_token_issues,
    platform_supported,
    resolve_mcp_servers,
    write_machine_roots,
)
from agent_runtime.mcp import mcp_server_issues
from agent_runtime.mcp.server_templates import mcp_servers_in_issue_scope


@pytest.fixture(autouse=True)
def _clear_roots_cache():
    machine_roots_cache_clear()
    yield
    machine_roots_cache_clear()


def _roots(tmp_path: Path, name: str = "eternia_launcher") -> tuple[MachineRoots, Path]:
    repo = tmp_path / "EterniaLauncher"
    (repo / "tool" / "build").mkdir(parents=True)
    return MachineRoots(roots={name: str(repo)}), repo


# ── Expansion: both separator styles land on the same native path ───────────


def test_token_expansion_is_separator_agnostic_and_uses_native_joins(tmp_path):
    roots, repo = _roots(tmp_path)
    backslash = expand_config_paths(
        r"${roots.eternia_launcher}\tool\build\server", roots=roots
    )
    forward = expand_config_paths(
        "${roots.eternia_launcher}/tool/build/server", roots=roots
    )
    mixed = expand_config_paths(
        r"${roots.eternia_launcher}/tool\build/server", roots=roots
    )

    expected = str(repo / "tool" / "build" / "server")
    assert backslash == expected
    assert forward == expected
    assert mixed == expected
    # The join used pathlib, so the emitted separator is this OS's separator —
    # never a hardcoded one baked into the config.
    assert backslash == str(Path(backslash))


def test_bare_root_token_expands_to_the_root_itself(tmp_path):
    roots, repo = _roots(tmp_path)
    assert expand_config_paths("${roots.eternia_launcher}", roots=roots) == str(repo)


def test_token_inside_a_larger_command_string_only_normalizes_the_path_part(tmp_path):
    roots, repo = _roots(tmp_path)
    value = "Set-Location '${roots.eternia_launcher}'; dart mcp-server --force-roots-fallback"
    assert expand_config_paths(value, roots=roots) == (
        f"Set-Location '{repo}'; dart mcp-server --force-roots-fallback"
    )


def test_nested_structures_expand_through_the_same_walker(tmp_path):
    roots, repo = _roots(tmp_path)
    value = {
        "command": "${roots.eternia_launcher}/bin/x",
        "args": ["--root", "${roots.eternia_launcher}"],
        "env": {"REPO": "${roots.eternia_launcher}"},
        "timeout": 260,
    }
    expanded = expand_config_paths(value, roots=roots)
    assert expanded["command"] == str(repo / "bin" / "x")
    assert expanded["args"] == ["--root", str(repo)]
    assert expanded["env"]["REPO"] == str(repo)
    assert expanded["timeout"] == 260


# ── Backward compatibility: plain absolute paths are untouched ──────────────


@pytest.mark.parametrize(
    "value",
    [
        r"X:\Unreal Engine\Engine\Launcher\EterniaLauncher\tool\server.exe",
        "/opt/eternia/launcher/tool/server",
        "powershell.exe",
        "",
    ],
)
def test_values_without_tokens_are_returned_unchanged(tmp_path, value):
    roots, _repo = _roots(tmp_path)
    assert expand_config_paths(value, roots=roots) == value
    assert path_token_issues(value, roots=roots) == []
    assert contains_path_tokens(value) is False


def test_existing_mcp_config_without_tokens_survives_resolution_byte_identical(tmp_path):
    roots, _repo = _roots(tmp_path)
    servers = {
        "launcher_qa": {
            "command": r"X:\Unreal Engine\Engine\Launcher\EterniaLauncher\tool\server.exe",
            "args": [],
            "env": {"STAGEC_QA_REPO_ROOT": r"X:\Unreal Engine\Engine\Launcher\EterniaLauncher"},
            "timeout": 260,
        }
    }
    assert resolve_mcp_servers(servers, roots=roots) == servers


def test_env_var_placeholders_are_left_for_the_env_interpolator(tmp_path):
    roots, _repo = _roots(tmp_path)
    value = "Bearer ${MCP_LAUNCHER_QA_API_KEY}"
    assert expand_config_paths(value, roots=roots) == value


# ── Loud failure: unbound root ──────────────────────────────────────────────


def test_unbound_root_raises_a_typed_error_and_never_fabricates_a_path(tmp_path):
    roots, _repo = _roots(tmp_path)
    with pytest.raises(MachineRootError) as excinfo:
        expand_config_paths(
            "${roots.eternia_backend}/manage.py", roots=roots, field="mcp_servers.x.command"
        )
    error = excinfo.value
    assert error.code == ISSUE_UNBOUND_ROOT
    assert "eternia_backend" in error.summary
    assert "hermes harness roots set eternia_backend" in error.fix_hint
    row = error.rows()[0]
    assert row["field"] == "mcp_servers.x.command"
    assert row["root_name"] == "eternia_backend"


def test_unbound_root_non_raising_form_reports_and_keeps_the_token_literal(tmp_path):
    roots, _repo = _roots(tmp_path)
    issues = path_token_issues("${roots.eternia_backend}/manage.py", roots=roots)
    assert [issue.code for issue in issues] == [ISSUE_UNBOUND_ROOT]


def test_malformed_root_token_is_typed_not_ignored(tmp_path):
    roots, _repo = _roots(tmp_path)
    issues = path_token_issues("${roots.not a name}/x", roots=roots)
    assert [issue.code for issue in issues] == [ISSUE_INVALID_ROOT_TOKEN]


# ── Loud failure: bound root whose target is gone ───────────────────────────


def test_bound_root_with_missing_target_is_a_typed_failure(tmp_path):
    roots = MachineRoots(roots={"eternia_launcher": str(tmp_path / "gone")})
    with pytest.raises(MachineRootError) as excinfo:
        expand_config_paths("${roots.eternia_launcher}/bin/x", roots=roots)
    assert excinfo.value.code == ISSUE_ROOT_TARGET_MISSING
    assert "does not exist" in excinfo.value.summary


def test_missing_target_check_can_be_waived_for_pure_text_verification(tmp_path):
    roots = MachineRoots(roots={"eternia_launcher": str(tmp_path / "gone")})
    assert expand_config_paths(
        "${roots.eternia_launcher}", roots=roots, check_target_exists=False
    ) == str(tmp_path / "gone")


# ── Executable suffix per platform ──────────────────────────────────────────


def test_exe_suffix_is_dot_exe_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(machine_roots, "current_platform_key", lambda: "windows")
    roots, repo = _roots(tmp_path)
    assert expand_config_paths(
        "${roots.eternia_launcher}/build/server${exe_suffix}", roots=roots
    ) == str(repo / "build" / "server.exe")


@pytest.mark.parametrize("platform", ["linux", "macos"])
def test_exe_suffix_is_bare_off_windows(tmp_path, monkeypatch, platform):
    monkeypatch.setattr(machine_roots, "current_platform_key", lambda: platform)
    roots, repo = _roots(tmp_path)
    assert expand_config_paths(
        "${roots.eternia_launcher}/build/server${exe_suffix}", roots=roots
    ) == str(repo / "build" / "server")


# ── Platform gating ─────────────────────────────────────────────────────────


def test_undeclared_platforms_means_supported_everywhere(monkeypatch):
    for platform in ("windows", "macos", "linux"):
        monkeypatch.setattr(machine_roots, "current_platform_key", lambda p=platform: p)
        assert platform_supported(None) is True
        assert platform_supported([]) is True


def test_windows_only_server_is_dropped_with_a_typed_reason_off_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(machine_roots, "current_platform_key", lambda: "linux")
    roots, _repo = _roots(tmp_path)
    servers = {
        "launcher_qa": {
            "command": "${roots.eternia_launcher}/build/server${exe_suffix}",
            "platforms": ["windows"],
        },
        "portable": {"command": "node", "args": ["server.js"]},
    }
    reported: list[tuple[str, str]] = []
    resolved = resolve_mcp_servers(
        servers, roots=roots, on_issue=lambda name, issue: reported.append((name, issue.code))
    )
    # No fake availability: the Windows-only capability simply is not there.
    assert set(resolved) == {"portable"}
    assert reported == [("launcher_qa", ISSUE_PLATFORM_UNSUPPORTED)]


def test_windows_only_server_survives_on_windows_and_drops_the_gate_key(tmp_path, monkeypatch):
    monkeypatch.setattr(machine_roots, "current_platform_key", lambda: "windows")
    roots, repo = _roots(tmp_path)
    servers = {
        "launcher_qa": {
            "command": "${roots.eternia_launcher}/build/server${exe_suffix}",
            "platforms": ["windows"],
        }
    }
    resolved = resolve_mcp_servers(servers, roots=roots)
    assert resolved["launcher_qa"]["command"] == str(repo / "build" / "server.exe")
    # ``platforms`` is a harness-side gate, not part of the MCP client's schema.
    assert "platforms" not in resolved["launcher_qa"]


def test_platform_aliases_normalize(monkeypatch):
    monkeypatch.setattr(machine_roots, "current_platform_key", lambda: "macos")
    assert platform_supported(["darwin"]) is True
    assert platform_supported("Windows") is False


# ── Unresolvable servers are dropped, never spawned against a dead path ─────


def test_unresolvable_server_is_dropped_rather_than_handed_a_literal_token(tmp_path):
    roots, _repo = _roots(tmp_path)
    servers = {"backend_mcp": {"command": "${roots.eternia_backend}/manage.py"}}
    reported: list[str] = []
    resolved = resolve_mcp_servers(
        servers, roots=roots, on_issue=lambda _name, issue: reported.append(issue.code)
    )
    assert resolved == {}
    assert reported == [ISSUE_UNBOUND_ROOT]


def test_mcp_server_issues_scopes_to_the_required_capability(tmp_path):
    roots, _repo = _roots(tmp_path)
    # Both names are template-free on purpose — the REQUIRED scope is what is
    # under test here, and a ``launcher_qa`` stub would ride in on the CONFIGURED
    # scope (and report blocking template drift), answering a different question.
    servers = {
        "stagec_probe": {"command": "${roots.eternia_launcher}/build/x"},
        "backend_mcp": {"command": "${roots.eternia_backend}/manage.py"},
    }
    assert mcp_server_issues(servers, required=["stagec_probe"], roots=roots) == []
    codes = [issue.code for issue in mcp_server_issues(servers, required=["backend_mcp"], roots=roots)]
    assert codes == [ISSUE_UNBOUND_ROOT]


def test_a_templated_block_is_validated_even_when_nothing_requires_it(tmp_path):
    """The CONFIGURED scope: a canonical name is checked wherever it is declared.

    Before 2026-08-01 ``required=`` was spelled ``only=`` and meant a filter, so
    a declared-but-unrequired block was never looked at — the case that made the
    blocking drift check a no-op on the live snapshot lane (ledger item 10).
    """

    roots, _repo = _roots(tmp_path)
    servers = {
        # Has a canonical template -> in scope regardless of ``required``. Its
        # root is unbound here, so the binding class fires on it too.
        "launcher_qa": {"command": "${roots.eternia_backend}/x"},
        # No template and not required -> still out of scope.
        "backend_mcp": {"command": "${roots.eternia_backend}/manage.py"},
    }
    codes = sorted(
        issue.code for issue in mcp_server_issues(servers, required=[], roots=roots)
    )
    assert codes == [ISSUE_MCP_TEMPLATE_DRIFT, ISSUE_UNBOUND_ROOT]
    fields = {issue.field for issue in mcp_server_issues(servers, required=[], roots=roots)}
    assert fields == {"mcp_servers.launcher_qa", "mcp_servers.launcher_qa.command"}


def test_the_retired_only_filter_fails_loudly_rather_than_silently_widening(tmp_path):
    roots, _repo = _roots(tmp_path)
    with pytest.raises(TypeError):
        mcp_server_issues({}, only=["x"], roots=roots)  # type: ignore[call-arg]


def test_no_requirement_context_means_every_configured_block_is_in_scope():
    servers = {"a": {"command": "x"}, "b": {"command": "y"}}
    assert set(mcp_servers_in_issue_scope(servers)) == {"a", "b"}
    assert set(mcp_servers_in_issue_scope(servers, required=["a"])) == {"a"}
    assert set(mcp_servers_in_issue_scope({**servers, "launcher_qa": {}}, required=[])) == {
        "launcher_qa"
    }


# ── Registry ────────────────────────────────────────────────────────────────


def test_registry_round_trips_through_hermes_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    result = write_machine_roots({"eternia_launcher": str(tmp_path)}, dry_run=False)
    assert result["written"] is True
    payload = json.loads(Path(result["path"]).read_text(encoding="utf-8"))
    assert payload["roots"] == {"eternia_launcher": str(tmp_path)}

    machine_roots_cache_clear()
    assert load_machine_roots(refresh=True).roots["eternia_launcher"] == str(tmp_path)


def test_registry_write_honours_dry_run_at_the_store_chokepoint(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    result = write_machine_roots({"eternia_launcher": str(tmp_path)}, dry_run=True)
    assert result["dry_run"] is True
    assert result["changed"] is True
    assert result["written"] is False
    assert not Path(result["path"]).exists()


def test_profile_registry_overrides_machine_registry_per_key(tmp_path, monkeypatch):
    root = tmp_path / "hermes"
    profile = root / "profiles" / "qa"
    profile.mkdir(parents=True)
    (root / MACHINE_ROOTS_FILENAME).write_text(
        json.dumps({"roots": {"a": "/machine/a", "b": "/machine/b"}}), encoding="utf-8"
    )
    (profile / MACHINE_ROOTS_FILENAME).write_text(
        json.dumps({"roots": {"b": "/profile/b"}}), encoding="utf-8"
    )
    monkeypatch.setenv("HERMES_HOME", str(profile))
    machine_roots_cache_clear()

    roots = load_machine_roots(refresh=True)
    assert roots.roots == {"a": "/machine/a", "b": "/profile/b"}


def test_unreadable_registry_is_reported_not_swallowed(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / MACHINE_ROOTS_FILENAME).write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    roots = load_machine_roots(refresh=True)
    assert roots.roots == {}
    assert [issue.code for issue in roots.issues] == ["invalid_registry"]


# ── Realm sync must never carry the registry ────────────────────────────────


def test_machine_roots_registry_is_hard_excluded_from_realm_sync():
    from agent_runtime.realms import realm_sync

    assert MACHINE_ROOTS_FILENAME in realm_sync.HARD_EXCLUDED_PATH_PARTS
    assert realm_sync._is_hard_excluded_path(f"profiles/qa/{MACHINE_ROOTS_FILENAME}") is True
    assert realm_sync._is_hard_excluded_path(MACHINE_ROOTS_FILENAME) is True
    assert realm_sync._is_hard_excluded_path("profiles/qa/config.yaml") is False


def test_realm_sync_refuses_a_publish_that_would_include_the_registry(tmp_path):
    from agent_runtime.realms import realm_sync

    source = tmp_path / MACHINE_ROOTS_FILENAME
    source.write_text(json.dumps({"roots": {}}), encoding="utf-8")
    artifact = realm_sync.RealmSyncArtifact(
        kind="profile",
        source=source,
        relative_path=f"profiles/qa/{MACHINE_ROOTS_FILENAME}",
        destination=None,
    )
    with pytest.raises(realm_sync.RealmSyncError) as excinfo:
        realm_sync._assert_no_secret_artifacts([artifact])
    assert excinfo.value.code == "sync_secret_excluded"


# ── Workspace-scoped slot roots (plan work-slot-roots-per-workspace-2026-10-21 R1) ──


def test_registry_round_trips_both_maps_and_a_none_write_keeps_the_scoped_map(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    scoped = {"ws_one": {"brain": str(tmp_path / "one")}, "ws_two": {"brain": str(tmp_path / "two")}}
    result = write_machine_roots({"eternia_launcher": str(tmp_path)}, workspace_roots=scoped, dry_run=False)
    payload = json.loads(Path(result["path"]).read_text(encoding="utf-8"))
    assert payload["schema_version"] == 3 and payload["slot_folders"] == scoped
    assert payload["config_roots"] == {"eternia_launcher": str(tmp_path)}
    # The schema-2 mirrors an older edition reads: ``brain`` is bound to two folders, so it stays out.
    assert payload["workspace_roots"] == scoped and payload["roots"] == payload["config_roots"]
    loaded = load_machine_roots(refresh=True)
    assert loaded.workspace_roots == scoped and loaded.schema_version == 3
    assert loaded.workspace_root("ws_two", "brain") == tmp_path / "two"
    assert "brain" not in loaded.roots

    # ``harness roots set`` writes roots only: the scoped map is kept, never dropped.
    write_machine_roots({"other": str(tmp_path)}, dry_run=False)
    assert load_machine_roots(refresh=True).workspace_roots == scoped


def test_a_legacy_registry_loads_with_no_workspace_roots(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / MACHINE_ROOTS_FILENAME).write_text(
        json.dumps({"schema_version": 1, "roots": {"brain": str(tmp_path)}}), encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    loaded = load_machine_roots(refresh=True)
    assert loaded.workspace_roots == {} and loaded.schema_version == 1
    assert loaded.roots == {"brain": str(tmp_path)} and loaded.issues == ()
    # A roots-only write of a legacy file stays legacy, so the slot read still migrates it.
    write_machine_roots({"brain": str(tmp_path)}, dry_run=False)
    assert load_machine_roots(refresh=True).schema_version == 1


def test_a_slot_bound_to_one_folder_answers_its_token_and_two_folders_answer_none(tmp_path):
    """Killing mutation: ``_resolve_root`` taking the first of two slot folders resolves the second case."""

    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    single = MachineRoots(roots={}, workspace_roots={"ws_one": {"brain": str(one)}, "ws_two": {"brain": str(one)}})
    assert expand_config_paths("${roots.brain}", roots=single) == str(one)
    split = MachineRoots(roots={}, workspace_roots={"ws_one": {"brain": str(one)}, "ws_two": {"brain": str(two)}})
    [issue] = path_token_issues("${roots.brain}/x", roots=split)
    assert issue.code == machine_roots.ISSUE_ROOT_AMBIGUOUS and issue.root_name == "brain"
    assert "ws_one=" in issue.summary and "ws_two=" in issue.summary
    with pytest.raises(MachineRootError):
        expand_config_paths("${roots.brain}", roots=split)


def test_a_slot_folder_answers_its_own_workspace_before_any_config_root(tmp_path):
    """Killing mutation: ``_resolve_root`` reading ``config_roots`` first answers ws_two with the config root."""

    config, one, two = tmp_path / "config", tmp_path / "one", tmp_path / "two"
    for folder in (config, one, two):
        folder.mkdir()
    roots = MachineRoots(roots={"brain": str(config)},
                         workspace_roots={"ws_one": {"brain": str(one)}, "ws_two": {"brain": str(two)}})
    assert expand_config_paths("${roots.brain}/x", roots=roots, workspace_id="ws_two") == str(two / "x")
    assert expand_config_paths("${roots.brain}", roots=roots, workspace_id="ws_one") == str(one)
    # Positive control: the same token with no workspace, and from a workspace binding no ``brain``, reads config.
    assert expand_config_paths("${roots.brain}", roots=roots) == str(config)
    assert expand_config_paths("${roots.brain}", roots=roots, workspace_id="ws_three") == str(config)
    assert path_token_issues({"cwd": "${roots.brain}"}, roots=roots, workspace_id="ws_two") == []


def test_a_schema_3_file_reads_the_named_halves_over_the_mirrors(tmp_path, monkeypatch):
    """Killing mutation: the reader preferring ``roots`` reads the mirror's ``brain`` as a config root."""

    home = tmp_path / "home"
    home.mkdir()
    (home / MACHINE_ROOTS_FILENAME).write_text(json.dumps({
        "schema_version": 3,
        "config_roots": {"eternia_launcher": str(tmp_path)},
        "slot_folders": {"ws_one": {"brain": str(tmp_path / "one")}},
        "roots": {"eternia_launcher": str(tmp_path), "brain": str(tmp_path / "one")},
        "workspace_roots": {"ws_stale": {"brain": str(tmp_path / "stale")}},
    }), encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    loaded = load_machine_roots(refresh=True)
    assert loaded.schema_version == 3 and loaded.roots == {"eternia_launcher": str(tmp_path)}
    assert loaded.workspace_roots == {"ws_one": {"brain": str(tmp_path / "one")}}


def test_a_roots_only_write_keeps_a_schema_2_file_mirrored(tmp_path, monkeypatch):
    """Killing mutation: a ``None`` write upgrading to 3 freezes the file's slot mirrors as config roots."""

    home = tmp_path / "home"
    home.mkdir()
    scoped = {"ws_one": {"brain": str(tmp_path)}}
    (home / MACHINE_ROOTS_FILENAME).write_text(json.dumps(
        {"schema_version": 2, "roots": {"brain": str(tmp_path)}, "workspace_roots": scoped}), encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    machine_roots_cache_clear()

    write_machine_roots({"brain": str(tmp_path), "other": str(tmp_path)}, dry_run=False)
    payload = json.loads((home / MACHINE_ROOTS_FILENAME).read_text(encoding="utf-8"))
    assert payload["schema_version"] == 2 and "config_roots" not in payload
    assert payload["workspace_roots"] == scoped
