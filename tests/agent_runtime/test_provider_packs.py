"""Provider packs: which pack carries a missing provider SDK, and loading one without a restart.

OWNER RULING 2026-10-15: the bundled Eternia Harness ships no Bedrock / Vertex / Azure
identity SDK; each is a pack per release (the Mistral pack was dropped 2026-10-16) the Launcher downloads only when the
user signs in to that provider. The runtime reports the pack and never installs.
"""

from __future__ import annotations

import importlib
import os
import sys

import pytest

from agent_runtime.providers import dependencies as deps
from agent_runtime.providers import packs as provider_packs
from agent_runtime.providers import ProviderRefused
from agent_runtime.install_roots.engine_door import ENGINE_PACKS_ENV
import agent_runtime.providers.runtime_environment as runtime_environment
from tests.agent_runtime.engine_packs import COMMIT, PACKS, engines  # noqa: F401  (fixture)



@pytest.fixture
def bundled(engines, monkeypatch):  # noqa: F811
    monkeypatch.setattr(provider_packs, "_APP_DIR", engines.app)
    monkeypatch.setattr(deps, "_sdk_free", lambda: False)
    monkeypatch.setattr(deps, "_supported", lambda extra: True)
    return engines


def test_a_checkout_has_no_packs():
    """The Developer Edition runs from a checkout, whose root is not ``app/``: it installs extras."""
    assert provider_packs.bundle_packs() == (None, {})
    assert provider_packs.pack_for_extra("bedrock") is None


def test_the_pack_carrying_an_extra_is_named_from_the_bundle_record(bundled):
    """Killing mutation: drop the ``PROVIDER_PACK_PREFIX`` filter -> ``stt-onnx`` answers ``speech``."""
    assert provider_packs.pack_for_extra("bedrock") == {"name": "provider-bedrock", "commit": COMMIT}
    assert provider_packs.pack_for_extra("stt-onnx") is None
    assert provider_packs.pack_for_extra("mistral") is None
    assert provider_packs.pack_for_extra(None) is None


def test_a_bundle_reports_the_pack_and_offers_no_install(bundled, monkeypatch):
    """Killing mutation: report ``installable`` without the ``not bundled`` term -> anthropic is offered."""
    monkeypatch.setattr(runtime_environment, "missing_runtime_packages_for",
                        lambda *, provider=None, **_: {"bedrock": ["boto3"], "anthropic": ["anthropic"]}.get(provider, []))
    rows = {row["provider"]: row for row in deps.provider_dependency_report()["providers"]}
    assert rows["bedrock"] == {"provider": "bedrock", "missing": ["boto3"], "extra": "bedrock",
                               "installable": False, "pack_available": True,
                               "pack": {"name": "provider-bedrock", "commit": COMMIT}, "needed_when": None}
    # Positive control: a missing SDK no pack carries is neither installable nor pack-backed.
    assert (rows["anthropic"]["installable"], rows["anthropic"]["pack_available"]) == (False, False)


def test_a_bundle_offers_the_azure_identity_pack_for_entra_id(bundled, monkeypatch):
    """Owner ruling 2026-10-16: the provider-azure-identity pack is reported on the azure-foundry
    row (``needed_when: {auth_mode: entra_id}``). Killing mutation: drop the mode rows from
    ``provider_dependencies._requirement_rows`` -> no azure-foundry row, red. Positive control:
    the bundle record without that pack reports the row with no pack."""
    monkeypatch.setattr(runtime_environment, "missing_runtime_packages_for",
                        lambda *, provider=None, auth_mode=None, **_:
                        ["azure-identity"] if (provider, auth_mode) == ("azure-foundry", "entra_id") else [])

    def report(packs):
        bundled.bundled(packs)
        return {row["provider"]: row for row in deps.provider_dependency_report()["providers"]}

    row = report({**PACKS, "provider-azure-identity": ["azure-identity"]})["azure-foundry"]
    assert row == {"provider": "azure-foundry", "missing": ["azure-identity"], "extra": "azure-identity",
                   "installable": False, "pack_available": True,
                   "pack": {"name": "provider-azure-identity", "commit": COMMIT},
                   "needed_when": {"auth_mode": "entra_id"}}
    assert report(PACKS)["azure-foundry"]["pack"] is None  # positive control


def test_a_bundle_refuses_the_install_and_names_the_pack(bundled, monkeypatch):
    monkeypatch.setattr(runtime_environment, "missing_runtime_packages_for",
                        lambda *, provider=None, **_: ["boto3"])
    with pytest.raises(ProviderRefused) as refused:
        deps.install_provider_dependency("bedrock", extend=lambda reqs: pytest.fail("a bundle installed"))
    assert (refused.value.reason, refused.value.data["pack"]) == ("pack_required", "provider-bedrock")


def test_an_unpacked_pack_imports_without_a_restart(bundled):
    site = bundled.install("provider-bedrock", {"w_sdk.py": "ANSWER = 42\n"})
    with pytest.raises(ImportError):
        importlib.import_module("w_sdk")
    assert provider_packs.activate_pack(str(site)) == {
        "pack": "provider-bedrock", "site_packages": str(site), "activated": True}
    assert importlib.import_module("w_sdk").ANSWER == 42
    assert os.environ[ENGINE_PACKS_ENV] == str(site)
    assert provider_packs.activate_pack(str(site))["activated"] is False
    assert os.environ[ENGINE_PACKS_ENV] == str(site)


def test_a_pack_that_is_not_what_this_bundle_shipped_is_refused_and_its_repaired_copy_is_taken(bundled):
    unknown = bundled.install("provider-azure-identity", {"w_sdk.py": ""})  # not a pack this bundle offers
    other = bundled.install("provider-bedrock", {"w_sdk.py": "ANSWER = 41\n"})
    repaired = bundled.install("provider-bedrock", {"w_sdk.py": "ANSWER = 42\n"}, "2-cd")
    for site, reason in ((unknown, "pack_unknown"), (other, "pack_damaged")):
        with pytest.raises(ProviderRefused) as refused:
            provider_packs.activate_pack(str(site))
        assert (refused.value.reason, os.environ[ENGINE_PACKS_ENV], str(site) in sys.path) == (reason, "", False)
    # MUTATION: keep the refused one (no ``forget``) and the repaired one is refused as a second copy.
    assert provider_packs.activate_pack(str(repaired))["activated"] and importlib.import_module("w_sdk").ANSWER == 42


def test_a_second_copy_of_an_engine_is_refused_before_anything_changes(bundled):
    """Known by the name in its record: a repaired copy stands in a folder of another name."""
    first, again = (bundled.install("speech", {"w_engine.py": ""}, attempt) for attempt in ("1-ab", "2-cd"))
    provider_packs.activate_pack(str(first))
    before = list(sys.path), os.environ[ENGINE_PACKS_ENV]
    with pytest.raises(ProviderRefused) as refused:
        provider_packs.activate_pack(str(again))
    assert (refused.value.reason, refused.value.data) == ("pack_copy_in_use", {"pack": "speech"})
    assert (sys.path, os.environ[ENGINE_PACKS_ENV]) == before
    assert provider_packs.activate_pack(str(first))["activated"] is False
    assert provider_packs.engines_here() == ({"speech": str(first)}, {}, {})


def test_of_two_copies_handed_in_at_a_start_only_the_first_counts(bundled, monkeypatch):
    first, again = (bundled.install("speech", {"w_engine.py": ""}, attempt) for attempt in ("1-ab", "2-cd"))
    other = bundled.install("provider-vertex", {"w_vertex.py": ""})
    monkeypatch.setenv(ENGINE_PACKS_ENV, os.pathsep.join(map(str, (first, again, other))))
    provider_packs.join_engine_packs()
    assert provider_packs.engines_here() == ({"speech": str(first), "provider-vertex": str(other)}, {}, {})
    assert os.environ[ENGINE_PACKS_ENV] == os.pathsep.join(map(str, (first, other)))  # what a child gets


def test_activation_outside_a_bundle_or_of_a_missing_folder_is_refused(bundled, tmp_path):
    for path in (str(tmp_path / "absent"), "relative/site-packages"):
        with pytest.raises(ProviderRefused) as refused:
            provider_packs.activate_pack(path)
        assert refused.value.reason == "pack_not_found"
    (bundled.app.parent / "bundle-manifest.json").unlink()
    with pytest.raises(ProviderRefused) as refused:
        provider_packs.activate_pack(str(tmp_path))
    assert refused.value.reason == "not_a_bundle"


def test_the_activate_method_answers_a_frame_and_has_the_chats_process_looked_at(bundled, monkeypatch):
    from agent_runtime import serve
    from agent_runtime.rpc_methods import provider as family

    looks = []
    monkeypatch.setattr(serve, "renew_session_owner_soon", looks.append, raising=False)
    site = bundled.install("provider-vertex", {"w_sdk.py": ""})
    frame = family._runtime_provider_pack_activate(1, {"site_packages": str(site)})
    assert frame["result"]["pack"] == "provider-vertex" and len(looks) == 1
    assert family._runtime_provider_pack_activate(1, {"site_packages": str(site)})["result"]["activated"] is False
    assert len(looks) == 1  # nothing changed
    missing = family._runtime_provider_pack_activate(2, {})
    assert missing["error"]["data"]["reason"] == "site_packages_required"
