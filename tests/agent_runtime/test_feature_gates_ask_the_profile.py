"""A feature gate asks the installed profile, never module presence alone.

RT-FU-A-PHONE-RUNS-A-FEATURE-ONLY-WHEN-ITS-PROFILE-SWITCHES-IT-ON: the phone ships switched-off modules kept
code imports unguarded (pinned: the ``agent_runtime.work.boards`` modules, ``agent_runtime.vocabulary.git_cmd``,
the batch dispatcher, ``agent_runtime.messaging.platforms``, ``agent_runtime.local_llm``,
``terminal_backends.process_registry``, ``hermes_cli.local_runtime``), so ``module_presence.shipped`` answers True
there and every gate that asked it started a feature the phone's profile switches off. ``module_presence.runs_here``
asks the profile (``installed_profile``, ``models``) first.

* The source gate refuses a presence probe (``shipped`` / ``find_spec``) naming a module either bundle profile
  switches off. It over-approximates (an import guard trips it too) and proves a negative: no such probe is
  left outside :data:`IMPORT_GUARDS`, each with its reason.
* Each moved gate is read under the phone's installed profile (this host's platform made a phone one).

Killing mutations (applied, red recorded, reverted — see the commit message):
* ``runs_here`` without its profile check -> ``test_runs_here_asks_the_profile_before_presence`` and every
  phone case below red;
* any moved gate back to ``shipped("<module>")`` -> ``test_no_feature_gate_probes_a_switched_off_module`` red,
  naming the site.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import installed_profile, module_presence

#: ``path|module`` -> why that presence probe is an import guard, not a feature gate. Shrink-only.
IMPORT_GUARDS: dict[str, str] = {}


@pytest.fixture
def phone(monkeypatch):
    """This install made the phone's: CPython's mobile platforms are what select the phone profile."""
    monkeypatch.setattr(installed_profile, "PHONE_PLATFORMS",
                        frozenset({*installed_profile.PHONE_PLATFORMS, sys.platform}))
    assert installed_profile.installed_profile_name() == installed_profile.PHONE_PROFILE


def test_the_models_reader_and_the_manifest_read_one_switched_off_list():
    from agent_runtime.install_roots import load_profile

    for name in (installed_profile.PHONE_PROFILE, installed_profile.DESKTOP_PROFILE):
        assert installed_profile.switched_off_modules(name) == load_profile(name, validate=False).switched_off_modules


def test_a_module_is_switched_off_only_by_the_installed_bundle_profile(monkeypatch):
    """Moved from ``test_bundled_toolsets`` with the reader (RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-
    BUNDLE-SHIPS (c)). Killing mutation: drop ``install_is_bundled``'s check -> the first assertion reds."""
    monkeypatch.setattr(installed_profile, "edition_bundled", lambda: False)
    monkeypatch.setattr(installed_profile, "PHONE_PLATFORMS", frozenset({"android", "ios"}))
    monkeypatch.setattr(installed_profile, "switched_off_modules", lambda _name: ("agent_runtime.work",))
    assert installed_profile.installed_switched_off("agent_runtime.work") is False  # a developer install
    monkeypatch.setattr(installed_profile, "edition_bundled", lambda: True)
    assert installed_profile.installed_switched_off("agent_runtime.work") is True
    assert installed_profile.installed_switched_off("agent_runtime.work.boards.store") is True
    assert installed_profile.installed_switched_off("agent_runtime.work_store") is False  # a sibling name


def test_runs_here_asks_the_profile_before_presence(phone):
    assert module_presence.shipped("agent_runtime.work.boards.service")  # the test runs in a full checkout
    assert not module_presence.runs_here("agent_runtime.work.boards.service")
    assert module_presence.runs_here("agent_runtime.shared_chats.workspace_chat_fold")  # not switched off: presence decides


def test_runs_here_on_a_developer_install_is_presence():
    assert module_presence.runs_here("agent_runtime.work.boards.service")
    assert not module_presence.runs_here("agent_runtime.no_such_module")


def _serve_start(monkeypatch) -> list[str]:
    from agent_runtime.work.boards.work_store import persona_turn
    from agent_runtime.serve_process import work_engine

    started: list[str] = []
    monkeypatch.setattr(persona_turn, "PersonaTurnExecutor", lambda **_: SimpleNamespace())
    def step(name):
        def run(session=None, *a, **k):
            # The row door is bound before the scheduler starts on it.
            if name == "start_serve_scheduler" and getattr(session, "start_row", None) is not None:
                started.append("engine")
            started.append(name)
        return run

    for name in ("start_serve_scheduler", "start_realmless_fold_ticker"):
        monkeypatch.setattr(work_engine, name, step(name))
    from agent_runtime.messaging import serve_lane

    monkeypatch.setattr(serve_lane, "start_messaging_bridge", lambda session: started.append("messaging"))
    work_engine.start_serve_work_engine(SimpleNamespace(serve_request_home=None, drain_state=None,
                                                         liveness_stop=None))
    return started


def test_a_phone_serve_start_builds_only_what_its_profile_runs(monkeypatch, phone):
    """The executor and engine start (chat goals ride them; the Work tick lists no workspace there); the
    messaging bridge does not."""
    assert _serve_start(monkeypatch) == ["engine", "start_serve_scheduler", "start_realmless_fold_ticker"]


def test_a_developer_serve_start_builds_every_step(monkeypatch):
    assert _serve_start(monkeypatch) == ["engine", "start_serve_scheduler",
                                         "start_realmless_fold_ticker", "messaging"]


def test_a_phone_registers_no_verb_of_a_feature_its_profile_switches_off(monkeypatch, phone):
    from agent_runtime.serve_methods.serve_rpc import method_manifest, registry
    from agent_runtime.rpc_methods import lazy_families

    monkeypatch.setattr(registry, "_METHODS", {})
    for ensure in (lazy_families.ensure_local_llama_methods, lazy_families.ensure_work_methods,
                   lazy_families.ensure_batch_methods, lazy_families.ensure_messaging_methods):
        ensure()
    assert registry._METHODS == {}
    manifest = method_manifest.manifest()
    for name in ("runtime.work.board_links", "runtime.work.link_board",
                 "runtime.work.unlink_board", "runtime.work.copy_spec", "runtime.operator.conversation.targets"):
        assert name not in manifest["methods"] and name not in manifest["params"]
    monkeypatch.setattr(installed_profile, "PHONE_PLATFORMS", frozenset({"android", "ios"}))  # positive control
    lazy_families.ensure_work_methods()
    assert "runtime.work.capabilities" in registry._METHODS
    assert "runtime.operator.conversation.targets" in registry._METHODS


def test_a_phone_asks_no_git_program(phone):
    from agent_runtime.install_roots import git_resolution, git_runs
    from agent_runtime.work import service

    assert service.git_shipped() is False
    assert git_runs() is False
    assert git_resolution().source == "not_shipped"


def test_a_phone_has_no_local_engine(phone):
    from agent_runtime.chat_turn import operator_turn_runtime
    from agent_runtime.local_llm import managed_local_floor

    assert operator_turn_runtime._local_engine_shipped() is False
    assert managed_local_floor.managed_local_marker() is None


def test_a_phone_refuses_managed_llama_before_opening_its_binding(monkeypatch, phone):
    from agent_runtime.local_llm import binding, provider
    from agent_runtime.local_llm.config import LocalLlamaError

    def unexpected_binding(**_):
        pytest.fail("managed llama binding ran in the phone profile")

    monkeypatch.setattr(binding, "get_manager", unexpected_binding)
    with pytest.raises(LocalLlamaError, match="switched off"):
        provider.resolve("preset")
    request = SimpleNamespace(provider="llamacpp", runtime_root=None)
    with pytest.raises(LocalLlamaError, match="switched off"), provider.turn_scope(request):
        pytest.fail("a managed llama turn ran in the phone profile")


def test_a_phone_lists_no_local_runtime_row(phone):
    from hermes_cli import inventory

    assert inventory._local_runtime_row(SimpleNamespace(current_provider="llamacpp")) is None
