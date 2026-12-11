"""Skill publishability: can a resolvable skill reach a realm?

Pins two contracts that were previously invisible or unenforced:

1. **Typed publishability per resolver tier.** ``shared_core`` publishes;
   ``profile_local`` / ``external`` structurally cannot, and now SAY so with a
   typed reason instead of silently reporting an empty realm-sync list.
2. **Installer-owned suppression.** The bundled hermes catalog that
   ``tools.skills_sync`` materializes into every profile (tracked by content
   hash in ``<profile_home>/skills/.bundled_manifest``) is reported as such on
   every row — pristine and operator-edited copies are distinct typed classes.

``tests/conftest.py`` points
HERMES_HOME at a per-test tempdir, so ``get_skills_dir()`` is
``<home>/skills`` (the ``profile_local`` root) and ``get_shared_skills_dir()`` is
``<home>/shared/skills``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from agent.skill_utils import (
    _external_dirs_cache_clear,
    get_skills_dir,
)
from agent_runtime.skills.content_hash import clear_content_hash_cache
from agent_runtime.skills import publishability as sp
from agent_runtime.install_roots import get_shared_skills_dir


@pytest.fixture(autouse=True)
def _clean_caches(monkeypatch):
    monkeypatch.delenv("HERMES_SHARED_SKILLS", raising=False)
    clear_content_hash_cache()
    _external_dirs_cache_clear()
    sp.cache_clear()
    yield
    clear_content_hash_cache()
    _external_dirs_cache_clear()
    sp.cache_clear()


# ── helpers ────────────────────────────────────────────────────────────────


def _write_package(base: Path, slug: str, *, body: str = "# Body\n", name: str | None = None) -> Path:
    pkg = base.joinpath(*slug.split("/"))
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "SKILL.md").write_text(
        f"---\nname: {name or slug.split('/')[-1]}\n---\n{body}", encoding="utf-8"
    )
    return pkg


def _shared() -> Path:
    root = get_shared_skills_dir()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _profile_skills() -> Path:
    root = get_skills_dir()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _write_manifest(skills_root: Path, entries: dict[str, str]) -> Path:
    """Write a ``.bundled_manifest`` in the v2 ``name:origin_hash`` form."""
    path = skills_root / sp.BUNDLED_MANIFEST_FILENAME
    path.write_text(
        "\n".join(f"{name}:{origin}" for name, origin in sorted(entries.items())) + "\n",
        encoding="utf-8",
    )
    return path


def _seed_bundled(slug: str, *, body: str = "# Bundled\n", name: str | None = None) -> Path:
    """Materialize an installer-owned package: the package plus a manifest entry
    recording its CURRENT content hash (i.e. pristine, straight from the
    installer)."""
    from tools.skills_sync import dir_hash as _dir_hash

    root = _profile_skills()
    pkg = _write_package(root, slug, body=body, name=name)
    manifest_name = name or slug.split("/")[-1]
    existing = sp.read_bundled_manifest(root / sp.BUNDLED_MANIFEST_FILENAME)
    _write_manifest(root, {**existing, manifest_name: _dir_hash(pkg)})
    sp.cache_clear()
    return pkg


# ── 1. publishability per source_kind ──────────────────────────────────────


def test_shared_core_package_is_publishable():
    pkg = _write_package(_shared(), "canonical-skill")
    row = sp.classify_publishability("canonical-skill", pkg, get_shared_skills_dir())

    assert row.source_kind == "shared_core"
    assert row.publishable is True
    assert row.publishable_reason == sp.REASON_SHARED_ROOT
    assert row.root_label == "shared"
    # Already canonical is NOT "promotable" — there is nothing to promote.
    assert row.promotable is False
    assert row.promotion_block_reason == sp.BLOCK_ALREADY_CANONICAL


def test_profile_local_package_reports_that_it_cannot_travel():
    pkg = _write_package(_profile_skills(), "mine")
    row = sp.classify_publishability("mine", pkg, get_skills_dir())

    assert row.source_kind == "profile_local"
    assert row.publishable is False
    assert row.publishable_reason == sp.REASON_PROFILE_LOCAL_ONLY
    assert row.root_label == "profile:default"
    # Not installer-owned and no reserved slug — the honest answer is "promote it".
    assert row.promotable is True
    assert row.promotion_block_reason is None
    # The detail is an operator-facing sentence, never a bare bool for the UI.
    assert "cannot reach a realm" in row.publishable_detail


def test_external_dir_package_reports_that_it_cannot_travel(tmp_path, monkeypatch):
    external = tmp_path / "external-skills"
    external.mkdir()
    pkg = _write_package(external, "vendored")

    row = sp.classify_publishability("vendored", pkg, external, source_kind="external")
    assert row.publishable is False
    assert row.publishable_reason == sp.REASON_EXTERNAL_DIR_ONLY
    assert row.root_label == "external:external-skills"
    assert row.promotable is True


def test_sweep_names_every_tier_and_summarizes_offenders():
    _write_package(_shared(), "canonical-skill")
    _write_package(_profile_skills(), "mine")
    _seed_bundled("gaming")

    rows = sp.build_publishability_rows()
    by_slug = {row["skill"]: row for row in rows}

    assert by_slug["canonical-skill"]["publishable"] is True
    assert by_slug["mine"]["publishable"] is False
    assert by_slug["gaming"]["publishable"] is False
    # ALL offenders named in one pass with per-row typed codes.
    assert by_slug["gaming"]["promotion_block_reason"] == sp.BLOCK_INSTALLER_OWNED_PRISTINE
    assert by_slug["mine"]["promotion_block_reason"] is None
    # Publishable tier sorts first so the unpublishable set reads as a block.
    assert rows[0]["source_kind"] == "shared_core"


# ── 2. installer-owned suppression ─────────────────────────────────────────


def test_pristine_bundled_package_is_installer_owned():
    pkg = _seed_bundled("gaming")
    row = sp.classify_publishability("gaming", pkg, get_skills_dir())

    assert row.installer_owned is True
    assert row.installer_edited is False
    assert row.promotable is False
    assert row.promotion_block_reason == sp.BLOCK_INSTALLER_OWNED_PRISTINE
    assert "fork the installer's catalog" in row.promotion_block_detail


def test_edited_bundled_package_is_a_distinct_typed_class_with_an_escape_hatch():
    pkg = _seed_bundled("gaming")
    (pkg / "SKILL.md").write_text(
        "---\nname: gaming\n---\n# Bundled\nMy own additions, several lines long.\n",
        encoding="utf-8",
    )
    sp.cache_clear()
    clear_content_hash_cache()

    row = sp.classify_publishability("gaming", pkg, get_skills_dir())
    assert row.installer_owned is True
    assert row.installer_edited is True
    assert row.promotable is False
    assert row.promotion_block_reason == sp.BLOCK_INSTALLER_OWNED_EDITED
    # The refusal must be actionable: an operator's real work is not simply
    # discarded, it is routed to a non-forking path.
    assert "distinct slug" in row.promotion_block_detail


def test_v1_manifest_entry_without_origin_hash_fails_closed():
    """A manifest line with no recorded origin hash cannot prove pristine OR
    edited — the honest verdict is 'unknown', and unknown must not be
    promotable (fail-closed), never silently 'fine'."""
    root = _profile_skills()
    pkg = _write_package(root, "gaming")
    (root / sp.BUNDLED_MANIFEST_FILENAME).write_text("gaming\n", encoding="utf-8")
    sp.cache_clear()

    row = sp.classify_publishability("gaming", pkg, get_skills_dir())
    assert row.installer_owned is True
    assert row.promotable is False
    assert row.promotion_block_reason == sp.BLOCK_INSTALLER_STATE_UNKNOWN


def test_untracked_profile_package_beside_bundled_ones_stays_promotable():
    _seed_bundled("gaming")
    mine = _write_package(_profile_skills(), "my-own-skill")

    row = sp.classify_publishability("my-own-skill", mine, get_skills_dir())
    assert row.installer_owned is False
    assert row.promotable is True


def test_manifest_is_keyed_on_frontmatter_name_not_directory_name():
    """``tools.skills_sync`` records the SKILL.md frontmatter ``name``; a
    categorized package (``skills/mlops/axolotl``) is tracked as ``axolotl``.
    Keying on the path instead would miss every categorized bundled package."""
    pkg = _seed_bundled("mlops/axolotl", name="axolotl")
    assert sp.package_manifest_name(pkg) == "axolotl"

    row = sp.classify_publishability("mlops/axolotl", pkg, get_skills_dir())
    assert row.installer_owned is True
    assert row.promotion_block_reason == sp.BLOCK_INSTALLER_OWNED_PRISTINE


# ── 2b. SABOTAGE: prove the suppression is driven by the manifest ──────────


def test_sabotage_removing_the_manifest_makes_the_same_package_promotable():
    """Sabotage-verify: the ONLY thing making the package unpromotable is the
    installer's manifest. Delete it and the identical bytes become promotable —
    so the guard cannot be passing for an unrelated reason."""
    pkg = _seed_bundled("gaming")
    assert sp.classify_publishability("gaming", pkg, get_skills_dir()).promotable is False

    (_profile_skills() / sp.BUNDLED_MANIFEST_FILENAME).unlink()
    sp.cache_clear()

    row = sp.classify_publishability("gaming", pkg, get_skills_dir())
    assert row.installer_owned is False
    assert row.promotable is True
    assert row.promotion_block_reason is None


def test_sabotage_manifest_naming_a_different_skill_does_not_suppress():
    """Sabotage-verify: a manifest that tracks some OTHER skill must not
    suppress this one — the check is per-package identity, not 'a manifest
    exists in this profile'."""
    root = _profile_skills()
    pkg = _write_package(root, "my-own-skill")
    _write_manifest(root, {"some-other-bundled-skill": "deadbeef"})
    sp.cache_clear()

    assert sp.classify_publishability("my-own-skill", pkg, get_skills_dir()).promotable is True


# ── 3. reserved installer slugs (target identity) ──────────────────────────


def test_an_installer_managed_slug_is_reserved():
    """No package may claim a slug the installer manages:
    the shared-root copy would collide with the installer's copy at resolver
    index 0 on every profile."""
    _seed_bundled("gaming")

    refusal = sp.reserved_slug_refusal("gaming")
    assert refusal is not None
    assert refusal.code == sp.BLOCK_INSTALLER_SLUG_RESERVED


def test_sabotage_a_distinct_slug_is_not_reserved():
    """Sabotage-verify the reserved-slug rule: a slug the installer does NOT
    manage is free, so the refusal is keyed on the slug."""
    _seed_bundled("gaming")

    assert sp.reserved_slug_refusal("my-gaming") is None


def test_categorized_slug_is_refused_when_its_leaf_is_installer_managed():
    _seed_bundled("gaming")

    refusal = sp.reserved_slug_refusal("creative/gaming")
    assert refusal is not None
    assert refusal.code == sp.BLOCK_INSTALLER_SLUG_RESERVED


def test_shared_root_is_excluded_even_if_it_carries_a_manifest():
    """Defense in depth: a stray ``.bundled_manifest`` in the shared root must
    not turn canonical packages into 'installer-owned'."""
    shared = _shared()
    pkg = _write_package(shared, "canonical-skill")
    _write_manifest(shared, {"canonical-skill": "deadbeef"})
    sp.cache_clear()

    assert sp.owning_profile_skills_root(pkg) is None
    assert sp.classify_installer_ownership(pkg) is None


# ── 4. CLI ─────────────────────────────────────────────────────────────────


def _parser():
    from hermes_cli.harness import build_parser

    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command")
    build_parser(subs)
    return parser


def test_cli_publishable_lists_every_tier_with_typed_reasons(capsys):
    _write_package(_shared(), "canonical-skill")
    _write_package(_profile_skills(), "mine")
    _seed_bundled("gaming")

    args = _parser().parse_args(["harness", "skills", "publishable", "--json"])
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["item_kind"] == "skill_publishability"
    by_slug = {row["skill"]: row for row in payload["items"]}
    assert by_slug["canonical-skill"]["publishable"] is True
    assert by_slug["mine"]["publishable"] is False
    assert by_slug["gaming"]["promotion_block_reason"] == sp.BLOCK_INSTALLER_OWNED_PRISTINE

    args = _parser().parse_args(
        ["harness", "skills", "publishable", "--unpublishable-only", "--json"]
    )
    assert args.func(args) == 0
    filtered = json.loads(capsys.readouterr().out)
    assert {row["skill"] for row in filtered["items"]} == {"mine", "gaming"}


# ── 6. inventory contract ──────────────────────────────────────────────────


def test_inventory_carries_publishability_on_shared_rows_and_a_full_sweep():
    from agent_runtime.skills import build_skills_inventory

    _write_package(_shared(), "canonical-skill")
    _write_package(_profile_skills(), "mine")
    _seed_bundled("gaming")

    payload = build_skills_inventory(realms=[])

    shared_row = next(row for row in payload["skills"] if row["slug"] == "canonical-skill")
    assert shared_row["source_kind"] == "shared_core"
    assert shared_row["publishable"] is True
    assert shared_row["publishable_reason"] == sp.REASON_SHARED_ROOT

    sweep = {row["skill"]: row for row in payload["resolvable_skills"]}
    assert sweep["mine"]["publishable"] is False
    assert sweep["gaming"]["promotion_block_reason"] == sp.BLOCK_INSTALLER_OWNED_PRISTINE

    summary = payload["publishability_summary"]
    assert summary["total"] == len(payload["resolvable_skills"])
    assert summary["publishable"] == 1
    assert summary["unpublishable"] == 2
    assert summary["promotable"] == 1
    assert summary["blocked_by_reason"][sp.BLOCK_INSTALLER_OWNED_PRISTINE] == 1


def test_prompt_observability_publishability_agrees_with_the_inventory_vocabulary():
    """Both surfaces MUST use one vocabulary or the Skills sheet and the
    inventory would disagree about what 'publishable' means."""
    from agent_runtime.prompt_observability.skills_context import _skill_publishability

    assert _skill_publishability("shared_core") == (True, sp.REASON_SHARED_ROOT)
    assert _skill_publishability("profile_local") == (False, sp.REASON_PROFILE_LOCAL_ONLY)
    assert _skill_publishability("external") == (False, sp.REASON_EXTERNAL_DIR_ONLY)
    # An unresolved skill is explicitly unresolved, never silently defaulted.
    assert _skill_publishability(None) == (False, "unresolved")
