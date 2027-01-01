"""Upstream's boundary lint over the fork's tree: nothing rises above upstream's baseline but the sites named here."""

import json

import pytest

from scripts import boundary_lint as lint

_THE_KEY_FILE = "the key file may be kept in the system's own store, which only this door opens"
#: ``rule: site``, how many, and why it is no mend. A site that is gone is taken out here.
OURS = {
    ("module_to_core", "plugins/platforms/photon/auth.py agent_runtime.secret_files.secret_files"): (2, _THE_KEY_FILE),
    ("module_to_core", "plugins/web/openai_native/provider.py agent_runtime.secret_files.secret_files"): (1, _THE_KEY_FILE),
    ("signature_probe", "agent_runtime/providers/key_addresses.py inspect.getattr_static"): (
        2, "a client that fetches its key keeps the step in a private field; a plain read runs a stand-in client's refusal"),
}


@pytest.mark.timeout(600)  # every module of the tree is read
def test_boundary_sites_are_upstreams_or_named_here():
    found, baseline = lint.tally(lint.collect()), lint.read_baseline()
    counted = {(rule, site): found[rule].get(site, 0) for rule, site in OURS}
    assert counted == {site: count for site, (count, _why) in OURS.items()}
    for (rule, site), (count, _why) in OURS.items():
        baseline[rule][site] = baseline[rule].get(site, 0) + count
    assert not (rises := lint.regressions(found, baseline)), "New boundary sites:\n" + json.dumps(rises, indent=1)
