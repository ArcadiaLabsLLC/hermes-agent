"""The bundled-desktop closure carries the namespace machinery (row RT-NAMESPACE-IN-BUNDLE-CLOSURE)
and omits its Developer Edition half (row RT-NAMESPACE-SEED-HIRED-INSTANCES).

Players run the bundled edition, never the Developer Edition (owner 2026-10-19, plan §2.7): a
bundle without the resolver ignores ``HERMES_NAMESPACE`` and every launcher profile writes the base
root, and without ``hermes namespace probe`` the launcher's pre-spawn check cannot tell. The proof is
the packager's own plan (``scripts/bundles/plan.py::first_party_plan``) over the real
profile — what the bundle ships — not a read of the YAML.
"""

from __future__ import annotations

import pytest

from agent_runtime.install_roots import load_profile
from scripts.bundles.plan import first_party_plan

NAMESPACE_MODULES = {
    "hermes_cli.fork_install.namespace_bootstrap",  # the resolver main.py runs before any hermes import
    "hermes_cli.fork_install.qa_provider_pool",  # the QA provider pool the resolver binds
    "agent_runtime.install_roots.namespace_layout",  # the id rules and layout the resolver applies
    "hermes_cli.namespace_cmd",  # `hermes namespace probe | list | reset | delete` (+ the dev-only refusals)
    "agent_runtime.install_roots.namespace",  # the store-root isolation gate
    "agent_runtime.install_roots.namespace_admin",  # the admin verbs
    "agent_runtime.install_roots.namespace_manifest",  # the store shape guard the bootstrap and probe read
}
#: Developer Edition only (owner 2026-10-19): the code that carries instances and chats between
#: namespaces is not in a player's bundle at all — not merely refused.
DEV_ONLY_MODULES = {
    "agent_runtime.install_roots.namespace_seed",
    "agent_runtime.install_roots.namespace_seed.seed",
    "agent_runtime.install_roots.namespace_seed.instances",
}


@pytest.fixture(scope="module")
def shipped() -> set[str]:
    """What the packager ships for the bundled desktop: its own plan (kept + forced + parents)."""
    modules, _forced, _index = first_party_plan(load_profile("bundled-desktop"))
    return modules


@pytest.mark.timeout(300)  # the desktop walk (~65 s cold, like the phone walk's ~40 s)
def test_the_bundled_desktop_closure_ships_the_namespace_machinery(shipped: set[str]):
    assert "hermes_cli.main" in shipped  # positive control: the walk reached the serve entry
    assert NAMESPACE_MODULES - shipped == set()


@pytest.mark.timeout(300)
def test_the_bundled_desktop_closure_omits_the_seed_and_session_import(shipped: set[str]):
    """Red when a dev-only module is kept (no switch-off) or forced in (an unguarded import of it)."""
    assert DEV_ONLY_MODULES & shipped == set()


def test_the_dev_only_modules_exist_so_their_absence_is_not_vacuous():
    from scripts.bundle_profile_closure import module_index

    assert DEV_ONLY_MODULES <= set(module_index())



#: RT-PHONE-NAMESPACE-DELETE-BEFORE-SERVE (S4): the phone host deletes a removed account's namespace in
#: its own interpreter before the embedded serve starts, so the phone bundle carries the verb.
PHONE_NAMESPACE_MODULES = {
    "agent_runtime.install_roots.namespace_admin",
    "agent_runtime.install_roots.namespace_layout",
    "hermes_cli.fork_install.namespace_bootstrap",
    "agent_runtime.install_roots.namespace_manifest",
    "agent_runtime.vocabulary.file_locks",
}
PHONE_SWITCHED_OFF = ("agent_runtime.install_roots.serve_liveness", "agent_runtime.serve.registry.instance_row", "agent_runtime.install_roots.serve_listing",
                "agent_runtime.serve.registry.prune", "agent_runtime.serve.registry.end_records", "agent_runtime.serve.socket.serve_socket")


@pytest.mark.timeout(300)
def test_the_phone_closure_keeps_the_namespace_delete_and_it_needs_no_daemon_module():
    """Red when the phone walk leaves ``namespace_admin`` out (the entry's lazy import dropped), or when
    ``namespace_admin`` reaches the switched-off serve registry / socket lane unguarded: the delete runs
    before ``EmbeddedServe.start`` mounts anything, so such an import would fail on the phone. (Other
    kept modules reach them lazily and unguarded today; those run only inside a started serve.)"""
    from scripts.bundle_profile_closure import profile_walk

    walk, _index = profile_walk(load_profile("bundled-phone"), parents=True)
    assert "hermes_cli.harness_parts.serve.in_memory" in walk.kept  # positive control: the phone entry
    assert PHONE_NAMESPACE_MODULES - walk.kept == set()
    assert walk.unguarded_into_pruned  # positive control: the walk records unguarded edges at all
    edges = [e for e in walk.unguarded_into_pruned
             if e["module"] == "agent_runtime.install_roots.namespace_admin" and e["target"].startswith(PHONE_SWITCHED_OFF)]
    assert edges == []
    assert {m for m in walk.pinned if m.startswith(PHONE_SWITCHED_OFF)} == set()
