"""Defect (b): the specialized pull appliers had NO admission scan.

``pull_realm_sync`` runs ``_assert_no_secret_artifacts`` over the artifacts the
GENERIC write-loop maps — and only those. Office, skill and profile-file
families are all EXCLUDED from that loop by design, which meant nothing scanned
them on the way in. ``sync_admission`` is the one guard they now share; these
tests pin the posture (secrets everywhere, portability over WIRING only) and the
per-entity isolation that keeps one hostile payload from aborting a pull — or,
worse, from deleting the member's own copy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_runtime.realm_kit.sync_admission import PROSE_KEYS, prune_prose
from agent_runtime import realm_kit
from agent_runtime.realm_kit import (
    content_refusal, file_contains_secret_assignment, path_refusal, payload_refusal, refuse_entity, refuse_package,
    sync_admission)
from agent_runtime.realm_publishing import push
from agent_runtime.realm_sync import _assert_no_secret_artifacts


# ── posture ────────────────────────────────────────────────────────────────


def test_secrets_are_refused_in_content_and_payload():
    assert content_refusal(b'api_key = "sk-test-secret-value-123456"')[0] == "secret_shaped_value"
    assert content_refusal(b"just prose about api keys") is None
    # A secret embedded INSIDE a value (the persona-config lane's shape)…
    assert payload_refusal({"note": "api_key: sk-abcdefghijklmnopqrstuvwxyz"})[0] == "secret_shaped_value"
    # …including under a PROSE key: the prose exemption is a PORTABILITY
    # exemption only. Secrets are never exempt, anywhere.
    assert payload_refusal({"description": "api_key: sk-abcdefghijklmnopqrstuvwxyz"})[0] == "secret_shaped_value"
    # …and a secret carried as a FIELD, which JSON quoting hides from the raw
    # assignment regex ("token": "…" has a quote between the key and the colon).
    assert payload_refusal({"token": "abcdefghijklmnopqrstuv"})[0] == "secret_shaped_value"
    assert payload_refusal({"items": [{"password": "abcdefghijklmnopqrstuv"}]})[0] == "secret_shaped_value"
    assert payload_refusal({"assignee": "dev", "labels": ["p0"]}) is None


def test_portability_scans_wiring_but_never_prose():
    """The false-positive class this subsystem has already paid for: a card
    description or a display name that MENTIONS an absolute path is English, not
    live wiring, and refusing it would drop legitimate content."""

    wiring = {"backing_profile": "X:\\Eternia\\profiles\\dev"}
    assert payload_refusal(wiring)[0] == "nonportable_path"

    for prose_key in sorted(PROSE_KEYS):
        prose = {prose_key: "see X:\\Eternia\\notes for context"}
        assert payload_refusal(prose) is None, prose_key


def test_prose_pruning_is_recursive_and_opt_outable():
    payload = {"items": [{"display_name": "X:\\a", "persona_id": "dev"}], "title": "X:\\b"}
    assert prune_prose(payload) == {"items": [{"persona_id": "dev"}]}
    # A payload that is 100% wiring (a persona definition) opts out entirely.
    assert prune_prose(payload, frozenset()) == payload
    assert payload_refusal(payload, prose_keys=frozenset())[0] == "nonportable_path"


def test_unsafe_and_secretish_paths_are_refused():
    for rel, code in (
        ("../escape.md", "unsafe_path"),
        ("/etc/passwd", "unsafe_path"),
        ("C:/windows/system32", "unsafe_path"),
        ("pkg/con/SKILL.md", "reserved_path_component"),
        ("pkg/.env/x", "secretish_path"),
        ("pkg/credentials/x", "secretish_path"),
        ("pkg/state.db", "secretish_path"),  # both markers match; secret-ish wins
        ("pkg/runs/x", "hard_excluded_path"),
    ):
        found = path_refusal(rel)
        assert found is not None and found[0] == code, rel
    assert path_refusal("personas/dev/prompt.md") is None
    assert path_refusal("memories/MEMORY.md") is None


def test_refuse_entity_reports_the_first_reason_with_the_entity_key():
    refusal = refuse_entity("board_1:card:c1", payload={"assignee": "/home/tony/repo/x"})
    assert refusal is not None
    assert refusal.as_dict() == {
        "key": "board_1:card:c1",
        "code": "nonportable_path",
        "message": refusal.message,
    }
    assert refuse_entity("clean", payload={"assignee": "dev"}) is None


def test_refuse_package_scans_every_file_and_never_portability(tmp_path):
    """A skill's documentation legitimately names absolute paths; only secrets and
    unsafe paths close the door."""

    pkg = tmp_path / "demo"
    (pkg / "references").mkdir(parents=True)
    (pkg / "SKILL.md").write_text("Run it from X:\\Eternia\\hermes-agent\n", encoding="utf-8")
    assert refuse_package("demo", pkg) is None

    (pkg / "references" / "notes.md").write_text('token: "abcdefghijklmnopqrstuvwxyz"\n', encoding="utf-8")
    refusal = refuse_package("demo", pkg)
    assert refusal is not None and refusal.code == "secret_shaped_value"


_LEAK = 'const api_key = "sk_live_0123456789abcdefXYZ";\n'


@pytest.mark.parametrize("text, leaks", [
    ("x" * 300 + " " + _LEAK, True),
    ("a: 1\ntoken" + " " * 700 + ":" + "\n" * 700 + "abcdefghijklmnopqrst", True),
    ("é" * 40 + "\npassword='abcdefghijklmnop'", True),
    ("mytoken" + "=" + "a" * 600, False),
    ("token: " + "short " * 100, False),
], ids=["line", "stretched", "accents", "longer word", "short values"])
def test_a_secret_across_two_pieces_is_found(tmp_path, monkeypatch, text, leaks):
    """Wherever the file is cut, the answer is the one for the whole text."""

    (file := tmp_path / "f").write_text(text, encoding="utf-8")
    for size in (1, 2, 3, 7, 16, 61, 257, 4096):
        monkeypatch.setattr(sync_admission, "_PIECE_BYTES", size)
        assert file_contains_secret_assignment(file) is leaks, size


def _synced(folder):
    files = [realm_kit.RealmSyncArtifact(kind="skill", source=file, relative_path=f"skills/demo/{file.name}",
                                         destination=file) for file in sorted(folder.iterdir())]
    with pytest.raises(realm_kit.RealmSyncError) as refused:
        _assert_no_secret_artifacts(files)
    return refused.value.code, str(refused.value)


def _published(folder):
    with pytest.raises(realm_kit.RealmSyncError) as refused:
        push._refuse_secrets(folder, sorted(file.name for file in folder.iterdir()), "realm-1")
    return refused.value.code, str(refused.value)


def _pulled(folder):
    refused = refuse_package("demo", folder)
    return refused.code, refused.message


@pytest.mark.parametrize("asks, holds, unread", [
    (_synced, "sync_secret_excluded", "sync_file_unreadable"),
    (_published, "sync_secret_excluded", "sync_file_unreadable"),
    (_pulled, "secret_shaped_value", "unreadable_file"),
])
def test_a_file_of_any_size_is_checked_and_one_that_cannot_be_read_stops_it_by_name(
        tmp_path, monkeypatch, asks, holds, unread):
    (tmp_path / "SKILL.md").write_text("Fine.", encoding="utf-8")
    (large := tmp_path / "large.js").write_bytes(b"x" * 1_100_000 + b"\n" + _LEAK.encode())
    code, said = asks(tmp_path)
    assert code == holds and "large.js" in said and "SKILL.md" not in said

    large.write_text("harmless", encoding="utf-8")
    read = sync_admission.file_pieces

    def held(path):
        if path == large:
            raise PermissionError(13, "in use by another process")
        return read(path)

    monkeypatch.setattr(sync_admission, "file_pieces", held)
    code, said = asks(tmp_path)
    assert code == unread and "large.js" in said and "SKILL.md" not in said


def test_a_private_key_in_a_large_file_is_not_published(tmp_path):
    (tmp_path / "bundle.txt").write_bytes(b"x" * 1_048_560 + b"\n-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n")
    assert _published(tmp_path)[0] == "sync_secret_excluded"


# ── the appliers actually run it ───────────────────────────────────────────


def _write_json(path: Path, payload: dict) -> None:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_office_pull_refuses_a_machine_shaped_actor(isolate_agent_runtime_root, tmp_path):
    from agent_runtime.realm_families.office_sync import apply_office_pull
    from agent_runtime.office import OfficeStore
    from agent_runtime.store import WorkspaceStore

    workspace = WorkspaceStore().create(name="W", realm_id="realm_test")
    store = OfficeStore()
    surface = store.ensure_surface(workspace.id)

    subtree = tmp_path / "subtree"
    office_dir = subtree / "store" / "office" / workspace.id
    _write_json(
        office_dir / "office.json",
        {
            "workspace_id": workspace.id,
            "folders": list(surface.folders),
            "archived_actor_keys": [],
            "schema_version": 1,
        },
    )
    _write_json(
        office_dir / "actors" / "dev.json",
        {
            "actor_key": "dev",
            "workspace_id": workspace.id,
            "persona_id": "dev",
            "backing_profile": "X:\\Eternia\\profiles\\dev",
            "items": [],
            "state": "active",
            "schema_version": 1,
        },
    )

    summary = apply_office_pull("realm_test", subtree)

    assert [row["code"] for row in summary.refused] == ["nonportable_path"]
    assert summary.adopted == 0
    assert store.scan_actors(workspace.id).actors == []
