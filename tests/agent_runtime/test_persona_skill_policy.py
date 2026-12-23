from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.vocabulary import AgentPersona
from agent_runtime.chat_tools import validate_toolsets
from agent_runtime.chat_tools import effective_toolsets
from tests.agent_runtime.persona_samples import sample_personas
from hermes_cli.harness_parts import init_commands
from hermes_cli.harness_parts import workspace_commands


def _persona(**overrides) -> AgentPersona:
    data = {
        "id": "dev",
        "display_name": "Dev",
        "role": "dev",
        "skills": ["local/aaa-feature-delivery", "local/test-driven-development"],
    }
    data.update(overrides)
    return AgentPersona(**data)


def test_dev_role_allows_skills_toolset_for_alice_style_loading():
    assert "skills" in validate_toolsets(["file", "skills", "cronjob"])
    assert "skills" in effective_toolsets(_persona())


def test_harness_personas_expose_mission_dev_and_qa_skills():
    personas = {persona.id: persona for persona in sample_personas()}

    assert "local/harness-runtime-model" in personas["neko_supervisor"].skills
    assert "local/harness-dev-delivery" in personas["dev"].skills
    assert "local/harness-runtime-model" in personas["dev"].skills
    assert "local/harness-qa-verdict" in personas["dev"].skills
    assert "local/harness-dev-delivery" in personas["backend_dev"].skills
    assert "local/harness-runtime-model" in personas["backend_dev"].skills
    assert "local/launcher-mcp-operations" not in personas["backend_dev"].skills
    assert "local/harness-qa-verdict" in personas["qa"].skills




@pytest.mark.parametrize("skill_id", ["harness-dev-delivery", "harness-runtime-model"])
def test_the_two_ruled_preloads_declare_required_preload(skill_id):
    """Owner ruling 2026-10-15: Launcher Dev and Backend Dev preload the delivery
    contract, Neko and Base the runtime model; WHICH persona preloads is its skill
    assignment, and the skill's own policy is what makes an assignment a preload."""

    root = Path(__file__).resolve().parents[2] / "docs" / "agent-runtime-harness" / "harness-skills"
    text = (root / skill_id / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = text.split("\n---", 1)[0]
    assert "    load_policy: required_preload" in frontmatter.splitlines()


def test_harness_install_uses_persona_declared_skills_not_role_map():
    from agent_runtime.skills import harness_required_skills_for_persona

    dev_without_harness = _persona(id="dev", skills=["local/aaa-feature-delivery"])
    dev_with_harness = _persona(id="dev", skills=["local/aaa-feature-delivery", "local/harness-dev-delivery"])

    assert harness_required_skills_for_persona(dev_without_harness) == []
    assert harness_required_skills_for_persona(dev_with_harness) == ["harness-dev-delivery"]


def _charsheet_skill_text() -> str:
    root = Path(__file__).resolve().parents[2] / "docs" / "agent-runtime-harness" / "harness-skills"
    return (root / "harness-charsheet-authoring" / "SKILL.md").read_text(encoding="utf-8")


def _live_characters_verbs() -> set[str]:
    """The `harness characters` verbs argparse ACTUALLY registers, right now."""
    import argparse

    from hermes_cli.harness_parts.parser import build_parser

    def choices(parser):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                return action.choices
        raise AssertionError(f"no subparsers on {parser.prog!r}")

    root = argparse.ArgumentParser()
    build_parser(root.add_subparsers(dest="command"))
    return set(choices(choices(choices(root)["harness"])["characters"]))


def test_charsheet_skill_is_a_canonical_skill_the_authoring_persona_preloads():
    from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS

    assert "harness-charsheet-authoring" in CANONICAL_SHARED_SKILL_IDS

    text = _charsheet_skill_text()
    assert "load_policy: required_preload" in text
    assert "name: harness-charsheet-authoring" in text


_CHARSHEET_VERB_TABLE_HEADER = "| Verb | What it does | Stage it needs |"


def _charsheet_verb_table() -> str:
    """Just the verb table — the rest of the skill is not a verb list.

    Scoped deliberately. This used to sweep the WHOLE file for ``^| `token``,
    which meant any second markdown table whose first cell opened with a
    backticked lowercase word would join the documented verb set and fail this
    test against a file that is perfectly correct. The table is addressed by its
    header, and the header's absence is its own failure rather than a silently
    empty set.
    """
    text = _charsheet_skill_text()
    assert _CHARSHEET_VERB_TABLE_HEADER in text, (
        "the charsheet skill's verb table header moved; this test addresses it by name"
    )
    return text.split(_CHARSHEET_VERB_TABLE_HEADER, 1)[1].split("\n\n", 1)[0]


def test_charsheet_skill_documents_exactly_the_characters_verbs_hermes_has():
    """The skill's verb table is pinned to the live parser tree.

    A skill that teaches a stale verb surface is worse than no skill — agents
    trust it. So the table cannot drift in either direction: a verb hermes grows
    (``add-state``) and a verb the skill invents both fail here.
    """
    import re

    documented = {
        match.group(1)
        for match in re.finditer(r"^\| `([a-z][a-z-]*)", _charsheet_verb_table(), re.MULTILINE)
    }

    assert documented == _live_characters_verbs()


def _charsheet_qa_line_contract() -> dict:
    """The fixture risk D.5 names, hermes-side."""
    import json

    path = Path(__file__).resolve().parents[1] / "fixtures" / "charsheet_qa_line.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_charsheet_qa_line_fixture_pins_the_key_set_the_skill_promises():
    """The producer half of risk D.5's cross-repo pin.

    The ``CHARSHEET-QA:`` line has no code producer — an agent emits it, guided
    by the skill body — and no code consumer in this repo either; the launcher's
    B2 card and P1 project creation read it. Which meant the only thing pinning
    its key set was prose inside a skill package the runtime loads from a copy
    this repo does not control (see the install gate). So the fixture is the
    pin, and this test is the producer half of it: change what the skill
    promises and the fixture must move with it, in the same commit, or the
    launcher's twin fixture is parsing a shape nobody emits any more.
    """
    import json
    import re

    contract = _charsheet_qa_line_contract()
    text = _charsheet_skill_text()

    # What the skill promises, read out of the skill rather than restated here.
    #
    # The KEY SET is the contract; the prose around it is not. So: the first
    # ``":``-bearing span is the required object and the NEXT one is the optional
    # tail — later spans are restatement, which the bullet is free to add — and
    # both compare as SETS, because a JSON consumer cannot observe key order.
    # Asserting `len(spans) == 2` and ordered list equality made this test red on
    # two edits that changed nothing a consumer sees (a redundant restatement of
    # the same keys; reordering the example), which is the same false-positive
    # class already retired from the verb-table test.
    body = text.split("**`CHARSHEET-QA:{json}`**", 1)[1].split("- **Clarify chips**", 1)[0]
    spans = [span for span in re.findall(r"`([^`]+)`", body) if '":' in span]
    assert len(spans) >= 2, f"expected a required object and an optional tail, got {spans!r}"
    promised_required = set(re.findall(r'"([A-Za-z]+)"\s*:', spans[0]))
    promised_optional = set(re.findall(r'"([A-Za-z]+)"\s*:', spans[1]))

    assert promised_required == set(contract["requiredKeys"])
    assert promised_optional == set(contract["optionalKeys"])

    # And every pinned line is that shape, literally — prefix, then one JSON
    # object, on one line. This is the byte sequence the launcher's twin parses.
    for name, line in contract["lines"].items():
        assert "\n" not in line, f"{name}: the line is one line"
        assert line.startswith(contract["prefix"]), f"{name}: wrong prefix"
        payload = json.loads(line[len(contract["prefix"]) :])
        assert set(contract["requiredKeys"]) <= set(payload), f"{name}: missing a required key"
        assert set(payload) <= set(contract["requiredKeys"]) | set(
            contract["optionalKeys"]
        ), f"{name}: carries a key the skill never promised"
        assert all(str(value).strip() for value in payload.values()), f"{name}: empty value"


def _write_skill_package(root: Path, skill: str, body: str) -> Path:
    package = root / skill
    package.mkdir(parents=True, exist_ok=True)
    path = package / "SKILL.md"
    path.write_text(body, encoding="utf-8")
    return path


def test_installed_canonical_skill_drift_fails_the_install_verifier(tmp_path, monkeypatch, capsys):
    """The join A0 shipped without a gate: the repo copy vs the copy turns READ.

    ``docs/agent-runtime-harness/harness-skills/<id>/SKILL.md`` is the source;
    a chat turn loads ``<hermes root>/shared/skills/<id>/SKILL.md`` and nothing
    else, because ``agent.skill_utils`` refuses any candidate for a canonical id
    whose ``source_kind`` is not ``shared_core``. Nothing joins the two on
    commit. On 2026-08-24 two edits to the charsheet skill landed on ``main``
    and reached no turn at all — and every test stayed green throughout, because
    every test reads the repo copy.

    So this exercises the verifier, at the level the guarantee lives at:
    against an INSTALLED package. ``--check`` reports and never repairs; the
    default mode repairs first, then still verifies, so an install that did not
    take fails rather than passing quietly.

    The CALLER moved on 2026-08-30 (plan
    ``archive/skill-install-trigger-relocation.md``) and this test did not need
    to: it ran from ``.githooks/pre-push``, the moment the PRODUCER publishes,
    and now runs from ``.githooks/post-merge`` — the moment a CONSUMER pulls the
    drift in. ``harness serve`` boot is the other half and calls the installers
    directly (``tests/agent_runtime/test_serve_boot_skill_install.py``). What is
    covered here is the verifier's own behaviour, which is unchanged by either.
    """
    from scripts.verify_harness_skill_install import main

    source_root = tmp_path / "repo-skills"
    shared_root = tmp_path / "shared" / "skills"
    skill = "harness-qa-verdict"  # a real canonical id — the installer refuses any other

    monkeypatch.setattr(
        "agent_runtime.skills.install.harness_skill_source_root", lambda: source_root
    )
    monkeypatch.setattr("agent_runtime.skills.install.get_shared_skills_dir", lambda: shared_root)
    monkeypatch.setattr("agent_runtime.skills.install.HARNESS_SKILLS", frozenset({skill}))
    monkeypatch.setattr("agent_runtime.install_roots.profile_home.CANONICAL_SHARED_SKILL_IDS", frozenset({skill}))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))

    _write_skill_package(source_root, skill, "# v1\n")

    # Never installed is not clean: the resolver would answer nothing at all.
    assert main(["--check"]) == 1
    report = capsys.readouterr().out
    assert "NOT INSTALLED" in report
    # …and the run says which tree it checked, from an EXPLICIT rung.
    assert f"home      {tmp_path / 'home'}  (via env HERMES_HOME)" in report

    assert main([]) == 0
    installed = shared_root / skill / "SKILL.md"
    assert installed.read_text(encoding="utf-8") == "# v1\n"

    # The exact 2026-08-24 shape: the repo copy moves on, the installed one does not.
    _write_skill_package(source_root, skill, "# v2 — the sentence no turn ever read\n")
    assert main(["--check"]) == 1
    assert "DIVERGED" in capsys.readouterr().out

    # Repair mode closes it, and the runtime's copy is the repo's again.
    assert main([]) == 0
    assert installed.read_text(encoding="utf-8") == "# v2 — the sentence no turn ever read\n"

    # And drift introduced on the INSTALLED side is caught from that direction too.
    installed.write_text(installed.read_text(encoding="utf-8") + "edited in place\n", encoding="utf-8")
    assert main(["--check"]) == 1
    assert "DIVERGED" in capsys.readouterr().out
    assert main([]) == 0


def test_a_preload_over_its_declared_ceiling_fails_the_install_verifier(
    tmp_path, monkeypatch, capsys
):
    """The second thing two identical copies do not settle: HOW BIG they are.

    A ``required_preload`` package is not read when an agent needs it — its
    whole ``SKILL.md`` body is pasted into every turn of every persona that
    lists it. So its LENGTH is a standing context cost, and until this gate
    nothing had an opinion about length: the install verifier compares hashes,
    which are indifferent to size, and the policy tests above assert strings.
    The charsheet package's own field notes record a rewrite taking it
    26,042 B → 44,478 B — 70% growth, on every turn, forever — with every gate
    in the tree green throughout.

    The load-bearing assertion here is the third one: after a REPAIR the two
    copies are byte-identical and the hash lane is perfectly clean, and the gate
    still reds. A size gate that only fired alongside a divergence would be the
    hash gate wearing a hat.
    """
    from agent_runtime.skills import install as skill_install
    from scripts.verify_harness_skill_install import main

    source_root = tmp_path / "repo-skills"
    shared_root = tmp_path / "shared" / "skills"
    skill = "harness-qa-verdict"  # a real canonical id — the installer refuses any other

    monkeypatch.setattr(
        "agent_runtime.skills.install.harness_skill_source_root", lambda: source_root
    )
    monkeypatch.setattr(
        "agent_runtime.skills.install.get_shared_skills_dir", lambda: shared_root
    )
    monkeypatch.setattr("agent_runtime.skills.install.HARNESS_SKILLS", frozenset({skill}))
    monkeypatch.setattr("agent_runtime.install_roots.profile_home.CANONICAL_SHARED_SKILL_IDS", frozenset({skill}))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setitem(
        skill_install.SKILL_SIZE_CEILINGS,
        skill,
        skill_install.SkillSizeCeiling(200, "a 200 B budget, for this test only"),
    )

    small = _write_skill_package(source_root, skill, "# small\n")
    # Not installed yet, so the hash lane fails and prints the per-skill report
    # — which now carries the budget beside the bytes, on every line it writes.
    # Measured off the file for the same reason the grown case below is: text
    # mode turns the body's one `\n` into two bytes on Windows and one on
    # Linux, and the hand-typed `9` was the Windows number (CI run
    # 33969282189, slice 2 read `preload 8 / 200 B`).
    assert main(["--check"]) == 1
    assert f"preload {small.stat().st_size} / 200 B" in capsys.readouterr().out
    assert main([]) == 0

    # Grow the preload past its budget. Nothing else about the package changes.
    _write_skill_package(source_root, skill, "# small\n" + ("x" * 300) + "\n")
    assert main(["--check"]) == 1
    report = capsys.readouterr()
    # Measured off the file rather than hand-typed: text-mode newline
    # translation makes the literal platform-dependent, and a gate's own test
    # asserting a number it invented is the shape this repo keeps finding.
    grown = (source_root / skill / "SKILL.md").stat().st_size
    assert (
        f"preloads {grown} B of SKILL.md, over its 200 B ceiling by "
        f"{grown - 200} B"
    ) in report.err
    assert "a 200 B budget, for this test only" in report.err

    # THE POINT: repair, so the two copies are byte-identical and the hash lane
    # has nothing to say. The size gate still fails.
    assert main([]) == 1
    assert "over its 200 B ceiling" in capsys.readouterr().err
    assert not skill_install.harness_skill_hash_mismatches([skill])

    # references/ bytes are NOT the preload and must not be counted: the turn
    # gets their PATHS and fetches one with skill_view only when it needs it,
    # which is the whole reason the reference layout exists. Counting them here
    # would price a cost no turn pays and push authors to inline them.
    _write_skill_package(source_root, skill, "# small\n")
    references = source_root / skill / "references"
    references.mkdir(parents=True, exist_ok=True)
    (references / "long.md").write_text("y" * 5000, encoding="utf-8")
    assert main([]) == 0

    # A canonical id the table forgot is not a pass. "nobody set a budget" and
    # "the budget was exceeded" are different repairs and say so separately.
    monkeypatch.delitem(skill_install.SKILL_SIZE_CEILINGS, skill)
    assert main(["--check"]) == 1
    assert "has no entry in SKILL_SIZE_CEILINGS" in capsys.readouterr().err


def test_the_gate_refuses_to_guess_a_root_instead_of_targeting_the_shadow_tree(
    monkeypatch, capsys
):
    """The destructive shape the first version of the gate had.

    A git hook inherits the pushing shell's environment, and that shell usually
    has no ``HERMES_HOME``. ``get_shared_skills_dir()`` then resolves through
    ``get_default_hermes_root()`` to the platform default — on Windows
    ``%LOCALAPPDATA%\\hermes``, a real populated shadow runtime, the very one
    ``hermes_process_identity.dart`` pins ``HERMES_HOME`` to avoid. Measured on
    this machine with it unset, that tree held six canonical packages whose bytes
    were not this repo's; repair mode would have overwritten all six, reported
    ``ok`` about the copy it had just written, and never looked at the root every
    persona in the live roster reads.

    So an unresolvable root is an ERROR (exit 2, the usage/environment code),
    not a default. Printing the resolved root would not do: nobody reads a
    passing hook's output.
    """
    from scripts.verify_harness_skill_install import main

    monkeypatch.delenv("ETERNIA_HERMES_HOME", raising=False)
    monkeypatch.delenv("HERMES_HOME", raising=False)
    # No machine declaration either — the config rung answers nothing.
    monkeypatch.setattr(
        "agent_runtime.chats.sessions.chat_head_records.declared_chat_head_home", lambda: None
    )

    assert main(["--check"]) == 2
    captured = capsys.readouterr()
    assert "REFUSING to guess the hermes home" in captured.err
    assert "HERMES_HOME=<hermes root>/profiles/base" in captured.err
    # It refused BEFORE reporting on any tree.
    assert "canonical shared skill(s)" not in captured.out


def test_the_gate_reads_the_machine_declaration_before_it_would_ever_guess(
    tmp_path, monkeypatch
):
    """The rungs, in order — and none of them is the platform default.

    ``ETERNIA_HERMES_HOME`` first, matching ``hermes_cli_io.dart``'s
    ``hermesProcessEnvironment`` (``ETERNIA_HERMES_HOME ?? HERMES_HOME``) so the
    gate targets the home the launcher spawned serve with. Then ``HERMES_HOME``.
    Then the head home the operator's config declares, read through the function
    that owns that key rather than a second parser of it.
    """
    from scripts.verify_harness_skill_install import resolve_gate_hermes_home

    declared = tmp_path / "declared-home"
    declared.mkdir()
    monkeypatch.setattr(
        "agent_runtime.chats.sessions.chat_head_records.declared_chat_head_home", lambda: declared
    )

    monkeypatch.delenv("ETERNIA_HERMES_HOME", raising=False)
    monkeypatch.delenv("HERMES_HOME", raising=False)
    assert resolve_gate_hermes_home() == (str(declared), "config agent_runtime.head_home")

    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "env-home"))
    assert resolve_gate_hermes_home() == (str(tmp_path / "env-home"), "env HERMES_HOME")

    monkeypatch.setenv("ETERNIA_HERMES_HOME", str(tmp_path / "launcher-home"))
    assert resolve_gate_hermes_home() == (
        str(tmp_path / "launcher-home"),
        "env ETERNIA_HERMES_HOME",
    )


def test_a_repair_archives_the_package_it_displaces_rather_than_destroying_it(
    tmp_path, monkeypatch, caplog
):
    """Repair-then-verify is the right design; unrecoverable repair is not.

    ``install_harness_skill`` renames the installed package aside and used to
    ``shutil.rmtree`` it in a ``finally``, so a repair aimed at the wrong root
    destroyed whatever was there with no way back. The root is explicit now, but
    the seatbelt is cheap: the displaced package moves into the shared root's
    ``.archive/`` — already resolver-invisible via
    ``agent.skill_utils.EXCLUDED_SKILL_DIRS`` and already the convention
    ``tools/skill_usage.archive_skill`` uses — so a wrong repair is a ``mv``
    away from undone. Nothing is written at all when the hashes already match.
    """
    from agent_runtime.skills import REPLACED_ARCHIVE_DIR_NAME, install_harness_skill

    source_root = tmp_path / "repo-skills"
    shared_root = tmp_path / "shared" / "skills"
    skill = "harness-qa-verdict"

    monkeypatch.setattr(
        "agent_runtime.skills.install.harness_skill_source_root", lambda: source_root
    )
    monkeypatch.setattr("agent_runtime.skills.install.get_shared_skills_dir", lambda: shared_root)

    # A package this repo does not own is already installed there.
    _write_skill_package(shared_root, skill, "# six packages that were not ours\n")
    _write_skill_package(source_root, skill, "# v1\n")

    result = install_harness_skill(skill)
    assert result.changed and result.ok
    assert (shared_root / skill / "SKILL.md").read_text(encoding="utf-8") == "# v1\n"

    archived = sorted((shared_root / REPLACED_ARCHIVE_DIR_NAME).glob(f"{skill}-*"))
    assert archived, "the displaced package must be archived, never rmtree'd"
    assert (archived[0] / "SKILL.md").read_text(encoding="utf-8") == (
        "# six packages that were not ours\n"
    )

    # An install with nothing to displace archives nothing.
    before = list((shared_root / REPLACED_ARCHIVE_DIR_NAME).iterdir())
    assert not install_harness_skill(skill).changed
    assert list((shared_root / REPLACED_ARCHIVE_DIR_NAME).iterdir()) == before

    # A package the archive cannot take stays in use, whole; the next start asks again.
    # MUTATION: drop the ``return`` after the warning in ``install_harness_skill`` and this reddens.
    _write_skill_package(shared_root, skill, "# the person's own\n")
    real = os.replace

    def held(src, dst):
        if Path(src) == shared_root / skill:
            raise PermissionError(32, "held open by another program")
        real(src, dst)

    with monkeypatch.context() as held_open:
        held_open.setattr("agent_runtime.skills.install.os.replace", held)
        refused = install_harness_skill(skill)
    assert not refused.ok and not refused.changed and "is not updated" in caplog.text
    assert (shared_root / skill / "SKILL.md").read_text(encoding="utf-8") == "# the person's own\n"
    assert not [p for p in shared_root.iterdir() if p.name.startswith((".install-", ".backup-"))]
    assert install_harness_skill(skill).ok
    assert "# the person's own\n" in [
        p.read_text(encoding="utf-8") for p in shared_root.glob(f".archive/{skill}-*/SKILL.md")]


def test_harness_skill_install_allows_readiness_from_temp_home(tmp_path, monkeypatch):
    from agent_runtime.agent_readiness import profile_readiness_for_persona
    from agent_runtime.skills import install_harness_skills

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    results = install_harness_skills()
    assert all(result.ok for result in results)

    qa = _persona(id="qa", role="qa", skills=["local/harness-qa-verdict"])
    readiness = profile_readiness_for_persona(qa)

    assert readiness["missing_skills"] == []
    assert readiness["skill_hash_mismatches"] == []


def test_harness_skill_install_repairs_hash_mismatch(tmp_path, monkeypatch):
    from agent_runtime.skills import harness_skill_hash_mismatches, install_harness_skill

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    first = install_harness_skill("harness-runtime-model")
    assert first.ok is True
    assert first.changed is True

    installed = Path(first.destination)
    installed.write_text(installed.read_text(encoding="utf-8") + "\n# stale local edit\n", encoding="utf-8")
    assert harness_skill_hash_mismatches(["harness-runtime-model"]) == ["harness-runtime-model"]

    repaired = install_harness_skill("harness-runtime-model")
    assert repaired.ok is True
    assert repaired.changed is True
    assert harness_skill_hash_mismatches(["harness-runtime-model"]) == []


def test_harness_install_receipt_hashes_and_installs_the_complete_package(
    tmp_path, monkeypatch
):
    from agent_runtime.skills import install as skill_install

    source_root = tmp_path / "source"
    package = source_root / "package-skill"
    (package / "references").mkdir(parents=True)
    (package / "SKILL.md").write_text(
        "---\nname: package-skill\n---\nbody\n", encoding="utf-8"
    )
    (package / "references" / "contract.md").write_text(
        "contract\n", encoding="utf-8"
    )
    shared = tmp_path / "shared"
    monkeypatch.setattr(skill_install, "HARNESS_SKILLS", frozenset({"package-skill"}))
    monkeypatch.setattr(skill_install, "harness_skill_source_root", lambda: source_root)
    monkeypatch.setattr(skill_install, "get_shared_skills_dir", lambda: shared)

    receipt = skill_install.install_harness_skill("package-skill")

    assert receipt.ok is True
    assert receipt.source_hash == receipt.installed_hash
    assert (shared / "package-skill" / "references" / "contract.md").read_text(
        encoding="utf-8"
    ) == "contract\n"


def test_harness_skill_cli_defaults_to_persona_profiles(monkeypatch, capsys):
    from agent_runtime.skills import SkillInstallResult

    calls: list[str] = []
    result = SkillInstallResult(
        skill="harness-qa-verdict",
        source="source",
        destination="destination",
        source_hash="sha256:1",
        installed_hash="sha256:1",
        installed=True,
        changed=False,
        ok=True,
    )

    monkeypatch.setattr(init_commands, "load_agent_runtime_config", lambda: object())
    monkeypatch.setattr(workspace_commands, "load_agent_runtime_config", lambda: object())
    monkeypatch.setattr(init_commands, "ensure_persisted_personas", lambda _cfg: ["qa"])
    monkeypatch.setattr(workspace_commands, "ensure_persisted_personas", lambda _cfg: ["qa"])
    from agent_runtime.skills import install as skill_install

    monkeypatch.setattr(skill_install, "install_harness_skills_for_personas", lambda _personas: calls.append("personas") or [result])
    monkeypatch.setattr(skill_install, "install_harness_skills", lambda: calls.append("active") or [result])

    assert init_commands._cmd_install_harness_skills(SimpleNamespace(active_profile_only=False, json=True)) == 0
    assert calls == ["personas"]
    assert '"ok": true' in capsys.readouterr().out

    assert init_commands._cmd_install_harness_skills(SimpleNamespace(active_profile_only=True, json=True)) == 0
    assert calls == ["personas", "active"]
