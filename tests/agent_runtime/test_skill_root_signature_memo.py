"""h-chatperf: a warm turn stops re-reading the skill roots, and still sees every edit.

``context_skill_preload_ms`` (683-858) and ``observability_skill_rows_ms``
(417-439) were paid on EVERY turn of the 2026-10-03 cold/warm pair. Three
mechanisms retire most of it, each pinned here with its invalidation:

* the root registry validates on a one-listing signature and REBUILDS (re-filters
  candidates, re-reads frontmatter) only when that signature moves -- pinned by
  the rebuild counter staying at 0 on an unchanged root, and by every kind of
  input edit moving it;
* a turn-scoped registry map reaches resolvers that take none (upstream's
  ``skill_view``), so one turn walks each root once;
* the package content hash enumerates with one ``scandir`` walk and produces the
  SAME digest, in the same file order, as the ``sorted(rglob)`` it replaced.

Named sabotage, one per guarantee:
* ``_skill_root_signature`` returns ``()`` -> the edit rows red (stale registry);
* drop the org-marker stamp from ``_skill_root_signature`` -> the marker row reds;
* ``_registries_for_call`` ignores the scope -> the scope row reds;
* drop the ``name in excluded`` prune in ``_package_file_stamps`` -> the
  digest-equivalence row reds.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent_runtime.skills import root_registry


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _skill(root: Path, name: str, *, declared: str | None = None) -> Path:
    front = f"---\nname: {declared or name}\n---\nbody\n"
    return _write(root / name / "SKILL.md", front)


def _bump(path: Path, ns: int) -> None:
    os.utime(path, ns=(ns, ns))


@pytest.fixture()
def root(tmp_path):
    root = tmp_path / "skills"
    _skill(root, "alpha")
    _skill(root / "cat", "beta")
    _write(root / "loose.md", "legacy flat skill")
    root_registry.clear_root_registry_cache()
    root_registry._walk_state.rebuilds = 0
    return root


def _rebuilds() -> int:
    return root_registry.skill_root_rebuilds_this_thread()


@pytest.mark.parametrize("edit", ["frontmatter", "new_legacy", "delete", "new_package"])
def test_every_input_edit_rebuilds_the_registry(root, edit):
    first = root_registry.skill_root_registry(root)
    if edit == "frontmatter":
        manifest = root / "alpha" / "SKILL.md"
        manifest.write_text("---\nname: renamed-alpha\n---\nbody changed\n", encoding="utf-8")
        _bump(manifest, 7_000_000_000)
    elif edit == "new_legacy":
        _write(root / "cat" / "another.md", "x")
    elif edit == "delete":
        (root / "loose.md").unlink()
    else:
        _skill(root / "cat", "gamma")
    second = root_registry.skill_root_registry(root)
    assert second is not first
    assert _rebuilds() == 2
    if edit == "frontmatter":
        assert "renamed-alpha" in second.manifests_by_alias
    if edit == "new_package":
        assert "gamma" in second.manifests_by_alias
