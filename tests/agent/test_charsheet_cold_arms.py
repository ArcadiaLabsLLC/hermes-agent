"""Cases for the statements no charsheet test reached (COLD in
``scripts/unreachable_branch_report.py``, runtime-queue row, w5-rt 2026-10-02).

Each arm is a failure path a real host produces — a corrupt file, a lock whose
mtime vanished between read and stat, a full disk under the holder record, a
replace that fails mid-write — so each is given a case rather than deleted.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest

from agent_runtime.agents import draft_lock
from agent_runtime.agents import revisions as revisions_module
from agent_runtime.agents import DRAFT_FILENAME, CharacterDraft, drafts_dir
from agent_runtime.agents import STATE_FILENAME, ImageRevisionStore


@pytest.fixture(autouse=True)
def _hermes_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))


def _write_draft(draft_id: str, text: str) -> None:
    directory = drafts_dir() / draft_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / DRAFT_FILENAME).write_text(text, encoding="utf-8")


# ── agent_runtime/agents/characters/charsheet/draft/draft.py ─────────────────────────────────────────


def test_a_draft_file_that_is_not_json_is_named_corrupt():
    _write_draft("d_bad", "{not json")
    with pytest.raises(ValueError, match="corrupt draft file"):
        CharacterDraft.load("d_bad")


def test_list_drafts_skips_an_unreadable_draft_and_keeps_the_rest(caplog):
    _write_draft("d_bad", "{not json")
    _write_draft("d_ok", json.dumps({"id": "d_ok"}))
    with caplog.at_level(logging.WARNING):
        listed = CharacterDraft.list_drafts()
    assert [draft.directory.name for draft in listed] == ["d_ok"]
    assert "skipping unreadable draft d_bad" in caplog.text


# ── agent_runtime/agents/characters/charsheet/draft_lock.py ──────────────────────────────────────────


def test_a_holder_whose_lock_vanished_before_stat_reads_age_zero(tmp_path, monkeypatch):
    lock = tmp_path / "gen.lock"
    lock.write_text(json.dumps({"pid": 7}), encoding="utf-8")
    real_stat = Path.stat

    def stat(self, *args, **kwargs):
        if self == lock:
            raise FileNotFoundError(str(self))
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)
    holder = draft_lock._read_holder(lock)
    assert holder["pid"] == 7 and holder["age_seconds"] == 0.0


def test_a_claim_whose_holder_record_cannot_be_written_still_holds(tmp_path, monkeypatch, caplog):
    lock = tmp_path / "gen.lock"

    def dump(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(draft_lock.json, "dump", dump)
    with caplog.at_level(logging.WARNING):
        assert draft_lock._claim(lock, {"pid": 1}) is True
    assert lock.is_file()
    assert "holder record not written" in caplog.text
    assert draft_lock._claim(lock, {"pid": 2}) is False  # positive control: the claim excludes


# ── agent_runtime/agents/characters/charsheet/revisions.py ───────────────────────────────────────────


def _failing_replace(monkeypatch, *, target_name: str):
    real_replace = os.replace

    def replace(src, dst, *args, **kwargs):
        if Path(dst).name == target_name:
            raise OSError("replace failed")
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(revisions_module.os, "replace", replace)


def _debris(root: Path) -> list[str]:
    return sorted(p.name for p in root.rglob("*") if p.is_file() and p.name.endswith(revisions_module._TMP_SUFFIX))


def test_a_state_write_that_fails_leaves_no_temp_file(tmp_path, monkeypatch):
    source = tmp_path / "a.png"
    source.write_bytes(b"a")
    store = ImageRevisionStore(tmp_path / "rev")
    _failing_replace(monkeypatch, target_name=STATE_FILENAME)
    with pytest.raises(OSError, match="replace failed"):
        store.propose("row@walk@e", source, note="n")
    assert _debris(tmp_path / "rev") == []


def test_an_image_copy_that_fails_leaves_no_temp_file(tmp_path, monkeypatch):
    source = tmp_path / "a.png"
    source.write_bytes(b"a")
    store = ImageRevisionStore(tmp_path / "rev")
    real_replace = os.replace

    def replace(src, dst, *args, **kwargs):
        if Path(dst).name != STATE_FILENAME:
            raise OSError("replace failed")
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(revisions_module.os, "replace", replace)
    with pytest.raises(OSError, match="replace failed"):
        store.propose("row@walk@e", source, note="n")
    assert _debris(tmp_path / "rev") == []


# ── agent_runtime/agents/characters/charsheet/draft/ package (draft.py was split into it) ────────────

from types import SimpleNamespace

from agent_runtime.agents import _support
from agent_runtime.agents import MANIFEST_FILENAME, SHEET_FILENAME, characters_dir, sprite_payload
from agent_runtime.agents import Composer
from agent_runtime.agents import sheet_revision


def test_the_revision_of_a_missing_sheet_is_empty(tmp_path):
    assert sheet_revision(tmp_path / "absent.webp") == ""


def test_an_installed_character_with_a_corrupt_manifest_is_named_corrupt():
    directory = characters_dir() / "hero"
    directory.mkdir(parents=True)
    (directory / MANIFEST_FILENAME).write_text("{not json", encoding="utf-8")
    (directory / SHEET_FILENAME).write_bytes(b"x")
    with pytest.raises(ValueError, match="corrupt manifest"):
        sprite_payload("hero")


def test_a_corrupt_prior_manifest_does_not_block_composing_over_the_slug():
    directory = characters_dir() / "hero"
    directory.mkdir(parents=True)
    (directory / MANIFEST_FILENAME).write_text("{not json", encoding="utf-8")
    composer = Composer(SimpleNamespace(slug="hero", id="d_new"))
    assert composer._guard_slug() == directory
    # Positive control: a readable manifest from another draft refuses.
    (directory / MANIFEST_FILENAME).write_text(json.dumps({"draftId": "d_other"}), encoding="utf-8")
    with pytest.raises(ValueError, match="already installed from draft d_other"):
        composer._guard_slug()


# ── agent_runtime/agents/characters/charsheet/_support.py ────────────────────────────────────────────


@pytest.mark.parametrize("write", [
    lambda path: _support.write_json_atomic(path, {"a": 1}),
    lambda path: _support.write_bytes_atomic(path, b"a"),
])
def test_an_atomic_write_that_fails_leaves_no_temp_file(tmp_path, monkeypatch, write):
    def replace(_src, _dst, *args, **kwargs):
        raise OSError("replace failed")

    monkeypatch.setattr(_support.os, "replace", replace)
    with pytest.raises(OSError, match="replace failed"):
        write(tmp_path / "out" / "f.json")
    assert list((tmp_path / "out").iterdir()) == []


# ── the charsheet's last unreached arms (unreachable_branch_report, 2026-10-02) ──

from PIL import Image

from agent_runtime.agents import fake_draftsman, pipeline
from agent_runtime.agents.characters.charsheet import prompts
from agent_runtime.agents import DraftsmanCannotRead, slots_for
from agent_runtime.agents import frame_x_bounds


@pytest.mark.parametrize("frame_count", [0, -1, True, 2.0, "3"])
def test_frame_bounds_refuses_a_frame_count_that_is_not_a_positive_int(frame_count):
    with pytest.raises(ValueError, match="frame_count must be an integer >= 1"):
        frame_x_bounds(Image.new("RGBA", (40, 10)), frame_count)


def test_a_single_frame_row_is_the_whole_strip_untrimmed():
    strip = Image.new("RGBA", (40, 10), (255, 0, 255, 255))
    strip.paste((0, 0, 0, 255), (15, 2, 25, 8))
    assert frame_x_bounds(strip, 1) == [(0, 40)]


def _turnaround(directions=("s", "e", "n", "w")) -> str:
    return prompts.build_turnaround_prompt("an arrow knight", tuple(directions))


def test_a_turnaround_whose_slot_list_disagrees_with_its_layout_is_refused():
    prompt = _turnaround()
    first = next(line for line in prompt.splitlines() if " Pose 1 (leftmost is pose 1), direction " in line)
    with pytest.raises(DraftsmanCannotRead, match="names 3 slots in its list and 4 in its LAYOUT line"):
        slots_for(prompt.replace(first + "\n", "", 1), pipeline.PREFIX_TURNAROUND)


def test_a_view_prefix_naming_an_unknown_direction_is_refused():
    with pytest.raises(DraftsmanCannotRead, match="unknown direction 'zz'"):
        slots_for(prompts.build_direction_view_prompt("an arrow knight", "n"), pipeline.view_prefix("zz"))


def test_a_row_prompt_facing_an_unknown_direction_is_refused():
    prompt = prompts.build_directional_row_prompt("walk", "e", 3, "an arrow knight")
    assert "This is the E facing" in prompt
    with pytest.raises(DraftsmanCannotRead, match="unknown direction 'q'"):
        slots_for(prompt.replace("This is the E facing", "This is the Q facing"), pipeline.row_prefix("walk-e"))


def test_the_scratch_directory_falls_back_to_a_process_temp_when_the_home_cannot_hold_it(monkeypatch, tmp_path):
    import hermes_constants

    def unreadable_home():
        raise OSError("no home")

    monkeypatch.setattr(fake_draftsman, "_OUT_DIR", None)
    monkeypatch.setattr(fake_draftsman.tempfile, "tempdir", str(tmp_path))
    # Scoped to the call: a ``get_hermes_home`` that raises must not outlive it into fixture teardown.
    with monkeypatch.context() as patch:
        patch.setattr(hermes_constants, "get_hermes_home", unreadable_home)
        out = fake_draftsman._out_dir()
    assert out.parent == tmp_path and out.name.startswith("hermes-fake-draftsman-")
