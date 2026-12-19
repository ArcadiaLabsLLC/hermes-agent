"""Tests for ``hermes harness skills delete``: the package in this machine's shared skills folder is
archived rather than deleted (R-A), a bare name covers the categorized package it names, refusals are
typed and exit non-zero, and ``--dry-run`` writes nothing. A realm skill is deleted by deleting its folder
in the realm's skills folder and publishing (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES), so
the verb writes no realm.

Every case drives the REAL argparse tree and dispatches through ``args.func``,
never by poking a handler: a handler nothing routes to is a verb no operator can
run, and this program has been bitten by exactly that before (the precedent is
``test_persona_instance_retire_verb.py``).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from agent_runtime.skills.content_hash import clear_content_hash_cache
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS, get_shared_skills_dir


@pytest.fixture(autouse=True)
def hermetic_runtime_root(tmp_path, monkeypatch):
    """Pin the runtime root INSIDE this test's tmp dir, and prove it landed.

    These cases MOVE skill packages. The shared skills
    root already follows the repo-wide ``HERMES_HOME`` sandbox
    (``get_shared_skills_dir`` resolves ``<root>/shared/skills``), so only the
    agent-runtime store needs its own pin — but a resolution regression here
    would archive the OPERATOR's skills, so the pin is asserted, not assumed.
    """

    root = tmp_path / "agent-runtime"
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(root))
    monkeypatch.delenv("HERMES_SHARED_SKILLS", raising=False)
    resolved = roots.store_root().resolve()
    assert resolved == root.resolve() or root.resolve() in resolved.parents, (
        f"store_root() resolved to {resolved}, OUTSIDE {root}: this test would "
        "write into a runtime root nobody in this repo controls."
    )
    shared = get_shared_skills_dir().resolve()
    assert tmp_path.resolve() in shared.parents, (
        f"get_shared_skills_dir() resolved to {shared}, OUTSIDE {tmp_path}: this "
        "test archives packages and must never reach a real shared root."
    )
    clear_content_hash_cache()
    yield root
    clear_content_hash_cache()


# ── driving the real tree ────────────────────────────────────────────────────


def _parse(argv: list[str]):
    from hermes_cli.harness_parts import parser as harness_tree

    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers()
    harness_tree.build_parser(subs)
    return parser.parse_args(argv)


def _run(capsys, argv: list[str]) -> tuple[int, dict]:
    args = _parse(argv)
    code = args.func(args)
    out = capsys.readouterr().out.strip()
    return code, json.loads(out)


# ── seeding ──────────────────────────────────────────────────────────────────


def _canonical(slug: str) -> Path:
    return get_shared_skills_dir().joinpath(*slug.split("/"))


def _seed_canonical(slug: str, *, body: str = "# Body\n") -> Path:
    pkg = _canonical(slug)
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "SKILL.md").write_bytes(
        f"---\nname: {slug.split('/')[-1]}\n---\n{body}".encode()
    )
    return pkg


# ── parser shape ─────────────────────────────────────────────────────────────


def test_delete_is_reachable_through_the_real_parser():
    delete = _parse(["harness", "skills", "delete", "doomed", "--json", "--dry-run"])
    assert delete.func.__name__ == "_cmd_skills_delete"
    assert delete.skill == "doomed"
    assert delete.json is True and delete.dry_run is True


# ── delete: the happy path ───────────────────────────────────────────────────


def test_delete_archives_the_package(capsys):
    pkg = _seed_canonical("doomed")
    kept = _seed_canonical("kept")

    code, envelope = _run(capsys, ["harness", "skills", "delete", "doomed", "--json"])

    assert code == 0
    assert envelope["schema_version"] == 1
    assert envelope["kind"] == "skill_delete"
    assert envelope["skill"] == "doomed"
    # R-A: archived, never deleted — and the receipt names where.
    assert not pkg.exists()
    assert envelope["archived_to"].startswith(".archive/")
    archived = get_shared_skills_dir() / envelope["archived_to"]
    assert (archived / "SKILL.md").is_file()
    assert envelope["archived"] == [
        {
            "slug": "doomed",
            "archived_to": envelope["archived_to"],
            "deleted_hash": envelope["deleted_hash"],
        }
    ]
    assert envelope["deleted_hash"]
    assert (kept / "SKILL.md").is_file()
    # Root observability: a delete resolved against the WRONG shared root finds
    # nothing and reports a well-formed "already gone". The envelope says which
    # root answered (the gate in test_harness_json_root_observability.py).
    assert envelope["resolution"]


def test_delete_records_the_content_hash_of_what_it_deleted(capsys):
    from agent_runtime.skills import skill_package_content_hash

    pkg = _seed_canonical("doomed")
    expected = skill_package_content_hash(pkg, pkg / "SKILL.md")

    _code, envelope = _run(capsys, ["harness", "skills", "delete", "doomed", "--json"])

    # The hash of the package as it stood, taken BEFORE the archive move.
    assert envelope["deleted_hash"] == expected


def test_a_bare_name_delete_covers_the_categorized_package_it_names(capsys):
    pkg = _seed_canonical("software-development/hermes-agent")
    sibling = _seed_canonical("software-development/other-skill")

    _code, envelope = _run(capsys, ["harness", "skills", "delete", "hermes-agent", "--json"])

    assert [row["slug"] for row in envelope["archived"]] == [
        "software-development/hermes-agent"
    ]
    assert not pkg.exists()
    assert (sibling / "SKILL.md").is_file()


# ── delete: refusals and warnings ────────────────────────────────────────────


def test_delete_refuses_an_installer_owned_slug_before_writing_anything(capsys):
    # R-B: every pull reinstalls these from repo source. Read from the CONSTANT.
    slug = min(CANONICAL_SHARED_SKILL_IDS)
    pkg = _seed_canonical(slug)

    code, envelope = _run(capsys, ["harness", "skills", "delete", slug, "--json"])

    assert code == 2
    assert envelope["kind"] == "error"
    assert envelope["error"]["code"] == "skill_installer_owned"
    assert envelope["error"]["safe_details"] == {"skill": slug}
    assert "CANONICAL_SHARED_SKILL_IDS" in envelope["error"]["message"]
    assert (pkg / "SKILL.md").is_file()


@pytest.mark.parametrize("slug", ["../escape", "a/b/c", ".hidden", "with:colon"])
def test_delete_refuses_an_invalid_slug(capsys, slug):
    code, envelope = _run(capsys, ["harness", "skills", "delete", slug, "--json"])

    assert code == 2
    assert envelope["error"]["code"] == "skill_slug_invalid"


def test_delete_of_an_unknown_slug_warns_inside_a_successful_envelope(capsys):
    code, envelope = _run(capsys, ["harness", "skills", "delete", "ghost", "--json"])

    assert code == 0
    assert envelope["kind"] == "skill_delete"
    assert envelope["archived"] == []
    assert [warning["code"] for warning in envelope["warnings"]] == ["skill_unknown"]


# ── delete: --dry-run ────────────────────────────────────────────────────────


def test_delete_dry_run_writes_nothing(capsys):
    pkg = _seed_canonical("doomed")

    code, envelope = _run(capsys, ["harness", "skills", "delete", "doomed", "--json", "--dry-run"])

    assert code == 0
    assert envelope["dry_run"] is True
    assert (pkg / "SKILL.md").is_file()
    # The preview still reports the hash and the package it WOULD archive; the
    # path is null because no move happened.
    assert envelope["archived"] == [
        {"slug": "doomed", "archived_to": None, "deleted_hash": envelope["deleted_hash"]}
    ]
    assert envelope["archived_to"] is None
