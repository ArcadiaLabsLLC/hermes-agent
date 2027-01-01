"""The phone bundle's REAL closure and profile gate, over the real profile and the real tree
(RT-PHONE-PACKAGER-TESTS-NEVER-RUN-THE-REAL-CLOSURE).

The packager and gate tests beside this file pin pure decisions over stubbed plans, so the phone
build broke unseen for 25 days (``RT-PHONE-BUNDLE-NEEDS-TWO-LIBRARIES-IT-LEAVES-OUT``: upstream
modules the phone keeps imported pydantic / fastapi unguarded). Here nothing is stubbed: the
gate (``scripts/bundle_profile_gate.py::gate``) walks ``bundled-phone`` once and plans each of its
``packaging.targets`` with the packager's own closure facts (``scripts/bundle_profile_closure.py``
``WalkFacts`` / ``GraphFacts``, the ones ``bundle_profile_package.py``'s seed plan refuses with).

Two holds:

* a closure refusal on any phone target is a red at once (the packager would exit 1);
* the gate's findings, per kind, sit under :data:`CEILING`, a shrink-only ratchet: a new refusal
  is a red, and a fixed one is a red until its count here is lowered (never raised; the work list
  is the gate's own ``--markdown`` report).

Measured 2026-11-16 on the Linux box: the module fixture runs the gate in 1m54s, in 15 s once
the file reads are kept, ``scripts/bundles/kept_reads.py`` (``closure()`` per target took 5m23s cold before the gate shared one walk).
"""

from __future__ import annotations

from collections import Counter

import pytest

from agent_runtime.install_roots import load_profile

PROFILE = "bundled-phone"

#: The gate's one real walk runs in the first test's setup (15 s, 90 s when no file read is kept; the runner's per-test
#: default is 60s). Under the runner's 300s per-file cap.
pytestmark = pytest.mark.timeout(150)

#: Shrink-only: the gate's findings per kind over every phone target, read 2026-11-16 once the
#: phone closure built again (the 2 ``closure`` findings gone). Lower a number when a refusal is
#: fixed; never raise one — a new refusal is fixed, or switched off in the profile.
#: ``lazy_unshipped`` (RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS, read 2026-11-21 once the
#: profile shipped ``hermes_cli.local_runtime.recovery``): a lazy, unguarded import in a shipped module of a
#: module the phone does not ship — an ImportError when the line runs. Each is judged (the profile's
#: ``packaging.forced_modules``, its feature's switch, or a seam) and the count lowered; never raised.
#: Killing mutation: drop ``recovery`` from ``bundled-phone.yaml``'s ``forced_modules`` -> 375 > 374, red.
#: 375 -> 374 (RT-FU-THE-PHONE-GATE-JUDGES-THE-CODE-BEHIND-A-PHONE-AGENTS-FILE-TOOLS): the phone file tools ship
#: through the embedded entry, and with them ``tools.builtin.files.v4a``, which ``generated_tree_teach`` imports lazily.
#: Hermes v0.23.6 merge (owner 2026-12-03: never raised): its new pydantic / aiohttp / rich imports, pins and spawn
#: sites were cut out of the phone path (profile switches, placeholders, spawn stand-ins). 374 -> 355: the Webapp's
#: browser credential, its socket grants and listener switched off, which had forced the whole web server in.
#: 22 -> 21: tools.plugin_guard's spawn site left the tree. ``browser`` counts upstream's ``browser.*`` package.
#: 353 -> 344: the walk honors profile switches at the actual import sites. Work RPCs, the
#: batch dispatcher, managed llama setup and desktop serve replacement leave the phone plan.
#: 21 -> 17: the current fork's spawn sites have shrunk since the last ceiling update.
#: Upstream v1.0.7 merge (RT-PKG-THE-PHONE-BUNDLE-GATE-IS-UNDER-ITS-SHRINK-ONLY-CEILING-AGAIN-AFTER-V1-0-7, never raised):
#: 344 -> 343 and 17 -> 13: the phone ships the small upstream modules kept code now imports at module level,
#: switches off the new desktop surfaces it reaches lazily, and answers the new spawn sites with stand-ins. Killing
#: mutation: drop the ``hermes_cli.version_info._git`` stand-in -> subprocess_call 14 > 13, red.
#: 343 -> 340 and ``pinned`` 2 -> 0: the gate reads platform branches as a phone runs them (it read Windows's), the
#: loop's placeholders answer the names v1.0.7 binds, and the git-worktree and preview-pane modules leave. Killing
#: mutations: drop ``build_subprocess_env`` from ``loop_tool_lifecycles`` -> closure 1; skip ``walking_for`` -> native 2.
CEILING = {
    "browser": 9,
    "lazy_unshipped": 340,
    "subprocess_call": 13,
}


@pytest.fixture(scope="module")
def phone_gate() -> dict:
    from scripts.bundle_profile_gate import gate
    from scripts.bundles.kept_reads import kept_reads

    with kept_reads():
        return gate(PROFILE)


def test_the_gate_plans_every_phone_target_the_profile_names(phone_gate):
    targets = load_profile(PROFILE).packaging_targets
    assert len(targets) >= 2
    assert sorted(phone_gate["targets"]) == sorted(targets)


def test_no_phone_target_refuses_its_closure(phone_gate):
    """An omitted library (pydantic, fastapi, …) imported unguarded by a kept module refuses here."""
    refused = [(target, finding["subject"]) for target, row in phone_gate["targets_detail"].items()
               for finding in row["findings"] if finding["kind"] == "closure"]
    assert refused == []


def test_no_phone_ships_the_bots_part_nor_a_library_it_talks_to_a_chat_app_with(phone_gate):
    """python-telegram-bot is LGPL: the owner's ruling is for desktop installs only. MUTATION: take the ``runs_here``
    question out of the harness plugin's ``guests_words_result`` -> red."""
    from scripts import bundle_profile_closure as closure
    from scripts.bundles.absence_check import never_on_a_phone
    from scripts.bundles.kept_reads import kept_reads

    manifest = load_profile(PROFILE)
    with kept_reads(), closure.walking_for(manifest.packaging_targets):
        assert never_on_a_phone(*closure.profile_walk(manifest, parents=True)) == []
    for row in phone_gate["targets_detail"].values():
        assert "httpx" in row["shipped"]
        assert not {"python-telegram-bot", "discord-py", "slack-bolt", "slack-sdk"} & set(row["shipped"])


def test_the_gates_findings_stay_under_their_shrink_only_ceiling(phone_gate):
    counts = dict(Counter(finding["kind"] for finding in phone_gate["refusals"]))
    over = {kind: (n, CEILING.get(kind, 0)) for kind, n in counts.items() if n > CEILING.get(kind, 0)}
    assert over == {}, f"new phone gate refusals (count, ceiling): {over}"
    under = {kind: (counts.get(kind, 0), n) for kind, n in CEILING.items() if counts.get(kind, 0) < n}
    assert under == {}, f"refusals fixed — lower CEILING to the count (count, ceiling): {under}"
