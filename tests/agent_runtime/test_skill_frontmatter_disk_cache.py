"""D1.05 CF-2 — a new process reads the skill frontmatter an earlier process parsed.

The frontmatter memo (``file_memo.cached_by_mtime``) is per process, so every
serve boot and every CLI child parsed every SKILL.md again (~2,000 parses,
~4.8 s on the operator's store). ``parse_cache.DiskTier`` persists the parsed
frontmatter at ``<store_root>/derived_cache/skill_frontmatter.json``, validated
per entry by the memo's own file stamp, written back on the idle keeper's
tick or when the process ends. The cache dir is excluded from realm sync (pinned here). The core cache,
whose store-root fingerprint also left it out (``test_core_cache_exclusions.py``),
was deleted with the snapshot frame in ``441d1294c5``; owner ruling 2026-10-10:
the cache dir sat beside ``core_cache``.

Killing mutation: skip the disk read on a cold memo miss (``DiskTier.get``
returns the miss sentinel) -> the child interpreter parses all 40 manifests.
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.store import parse_cache
from agent_runtime.install_roots import roots
from agent_runtime.store import DERIVED_CACHE_DIRNAME, derived_cache_dir
from agent_runtime.skills import resolution as sr
from agent_runtime.skills import frontmatter
from agent_runtime.skills import policy
from agent_runtime.skills import root_registry

_MANIFESTS = 40


@pytest.fixture(autouse=True)
def _fresh_stamps_memoize(monkeypatch):
    """These rows pin how often a file is parsed, on files written a moment ago: the racy-stamp
    window (``file_memo.RACY_STAMP_NS``, RT-PARSE-CACHE-SAME-TICK-REWRITE) is closed for them;
    ``test_parse_cache`` proves the window itself."""
    from agent_runtime.vocabulary import file_memo as _file_memo

    monkeypatch.setattr(_file_memo, "RACY_STAMP_NS", 0)


_REPO = Path(__file__).resolve().parents[2]

#: The child counts ``parse_frontmatter`` calls across one registry build plus
#: one compatibility pass, and prints the count as its last line.
_CHILD = """
import sys
from pathlib import Path
from agent import skill_utils
from agent_runtime.skills import resolution as sr
from agent_runtime.skills import frontmatter
from agent_runtime.skills import policy
from agent_runtime.skills import root_registry
calls = [0]
real = skill_utils.parse_frontmatter
def counting(content):
    calls[0] += 1
    return real(content)
skill_utils.parse_frontmatter = counting
root = Path(sys.argv[1])
registry = root_registry.skill_root_registry(root)
for skill_dir, manifest in registry.manifests:
    policy.skill_runtime_compatibility(sr.SkillResolutionCandidate(root, skill_dir, manifest, "t"), surface="chat")
assert "declared-07" in registry.manifests_by_alias
print(calls[0])
"""


def _cache_file() -> Path:
    return derived_cache_dir() / "skill_frontmatter.json"


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    roots.store_root().mkdir(parents=True, exist_ok=True)
    root = tmp_path / "skills"
    for index in range(_MANIFESTS):
        manifest = root / f"skill-{index:02d}" / "SKILL.md"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(f"---\nname: declared-{index:02d}\n---\nbody {index}\n", encoding="utf-8")
    root_registry.clear_root_registry_cache()
    parse_cache.clear_parse_cache()
    yield root
    root_registry.clear_root_registry_cache()
    parse_cache.clear_parse_cache()


def _build(root: Path) -> None:
    registry = root_registry.skill_root_registry(root)
    for skill_dir, manifest in registry.manifests:
        policy.skill_runtime_compatibility(sr.SkillResolutionCandidate(root, skill_dir, manifest, "t"), surface="chat")


def _child_parses(root: Path) -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(_REPO), env.get("PYTHONPATH")]))
    done = subprocess.run(
        [sys.executable, "-c", _CHILD, str(root)],
        cwd=str(_REPO), env=env, capture_output=True, text=True, timeout=110,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return int(done.stdout.strip().splitlines()[-1])


@pytest.mark.timeout(240)
def test_a_child_process_reuses_the_parent_parses_and_reparses_only_an_edit(root):
    _build(root)
    assert frontmatter.flush_skill_frontmatter_disk_cache() is True
    stored = json.loads(_cache_file().read_text(encoding="utf-8"))
    assert len(stored["entries"]) == _MANIFESTS

    assert _child_parses(root) == 0, "a primed derived cache must spare the child every parse"

    edited = root / "skill-03" / "SKILL.md"
    edited.write_text("---\nname: declared-03\ndescription: edited\n---\nnew body\n", encoding="utf-8")
    os.utime(edited, ns=(9_000_000_000, 9_000_000_000))
    assert _child_parses(root) == 1, "exactly the edited manifest misses its stamp and re-parses"


@pytest.fixture()
def idle_turn_keeper():
    from agent_runtime.chat_turn import idle_turn_keeper

    idle_turn_keeper.reset_for_tests()
    yield idle_turn_keeper
    idle_turn_keeper.reset_for_tests()


def test_the_write_back_waits_for_the_idle_tick(root, idle_turn_keeper):
    _build(root)
    assert not _cache_file().exists(), "a build must never write the cache on its own thread"

    refreshed, _ = idle_turn_keeper.tick_once()

    assert idle_turn_keeper.DISK_TIERS_REFRESH in refreshed
    assert len(json.loads(_cache_file().read_text(encoding="utf-8"))["entries"]) == _MANIFESTS
    assert idle_turn_keeper.tick_once()[0] == [], "nothing new to write: the second tick is a no-op"


@pytest.mark.timeout(240)
def test_a_child_that_never_idles_flushes_its_parses_at_exit(root):
    """A CLI child takes no idle tick: its parses reach the next process through the exit flush."""
    assert not _cache_file().exists()

    assert _child_parses(root) == _MANIFESTS
    assert len(json.loads(_cache_file().read_text(encoding="utf-8"))["entries"]) == _MANIFESTS
    assert _child_parses(root) == 0, "the second child reads what the first one left at exit"


def test_a_serve_that_takes_no_turn_arms_the_keeper_on_its_first_parse(root, idle_turn_keeper):
    """No ``request_sent`` ever arms a serve that only builds snapshots; its first parse must."""
    previous = idle_turn_keeper._KEEPER.live_check
    idle_turn_keeper.bind_registry_live(lambda: True)
    try:
        assert idle_turn_keeper.keeper_thread_for_tests() is None
        _build(root)
        assert idle_turn_keeper.keeper_thread_for_tests() is not None
    finally:
        idle_turn_keeper.bind_registry_live(previous)
        idle_turn_keeper.reset_for_tests()


def test_a_stale_stamp_misses_and_a_corrupt_file_is_ignored(root, monkeypatch):
    _build(root)
    frontmatter.flush_skill_frontmatter_disk_cache()
    manifest = root / "skill-00" / "SKILL.md"
    stored = json.loads(_cache_file().read_text(encoding="utf-8"))
    row = stored["entries"][str(manifest)]
    row[1] = {"name": "poisoned"}
    row[0][-1] += 1  # a different size: this entry describes other bytes
    _cache_file().write_text(json.dumps(stored), encoding="utf-8")
    parse_cache.clear_parse_cache()

    assert frontmatter.cached_skill_frontmatter(manifest)["name"] == "declared-00"

    _cache_file().write_text("{not json", encoding="utf-8")
    parse_cache.clear_parse_cache()
    assert frontmatter.cached_skill_frontmatter(manifest)["name"] == "declared-00"


def test_a_value_json_would_change_is_served_but_never_persisted(root, monkeypatch):
    from agent import skill_utils

    dated = root / "skill-05" / "SKILL.md"
    real = skill_utils.parse_frontmatter

    def with_date(content):
        frontmatter, body = real(content)
        if "declared-05" in content:
            frontmatter = {**frontmatter, "released": datetime.date(2026, 10, 10)}
        return frontmatter, body

    monkeypatch.setattr(skill_utils, "parse_frontmatter", with_date)
    assert frontmatter.cached_skill_frontmatter(dated)["released"] == datetime.date(2026, 10, 10)
    frontmatter.cached_skill_frontmatter(root / "skill-06" / "SKILL.md")
    assert frontmatter.flush_skill_frontmatter_disk_cache() is True

    entries = json.loads(_cache_file().read_text(encoding="utf-8"))["entries"]
    assert str(dated) not in entries
    assert str(root / "skill-06" / "SKILL.md") in entries


def test_the_derived_cache_never_syncs(root):
    from agent_runtime import realm_kit

    assert realm_kit._is_hard_excluded_path(f"{DERIVED_CACHE_DIRNAME}/skill_frontmatter.json")
    assert realm_kit._is_hard_excluded_path("skills/alpha/SKILL.md") is False
