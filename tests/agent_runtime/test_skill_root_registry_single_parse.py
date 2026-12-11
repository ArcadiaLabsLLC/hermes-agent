"""D1.05 CF-1 — one parser of a SKILL.md manifest per process.

``root_registry.skill_root_registry`` used to parse every manifest with
``skill_utils.parse_frontmatter(manifest.read_text())`` directly, while the
compatibility pass read the same files through ``cached_skill_frontmatter``
(``parse_cache.cached_by_mtime``). Two parsers of one file: every manifest was
parsed twice in a cold build (2,004 parses, ~4.8 s on the operator's store,
plan ``design-sweep-d1-2026-10-10.md`` § D1.05).

Killing mutation: restore the direct ``parse_frontmatter`` call in
``root_registry.skill_root_registry`` -> 80 parses for 40 manifests, not 40.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent import skill_utils
from agent_runtime.store import parse_cache
from agent_runtime.skills import resolution as sr
from agent_runtime.skills import policy
from agent_runtime.skills import root_registry


@pytest.fixture(autouse=True)
def _fresh_stamps_memoize(monkeypatch):
    """These rows pin how often a file is parsed, on files written a moment ago: the racy-stamp
    window (``parse_cache.RACY_STAMP_NS``, RT-PARSE-CACHE-SAME-TICK-REWRITE) is closed for them;
    ``test_parse_cache`` proves the window itself."""
    from agent_runtime.store import parse_cache as _parse_cache

    monkeypatch.setattr(_parse_cache, "RACY_STAMP_NS", 0)


_MANIFESTS = 40


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    root = tmp_path / "skills"
    for index in range(_MANIFESTS):
        manifest = root / f"skill-{index:02d}" / "SKILL.md"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(
            f"---\nname: declared-{index:02d}\nmetadata:\n  hermes:\n"
            f"    load_policy: explicit\n---\nbody {index}\n",
            encoding="utf-8",
        )
    root_registry.clear_root_registry_cache()
    parse_cache.clear_parse_cache()
    yield root
    root_registry.clear_root_registry_cache()
    parse_cache.clear_parse_cache()


def test_a_registry_build_and_a_compatibility_pass_parse_each_manifest_once(root, monkeypatch):
    calls: list[str] = []
    real = skill_utils.parse_frontmatter

    def counting(content: str):
        calls.append(content)
        return real(content)

    monkeypatch.setattr(skill_utils, "parse_frontmatter", counting)

    registry = root_registry.skill_root_registry(root)
    assert len(registry.manifests) == _MANIFESTS
    # The declared name still reaches the alias table (the parse was not skipped).
    assert "declared-07" in registry.manifests_by_alias

    for skill_dir, manifest in registry.manifests:
        candidate = sr.SkillResolutionCandidate(root, skill_dir, manifest, "test")
        verdict = policy.skill_runtime_compatibility(candidate, surface="chat")
        assert verdict["compatible"] is True
        assert verdict["load_policy"] == "explicit"

    assert len(calls) == _MANIFESTS, (
        f"{len(calls)} parses for {_MANIFESTS} manifests: the registry build and the "
        "compatibility pass must share one parser (cached_skill_frontmatter)"
    )


def test_a_malformed_manifest_still_registers_under_its_directory_name(root):
    bad = root / "broken" / "SKILL.md"
    bad.parent.mkdir()
    bad.write_bytes(b"\xff\xfe not utf-8 \x00")
    root_registry.clear_root_registry_cache()

    registry = root_registry.skill_root_registry(root)

    assert "broken" in registry.manifests_by_alias
