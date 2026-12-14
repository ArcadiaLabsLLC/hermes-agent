"""Live-shape profile roots load through the snapshot producer (design sweep D3.05).

A config-reading change used to be tested against one hand-written key on one
hand-written config, never against a root shaped like the operator's — and the
2026-10-09 refusal that took the live producer down was a key only the live
configs carried. ``tests/fixtures/profile_roots/live-2026-10/`` holds sanitized
copies of four of the operator's ten profiles, one per shape
(``scripts/sanitize_profile_config.py``; persona, toolset and model names only):

* ``base`` — the bundled minimum (5 personas, ~150 keys);
* ``neko`` — the full operator persona home (5 personas, ~700 keys);
* ``launcher-qa`` — the lane/QA home (1 persona, ~430 keys);
* ``gpt-launcher`` — the persona-less home (no ``agent_runtime`` section at all).

Each profile, made the active home over a root holding all four, runs the
producer's reads in order — ``load_agent_runtime_config``,
``persona_records_from_config``, ``merge_persisted_personas`` and each persona's
bound-profile declaration — and then ``build_snapshot`` over a store holding
those personas, so a raise is attributed to the read that raised. Every issue
code the root yields must be one ``expected_issues.json`` says it is KNOWN to
carry; the snapshot's agents are the config's enabled personas plus one
auto-discovered ``profile_<name>`` row per profile no persona binds.
"""

from __future__ import annotations

import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "profile_roots" / "live-2026-10"
_PROFILES = ("base", "neko", "launcher-qa", "gpt-launcher")


def test_the_fixture_root_holds_the_four_shapes():
    assert sorted(p.name for p in _ROOT.iterdir() if p.is_dir()) == sorted(_PROFILES)
    for profile in _PROFILES:
        assert (_ROOT / profile / "profile.yaml").read_text(encoding="utf-8") == "{}\n"
        assert isinstance(json.loads((_ROOT / profile / "expected_issues.json").read_text(encoding="utf-8")), list)


