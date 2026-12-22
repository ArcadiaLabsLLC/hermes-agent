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

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.store import parse_cache
from agent_runtime.install_roots import roots
from agent_runtime.store import DERIVED_CACHE_DIRNAME, derived_cache_dir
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
def test_a_child_that_never_idles_flushes_its_parses_at_exit(root):
    """A CLI child takes no idle tick: its parses reach the next process through the exit flush."""
    assert not _cache_file().exists()

    assert _child_parses(root) == _MANIFESTS
    assert len(json.loads(_cache_file().read_text(encoding="utf-8"))["entries"]) == _MANIFESTS
    assert _child_parses(root) == 0, "the second child reads what the first one left at exit"


def test_the_derived_cache_never_syncs(root):
    from agent_runtime import realm_kit

    assert realm_kit._is_hard_excluded_path(f"{DERIVED_CACHE_DIRNAME}/skill_frontmatter.json")
    assert realm_kit._is_hard_excluded_path("skills/alpha/SKILL.md") is False
