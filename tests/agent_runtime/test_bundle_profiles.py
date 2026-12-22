"""Bundle profile manifest: the bundled-desktop profile switches its toolsets off through
Hermes's own ``agent.disabled_toolsets`` pipeline, and its refused download routes refuse.

Killing mutations (applied, red recorded, reverted — see the commit message):

* ``apply_to_config`` merges ``[*existing]`` only (drop the profile's toolsets)
  -> ``test_profile_switches_the_listed_toolsets_off`` red.
* ``validate_manifest`` skips the unknown-toolset check
  -> ``test_unknown_toolset_is_refused`` red.
* ``ProfileRouteGate.refuses`` returns ``False``
  -> ``test_switched_off_download_route_refuses`` red.
* ``bundled-phone.yaml`` drops ``docs/agent-runtime-harness/harness-skills`` from ``packaging.resources``
  -> ``test_every_harness_skill_source_ships_in_the_bundle[bundled-phone]`` red.
"""

from __future__ import annotations

import pytest

from agent_runtime.install_roots import ProfileManifestError, apply_to_config, load_profile, parse_manifest

PROFILE = "bundled-desktop"


def _selected(disabled):
    """The tool names Hermes's own selection produces for the CLI bundle (before check_fn filtering)."""
    import tools.schemas  # registers the tools before selection
    from tools.toolsets import _select_tool_names

    return _select_tool_names(["hermes-cli"], disabled, True)


def test_profile_switches_the_listed_toolsets_off():
    from tools.toolsets import resolve_toolset

    manifest = load_profile(PROFILE)
    config = apply_to_config(manifest, {"agent": {"disabled_toolsets": []}})
    disabled = config["agent"]["disabled_toolsets"]

    before = _selected([])
    after = _selected(disabled)

    # Positive control: the same selection without the profile carries the shell family.
    assert {"terminal", "process_manage", "execute_code", "browser_cdp"} <= before
    for toolset in manifest.disabled_toolsets:
        leaked = set(resolve_toolset(toolset)) & after
        assert not leaked, f"{toolset} still selected: {sorted(leaked)}"
    # Everything the profile keeps survives.
    assert {"read_file", "web_search", "memory", "delegate_task", "clarify"} <= after


def test_profile_config_switches_are_applied_and_existing_disables_kept():
    manifest = load_profile(PROFILE)
    config = apply_to_config(manifest, {"agent": {"disabled_toolsets": ["spotify"]}, "security": {"x": 1}})

    assert config["agent"]["disabled_toolsets"][0] == "spotify"
    assert config["security"] == {"x": 1, "allow_lazy_installs": False}
    assert config["updates"]["check"] is False
    assert config["wake_word"]["enabled"] is False
    assert manifest.environment["HF_HUB_OFFLINE"] == "1"


def _raw(**overrides):
    data = {"schema_version": 1, "profile": "p", "toolsets": {"disabled": ["terminal"]}, "config": {}}
    data.update(overrides)
    return data


def test_unknown_toolset_is_refused():
    from agent_runtime.chat_tools import refuse_unknown_profile_toolsets

    refuse_unknown_profile_toolsets(parse_manifest(_raw()))  # positive control: a known toolset passes
    with pytest.raises(ProfileManifestError, match="unknown toolsets"):
        refuse_unknown_profile_toolsets(parse_manifest(_raw(toolsets={"disabled": ["no_such_toolset"]})))
    for profile in ("bundled-desktop", "bundled-phone"):  # every shipped profile disables real toolsets
        refuse_unknown_profile_toolsets(load_profile(profile))


def test_invented_config_key_is_refused():
    parse_manifest(_raw(config={"updates.check": False}))  # positive control
    with pytest.raises(ProfileManifestError, match="config keys"):
        parse_manifest(_raw(config={"updates.invented_switch": False}))


def test_the_realm_sync_git_backend_is_a_switch_a_profile_may_set():
    """The phone profile picks realm sync's pure-Python git (plan phone-realm-sync-dulwich-2026-11-16 S6)."""

    from agent_runtime.install_roots import KEYS_READ_OUTSIDE_DEFAULTS

    assert parse_manifest(_raw(config={"realm_sync.git_backend": "dulwich"})).config["realm_sync.git_backend"] == "dulwich"
    reader = KEYS_READ_OUTSIDE_DEFAULTS["realm_sync.git_backend"]
    assert reader == "agent_runtime/realm_git/git_plumbing.py::sync_git_backend"
    with pytest.raises(ProfileManifestError, match="config keys"):  # positive control: a neighbour is refused
        parse_manifest(_raw(config={"realm_sync.git_backend_typo": "dulwich"}))


def test_the_phone_picks_the_pure_python_git_and_ships_it_pure():
    manifest = load_profile("bundled-phone")
    assert manifest.config["realm_sync.git_backend"] == "dulwich"
    assert "realm-sync-pure" in manifest.packaging_extras and "dulwich" in manifest.packaging_pure_wheels
    assert "dulwich" not in manifest.admitted_native
    assert not [row for row in manifest.unswitched if row.get("area") == "Realm sync"]
    with pytest.raises(ProfileManifestError, match="pure_wheels and packaging.admitted_native"):
        parse_manifest(_raw(packaging={"pure_wheels": ["Dulwich"], "admitted_native": {"dulwich": "why"}}))


def test_only_the_phone_bundle_ships_the_pure_python_git():
    """Desktop runs the git program, so its closure leaves ``git_dulwich`` (and dulwich) out; the
    phone's keeps it (RT-DESKTOP-BUNDLE-VERIFY-REFUSES-THE-DULWICH-REALM-SYNC). Walked over the
    realm_sync and realm_kit packages only, with each profile's own switched-off list.
    Mutation: drop ``agent_runtime.realm_git.git_dulwich`` from bundled-desktop.yaml -> red."""

    from scripts.bundle_profile_closure import Walk, module_index

    index = {m: p for m, p in module_index().items() if m.startswith(("agent_runtime.realm_sync", "agent_runtime.realm_kit", "agent_runtime.realm_git"))}
    assert "agent_runtime.realm_git.git_dulwich" in index  # positive control: the module exists

    def kept(profile: str) -> set[str]:
        manifest = load_profile(profile, validate=False)
        return Walk(("agent_runtime.realm_sync", "agent_runtime.realm_kit", "agent_runtime.realm_git"), manifest.switched_off_modules, index, {"agent_runtime"}).kept

    desktop = kept("bundled-desktop")
    assert "agent_runtime.realm_git.git_binary" in desktop  # positive control: the walk reached the backends
    assert not [m for m in desktop if m.startswith("agent_runtime.realm_git.git_dulwich")]
    assert "agent_runtime.realm_git.git_dulwich" in kept("bundled-phone")
    assert "realm-sync-pure" not in load_profile("bundled-desktop", validate=False).packaging_extras


def test_every_bundle_exclusion_states_its_reason():
    parse_manifest(_raw(packaging={"excluded_data": {"site-packages/x/data": "why"}}))  # positive control
    with pytest.raises(ProfileManifestError, match="non-empty reasons"):
        parse_manifest(_raw(packaging={"excluded_data": {"site-packages/x/data": " "}}))


@pytest.mark.parametrize("profile", [PROFILE, "bundled-phone"])
def test_bundled_plugins_name_real_plugin_directories(profile):
    from pathlib import Path

    manifest = load_profile(profile)
    plugins = Path(__file__).resolve().parents[2] / "plugins"
    assert manifest.packaging_plugins
    assert [p for p in manifest.packaging_plugins if not (plugins / p).is_dir()] == []


@pytest.mark.parametrize("profile", [PROFILE, "bundled-phone"])
def test_packaging_modules_name_real_modules(profile):
    """Every closure root and switched-off prefix names a first-party module in this tree."""
    from scripts.bundle_profile_closure import module_index

    manifest = load_profile(profile)
    index = module_index(plugins=manifest.packaging_plugins)  # as the walk names them: plugins.eternia_harness
    missing = [
        name for name in (*manifest.packaging_roots, *manifest.switched_off_modules)
        if not any(m == name or m.startswith(name + ".") for m in index)
    ]
    assert not missing


@pytest.mark.parametrize("profile", [PROFILE, "bundled-phone"])
def test_every_harness_skill_source_ships_in_the_bundle(profile):
    """A realm pull installs every harness skill from ``harness_skill_source_root()``, so each skill's
    source must lie under a resource the profile ships (RT-PHONE-BUNDLE-LEAVES-OUT-THE-HARNESS-SKILLS-A-REALM-PULL-INSTALLS:
    the phone bundle left them out and Pull realm failed handler_failed)."""
    from pathlib import Path

    from agent_runtime.skills import HARNESS_SKILLS, harness_skill_source

    root = Path(__file__).resolve().parents[2]
    shipped = [root / r for r in load_profile(profile).packaging_resources]
    assert HARNESS_SKILLS
    unshipped = [
        skill for skill in sorted(HARNESS_SKILLS)
        if not any(harness_skill_source(skill).is_relative_to(r) for r in shipped)
    ]
    assert unshipped == []


# -- refused routes -----------------------------------------------------------------------------


def _local_models_app(gated: bool):
    from fastapi import FastAPI

    from hermes_cli.web_routers import local_models

    app = FastAPI()
    app.include_router(local_models.router)
    if gated:
        from agent_runtime.install_roots import install_route_gate

        install_route_gate(app, load_profile(PROFILE))
    return app


def _code(response):
    try:
        return response.json().get("code")
    except ValueError:
        return None


def test_switched_off_download_route_refuses():
    from starlette.testclient import TestClient

    # Positive control: ungated, the same request reaches upstream's handler.
    with TestClient(_local_models_app(gated=False)) as client:
        assert _code(client.post("/api/local-models/download/pause", json={})) != "disabled_by_profile"

    with TestClient(_local_models_app(gated=True)) as client:
        for method, path in (("post", "/api/local-models/download"), ("get", "/api/local-models/catalog"),
                             ("post", "/api/local-models/download/pause"),
                             ("post", "/api/local-models/quickstart")):
            response = getattr(client, method)(path, json={}) if method == "post" else client.get(path)
            assert response.status_code == 404, path
            assert response.json()["code"] == "disabled_by_profile", path
            assert response.json()["feature"] == "model_downloads"
        # A route the profile keeps (engine install / job status) is not refused.
        assert _code(client.get("/api/local-models/jobs")) != "disabled_by_profile"


def test_gate_refuses_to_install_over_a_missing_route():
    from fastapi import FastAPI

    from agent_runtime.install_roots import RouteGateError, install_route_gate

    with pytest.raises(RouteGateError, match="name no mounted route"):
        install_route_gate(FastAPI(), load_profile(PROFILE))


def test_the_cpu_speech_pack_keeps_only_what_the_numpy_preprocessors_read():
    """Mutation: widen the onnx-asr globs to ``preprocessors/data/*`` -> the positive controls go
    red (``fbanks.npz`` holds both engines' mel filterbanks; the 16 kHz resamplers load at model
    start); drop the ``whisper*`` entry -> the Whisper graphs ship unused."""
    from scripts.bundles.bundle_files import _excluded

    excluded = load_profile(PROFILE).excluded_data
    for dropped in ("nemo128.onnx", "whisper80.onnx", "whisper128_conv.onnx"):
        assert _excluded(f"site-packages/onnx_asr/preprocessors/data/{dropped}", excluded), dropped
    for kept in ("fbanks.npz", "resample_8_16.onnx", "resample_48_16.onnx"):
        assert not _excluded(f"site-packages/onnx_asr/preprocessors/data/{kept}", excluded), kept


def test_the_speech_pack_runs_whisper_on_onnx_asr_and_ships_no_ctranslate2():
    """Owner ruling 2026-09-29: Whisper runs on onnxruntime, so the speech pack carries no
    ctranslate2 (and with it no Intel OpenMP) and no faster-whisper. The pack's closure is taken
    from ``uv.lock`` through the packager's own graph. Mutation: put ``stt-whisper`` back in the
    pack's extras -> red; positive control: onnx-asr and onnxruntime are in the closure."""
    from scripts.bundle_profile_closure import Graph, _lock, declared

    manifest = load_profile(PROFILE)
    _, extras = declared()
    roots = set().union(*(extras[extra] for extra in manifest.packaging_packs["speech"]))
    closure = Graph(_lock(), placeholders=manifest.placeholder_distributions).closure(roots)
    assert {"onnx-asr", "onnxruntime", "numpy"} <= closure
    assert not {"ctranslate2", "faster-whisper", "av", "tokenizers"} & closure


def test_each_provider_sdk_the_wheel_omits_ships_as_its_own_pack():
    """Owner ruling 2026-10-15: one pack per provider SDK, never in the wheel. Each provider
    pack carries exactly one extra, its SDK is in the pack's closure and NOT the core's, and
    each extra the dependency report can name (``_PM_EXTRA_FOR_DISTRIBUTION``) that the core
    omits has a pack. Mutation: move ``bedrock`` into ``packaging.extras`` -> red (boto3 in the
    core); positive control: the speech pack is not a provider pack."""
    from agent_runtime.providers.runtime_environment import _PM_EXTRA_FOR_DISTRIBUTION
    from scripts.bundle_profile_closure import Graph, _lock, declared

    manifest = load_profile(PROFILE)
    base, extras = declared()
    graph = Graph(_lock(), placeholders=manifest.placeholder_distributions)
    core = graph.closure(set(base) | set().union(*(extras[e] for e in manifest.packaging_extras)))
    providers = {name: pack for name, pack in manifest.packaging_packs.items() if name.startswith("provider-")}
    assert "speech" not in providers
    # provider-mistral was dropped (owner ruling 2026-10-16): no dependency row reaches it.
    assert {pack for extras_ in providers.values() for pack in extras_} == {
        "bedrock", "vertex", "azure-identity"}
    for name, (extra,) in providers.items():
        assert name == f"provider-{extra}"
        added = graph.closure(core | set(extras[extra])) - core
        sdk = {"bedrock": "boto3", "vertex": "google-auth", "azure-identity": "azure-identity"}[extra]
        assert sdk in added, (name, sorted(added))
    omitted = {extra for extra in _PM_EXTRA_FOR_DISTRIBUTION.values() if extra not in manifest.packaging_extras}
    assert omitted <= {extra for (extra,) in providers.values()}


def test_the_closure_report_walks_enclosing_packages(monkeypatch):
    """The report walks the way the packager does (``parents=True``), so its counts
    include what a kept module's package ``__init__`` imports."""
    from scripts import bundle_profile_closure as closure_script

    seen = {}

    def fake_closure(profile, **kwargs):
        seen.update(kwargs)
        raise SystemExit(0)

    monkeypatch.setattr(closure_script, "closure", fake_closure)
    with pytest.raises(SystemExit):
        closure_script.main(["--no-boot"])
    assert seen == {"boot": False, "parents": True}


# -- local_models.downloads: the Launcher is the one model downloader --------------------------------


def _downloads(value):
    """Write ``local_models.downloads`` into the hermetic home's config (None = absent)."""
    import os
    from pathlib import Path

    from agent_runtime.vocabulary import yaml_io

    home = Path(os.environ["HERMES_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    data = {} if value is None else {"local_models": {"downloads": value}}
    (home / "config.yaml").write_text(yaml_io.dump(data), encoding="utf-8")


@pytest.mark.parametrize("profile", ["bundled-desktop", "bundled-phone"])
def test_both_bundled_profiles_switch_model_downloads_off(profile):
    from agent_runtime.install_roots import FEATURE, MODEL_DOWNLOAD_ROUTES

    manifest = load_profile(profile)
    assert manifest.config["local_models.downloads"] is False
    assert manifest.refused_routes.feature == FEATURE
    assert frozenset(manifest.refused_routes.paths) == MODEL_DOWNLOAD_ROUTES


def test_the_serve_loop_goes_offline_when_downloads_are_off(monkeypatch):
    import io

    from agent_runtime.serve_process.session import serve_loop

    monkeypatch.setenv("HF_HUB_OFFLINE", "set-so-teardown-restores-absence")
    monkeypatch.delenv("HF_HUB_OFFLINE")
    _downloads(None)  # positive control: absent = today's behaviour, the Hub stays reachable
    assert serve_loop(iter(()), io.StringIO(), dispatch=lambda *_a, **_k: None) == 0
    assert "HF_HUB_OFFLINE" not in __import__("os").environ
    _downloads(False)
    assert serve_loop(iter(()), io.StringIO(), dispatch=lambda *_a, **_k: None) == 0
    assert __import__("os").environ["HF_HUB_OFFLINE"] == "1"


def test_a_host_chosen_offline_value_is_kept(monkeypatch):
    from agent_runtime.install_roots import apply_model_download_switch

    _downloads(False)
    environ = {"HF_HUB_OFFLINE": "0"}
    assert apply_model_download_switch(environ) is True
    assert environ == {"HF_HUB_OFFLINE": "0"}
    environ = {}
    assert apply_model_download_switch(environ) is True and environ == {"HF_HUB_OFFLINE": "1"}


def _harness_dashboard_app(monkeypatch):
    """Mount the harness plugin's dashboard API module the way upstream's
    ``_mount_plugin_api_routes`` does: imported while ``hermes_cli.web_server.app`` exists."""
    import importlib.util
    import sys
    import types
    from pathlib import Path

    from fastapi import FastAPI
    from hermes_cli.web_routers import local_models

    app = FastAPI()
    app.include_router(local_models.router)
    monkeypatch.setitem(sys.modules, "hermes_cli.web_server", types.SimpleNamespace(app=app))
    path = Path(__file__).resolve().parents[2] / "plugins/eternia-harness/dashboard/plugin_api.py"
    spec = importlib.util.spec_from_file_location("eternia_harness_plugin_api_under_test", path)
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    return app


def test_the_harness_dashboard_refuses_model_downloads_when_they_are_off(monkeypatch):
    from starlette.testclient import TestClient

    _downloads(True)  # positive control: on, the same request reaches upstream's handler
    with TestClient(_harness_dashboard_app(monkeypatch)) as client:
        assert _code(client.get("/api/local-models/catalog")) != "disabled_by_profile"

    _downloads(False)
    with TestClient(_harness_dashboard_app(monkeypatch)) as client:
        for method, path in (("get", "/api/local-models/catalog"), ("post", "/api/local-models/download"),
                             ("get", "/api/local-models/search"), ("post", "/api/local-models/quickstart")):
            response = getattr(client, method)(path, json={}) if method == "post" else client.get(path)
            assert response.status_code == 404, path
            assert response.json()["code"] == "disabled_by_profile", path
            assert response.json()["key"] == "local_models.downloads"
        # The engine install / job status the Launcher still drives is not refused.
        assert _code(client.get("/api/local-models/jobs")) != "disabled_by_profile"


def test_the_model_download_gate_refuses_to_install_over_a_renamed_route(monkeypatch):
    from fastapi import FastAPI

    from agent_runtime.install_roots import model_downloads
    from agent_runtime.install_roots import RouteGateError

    _downloads(False)
    monkeypatch.setattr(model_downloads, "MODEL_DOWNLOAD_ROUTES", model_downloads.MODEL_DOWNLOAD_ROUTES | {"/api/local-models/gone"})
    with pytest.raises(RouteGateError, match="name no mounted route"):
        model_downloads.gate_model_download_routes(FastAPI())


def test_the_pool_scope_is_an_enum_the_phone_declares_and_the_desktop_defaults():
    """Plan bundled-phone-pool-2026-10-22 S1: ``packaging.pool`` says what the packager's pool phase
    installs. The phone installs its closure, the desktop the whole export (absent = EXPORT), and a
    value outside the Enum is refused naming it.

    Killing mutation: read ``packaging.pool`` as a bare string -> the ``is PoolScope.CLOSURE`` red."""
    from agent_runtime.install_roots import PoolScope

    assert load_profile("bundled-phone").packaging_pool is PoolScope.CLOSURE
    assert load_profile("bundled-desktop").packaging_pool is PoolScope.EXPORT
    with pytest.raises(ProfileManifestError, match="packaging.pool must be one of export, closure: got 'everything'"):
        parse_manifest({"schema_version": 1, "profile": "p", "packaging": {"pool": "everything"}}, validate=False)


def test_the_phone_leaves_out_the_data_only_its_switched_off_features_read():
    """The TUI catalogs, the wake-word model and NeuTTS's reference voice do not ship on a phone; the core
    catalogs do (RT-PHONE-ENGINE-BUNDLE-FITS-THE-DOWNLOAD-LIMIT).
    Mutation: drop ``app/locales/*.tui.yaml`` from bundled-phone.yaml's excluded_data -> red."""

    from scripts.bundles.bundle_files import _excluded

    phone = load_profile("bundled-phone").excluded_data
    for rel in ("app/locales/de.tui.yaml", "app/speech/wake_word/wakewords/hey_hermes.tflite", "app/speech/synthesis/neutts_samples/jo.wav"):
        assert _excluded(rel, phone), rel
    assert not _excluded("app/locales/de.yaml", phone) and not _excluded("app/locales/en.yaml", phone)
    assert not _excluded("app/locales/de.tui.yaml", load_profile("bundled-desktop").excluded_data)
