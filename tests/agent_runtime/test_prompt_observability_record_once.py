"""The prompt evidence turns of before the session owner stored, as it is read now (nothing writes a row any more).

A row carries its skill lists as content-hash refs into the catalog store, or, older still, inline. A frame reads only the
live roster's newest rows through the index: an absent or corrupt index reads as no rows, a dangling pointer as that
chat's absence, both typed; a read never writes.
"""

from __future__ import annotations

import copy
import json
import os

from agent_runtime.prompt_observability.agent_section import prompt_observability_section
from agent_runtime.prompt_observability import prompt_observability_archive_dir, prompt_observability_catalogs_dir, prompt_observability_dir, prompt_observability_index_path
from agent_runtime import prompt_observability as po
from tests.agent_runtime.chat_seed import old_prompt_row


# --------------------------------------------------------------------------- #
# Fixture material.
# --------------------------------------------------------------------------- #
def _skill(name: str, source: str = "persona_definition", **extra) -> dict:
    row = {
        "name": name,
        "kind": "skill",
        "status": "accessible",
        "hash_tracked": False,
        "source": source,
    }
    row.update(extra)
    return row


def _catalog(count: int = 24) -> list[dict]:
    return [
        _skill(
            f"skill-{index:03d}",
            source="installed_skill_catalog",
            category="harness",
            description=f"Installed skill number {index} with a realistic frontmatter description.",
            loadable=True,
        )
        for index in range(count)
    ]


def _accessible(count: int = 6) -> list[dict]:
    return [_skill(f"skill-{index:03d}") for index in range(count)]


def _final_model_input(message_bytes: int = 4000, messages: int = 6) -> dict:
    return {
        "schema_version": 1,
        "kind": "redaction_safe_final_model_input",
        "message_count": messages,
        "messages": [
            {
                "role": "system" if index == 0 else "user",
                "source": "model_input",
                "content": "x" * message_bytes,
                "truncated": False,
                "bytes": message_bytes,
                "sha256": None,
            }
            for index in range(messages)
        ],
        "tool_schema": {
            "schema_version": 1,
            "kind": "actual_model_tools",
            "final_model_tools": ["file_read", "skill_view"],
            "tool_count": 2,
            "json_bytes": 48_000,
        },
    }


def _canonical_row(
    context_id: str,
    *,
    instance_id: str,
    session_id: str,
    persona_id: str = "dev",
    catalog: list | None = None,
    accessible: list | None = None,
    fmi: dict | None = None,
) -> dict:
    """A realistic post-C1 BUILT row (canonical two lists, no aliases)."""

    return {
        "context_id": context_id,
        "prompt_mode": "normal_hermes_profile_chat",
        "persona_id": persona_id,
        "persona_instance_id": instance_id,
        "profile": "dev",
        "session_id": session_id,
        "accessible_skills": copy.deepcopy(accessible if accessible is not None else _accessible()),
        "available_skills": copy.deepcopy(catalog if catalog is not None else _catalog()),
        "used_skills": [],
        "chat_history_context": [
            {"role": "operator", "text": "hello", "timestamp": "", "source": "persona_chat_history"}
        ],
        "final_model_input": copy.deepcopy(fmi if fmi is not None else _final_model_input()),
        "model_selection": {"effective_provider": "openai-codex", "effective_model": "gpt-5.5"},
        "turn_usage": {
            "api_calls": 2,
            "prompt_tokens": 9000,
            "input_tokens": 1000,
            "output_tokens": 400,
            "cache_read_tokens": 8000,
            "cache_write_tokens": 0,
            "reasoning_tokens": 0,
            "first_call_prompt_tokens": 4200,
        },
    }


def _legacy_row(canonical: dict) -> dict:
    """The pre-C1 persisted shape: canonical lists PLUS the two alias copies."""

    row = copy.deepcopy(canonical)
    if isinstance(row.get("available_skills"), list):
        row["skills_catalog"] = copy.deepcopy(row["available_skills"])
    if isinstance(row.get("accessible_skills"), list):
        row["skills"] = copy.deepcopy(row["accessible_skills"])
    return row


def _write_legacy_file(row: dict, mtime: float) -> None:
    """Persist a row the way the PRE-C1 chokepoint did: inline lists, alias
    keys, ``indent=2`` — bypassing the new chokepoint entirely."""

    root = prompt_observability_dir()
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{row['context_id']}.json"
    path.write_text(
        json.dumps(row, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    os.utime(path, (mtime, mtime))


def _persist_new(row: dict, mtime: float) -> None:
    old_prompt_row(row, at=mtime)


def _instance(instance_id: str, session_id: str, persona_id: str = "dev"):
    from types import SimpleNamespace

    return SimpleNamespace(
        id=instance_id,
        persona_id=persona_id,
        default_chat_session_id=session_id,
        goal_id=None,
    )


def _persona(persona_id: str = "dev"):
    from types import SimpleNamespace

    return SimpleNamespace(
        id=persona_id,
        hermes_profile="dev",
        display_name="Dev Agent",
        role="dev",
        skills=["skill-000"],
    )


def test_skills_catalog_by_hash_is_an_o1_store_read(isolate_agent_runtime_root):
    row = _canonical_row("ctx_store_hit", instance_id="personainst_a", session_id="sess_a")
    old_prompt_row(row)
    ref = po.hoist._skills_list_content_hash(row["available_skills"])

    # Remove every persisted ctx row: the legacy walk has NOTHING to find, so a
    # successful resolve proves the content-addressed store lane, not the walk.
    for path in prompt_observability_dir().glob("*.json"):
        path.unlink()
    assert po.skills_catalog_by_hash(ref) == row["available_skills"]


def test_skills_catalog_by_hash_materializes_a_live_projection_miss(
    isolate_agent_runtime_root,
):
    """A hash advertised for a configured agent may have no chat-time row yet.

    The explicit fetch verb must rebuild that live projection once, cache its
    immutable bodies, and make the next lookup an O(1) store hit.  Ordinary
    snapshot reads remain write-free; only the operator-requested detail fetch
    is allowed to materialize this derived cache.
    """

    catalog = _catalog(3)
    ref = po.hoist._skills_list_content_hash(catalog)
    calls = []

    def fake_build_snapshot(*, prompt_skills_catalogs=None, **_kwargs):
        calls.append(True)
        assert prompt_skills_catalogs is not None
        prompt_skills_catalogs[ref] = copy.deepcopy(catalog)
        return {}

    assert po.catalog_store.load_skills_catalog_from_store(ref) is None
    # No builder, no rebuild: the store module never imports the snapshot lane.
    assert po.skills_catalog_by_hash(ref) is None
    assert calls == []
    assert po.skills_catalog_by_hash(ref, materialize=fake_build_snapshot) == catalog
    assert calls == [True]
    assert po.catalog_store.load_skills_catalog_from_store(ref) == catalog

    # The immutable body is now a direct store hit.  A second lookup must not
    # rebuild the live projection.
    assert po.skills_catalog_by_hash(ref, materialize=fake_build_snapshot) == catalog
    assert calls == [True]


def test_corrupt_catalog_store_file_is_a_typed_miss(isolate_agent_runtime_root):
    # Sabotage (C1 acceptance): a corrupt/tampered store file must be a MISS —
    # never fake content served under a hash it doesn't match.
    row = _canonical_row("ctx_corrupt", instance_id="personainst_a", session_id="sess_a")
    old_prompt_row(row)
    ref = po.hoist._skills_list_content_hash(row["available_skills"])
    catalog_path = prompt_observability_catalogs_dir() / f"{ref}.json"

    # Tamper 1: valid JSON, wrong content — the integrity re-hash catches it.
    catalog_path.write_text(json.dumps([{"name": "tampered"}]), encoding="utf-8")
    assert po.catalog_store.load_skills_catalog_from_store(ref) is None
    # The persisted ROW still resolves nothing through the walk (it carries a
    # ref, not an inline list) — an honest miss, never the tampered payload.
    resolved = po.skills_catalog_by_hash(ref)
    assert resolved is None or resolved == row["available_skills"]
    assert resolved != [{"name": "tampered"}]

    # Tamper 2: invalid JSON — same typed miss.
    catalog_path.write_text("{not json", encoding="utf-8")
    assert po.catalog_store.load_skills_catalog_from_store(ref) is None


def test_legacy_inline_rows_still_resolve_via_walk(isolate_agent_runtime_root):
    # Rows persisted BEFORE the store existed carry inline lists and no store
    # entry; the pre-C1 walk remains their resolve lane (intent preserved from
    # the landed S8 hit/miss coverage).
    catalog = _catalog(4)
    legacy = _legacy_row(
        _canonical_row(
            "ctx_legacy_walk",
            instance_id="personainst_legacy",
            session_id="sess_legacy",
            catalog=catalog,
        )
    )
    _write_legacy_file(legacy, mtime=1_700_000_100.0)
    ref = po.hoist._skills_list_content_hash(catalog)
    assert (prompt_observability_catalogs_dir() / f"{ref}.json").exists() is False
    assert po.skills_catalog_by_hash(ref) == catalog


# --------------------------------------------------------------------------- #
# C2 — roster-keyed reads: I/O is O(live roster), typed misses, heal.
# --------------------------------------------------------------------------- #
def _seed_many_lanes(lane_count: int = 6, rows_per_lane: int = 2) -> None:
    for lane in range(lane_count):
        for row_index in range(rows_per_lane):
            _persist_new(
                _canonical_row(
                    f"ctx_l{lane}_r{row_index}",
                    instance_id=f"personainst_l{lane}",
                    session_id=f"sess_l{lane}",
                    catalog=_catalog(3),
                ),
                mtime=1_700_000_000.0 + lane * 10 + row_index,
            )


def test_frame_read_is_roster_sized(isolate_agent_runtime_root):
    _seed_many_lanes(lane_count=6, rows_per_lane=2)
    total_live_files = len(list(prompt_observability_dir().glob("*.json")))
    assert total_live_files == 12

    section = prompt_observability_section(
        personas=[_persona()],
        persona_instances=[
            _instance("personainst_l0", "sess_l0"),
            _instance("personainst_l1", "sess_l1"),
        ],
    )
    read = section["chat_contexts_ref"]["read"]
    assert read["index_misses"] == 0
    # The measured before/after: the legacy path parsed min(dir, 50) files per
    # full core (12 here, 50/4.51MB live); the roster-keyed path reads exactly
    # one file per live lane. Ratchet: never above the roster size.
    assert read["files_read"] <= 2, read
    print(f"\nC2 full-core ctx I/O: legacy path would read {total_live_files} files; "
          f"index path read {read['files_read']}")
    # The four stale lanes are accounted, never silently skipped.
    assert section["chat_contexts_ref"]["count"] == 4
    live_ids = {row["persona_instance_id"] for row in section["chat_contexts"]}
    assert live_ids == {"personainst_l0", "personainst_l1"}


def test_frame_read_excludes_old_sessions_for_live_instance(isolate_agent_runtime_root):
    _persist_new(
        _canonical_row(
            "ctx_old_session",
            instance_id="personainst_live",
            session_id="sess_old",
            catalog=_catalog(3),
        ),
        mtime=1_700_000_000.0,
    )
    _persist_new(
        _canonical_row(
            "ctx_current_session",
            instance_id="personainst_live",
            session_id="sess_current",
            catalog=_catalog(3),
        ),
        mtime=1_700_000_100.0,
    )

    section = prompt_observability_section(
        personas=[_persona()],
        persona_instances=[_instance("personainst_live", "sess_current")],
    )

    read = section["chat_contexts_ref"]["read"]
    assert read["files_read"] == 1
    assert {row["context_id"] for row in section["chat_contexts"]} <= {
        "ctx_current_session"
    }
    assert section["chat_contexts_ref"]["count"] == 1


def test_a_deleted_indexed_file_is_a_typed_miss(isolate_agent_runtime_root):
    _seed_many_lanes(lane_count=2, rows_per_lane=2)
    # Sabotage: delete lane 0's newest row OUTSIDE the chokepoint.
    (prompt_observability_dir() / "ctx_l0_r1.json").unlink()

    # A typed miss; the lane reads as absent, no glob (read-only).
    section = prompt_observability_section(
        personas=[_persona()],
        persona_instances=[_instance("personainst_l0", "sess_l0")],
    )
    read = section["chat_contexts_ref"]["read"]
    assert (read["index_misses"], read["index_status"]) == (1, "miss")
    ids = {row.get("context_id") for row in section["chat_contexts"]}
    assert not ids & {"ctx_l0_r0", "ctx_l0_r1"}


def test_a_corrupt_index_reads_no_rows_and_is_left_alone(isolate_agent_runtime_root):
    _seed_many_lanes(lane_count=1, rows_per_lane=1)
    prompt_observability_index_path().write_text("{corrupt", encoding="utf-8")

    # Read: typed absence, no glob, NO write (the read path never heals).
    section = prompt_observability_section(
        personas=[_persona()],
        persona_instances=[_instance("personainst_l0", "sess_l0")],
    )
    read = section["chat_contexts_ref"]["read"]
    assert read["index_status"] == "absent_or_corrupt"
    assert "ctx_l0_r0" not in {row.get("context_id") for row in section["chat_contexts"]}
    assert prompt_observability_index_path().read_text(encoding="utf-8") == "{corrupt"


def test_archived_rows_resolve_through_prompt_context_fetch_lane(isolate_agent_runtime_root):
    # The chat_contexts_ref fetch verb (`harness prompt-context show`) resolves archived rows too.
    old_prompt_row(_canonical_row("ctx_fetch_0", instance_id="personainst_f", session_id="sess_f", catalog=_catalog(2)))
    prompt_observability_archive_dir().mkdir(parents=True)
    (prompt_observability_dir() / "ctx_fetch_0.json").rename(prompt_observability_archive_dir() / "ctx_fetch_0.json")
    row = po.load_persisted_context_row("ctx_fetch_0")
    assert row is not None and row["context_id"] == "ctx_fetch_0"
    # final_model_input survives on the archived row as well (asserted off the
    # row itself since S54 removed the callerless on-demand accessor).
    assert row["final_model_input"].get("evicted") is not True
    # Honest miss for an unknown id — never a fabricated row.
    assert po.load_persisted_context_row("ctx_never_existed") is None
