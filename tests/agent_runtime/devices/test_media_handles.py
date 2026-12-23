"""Gateway Stage 8: the handle namespace, before any transport is involved.

What is worth pinning here is the PREDICATE — what becomes a handle, what a
handle refuses, and the order the refusals are decided in. The wire half (a
paired device over real TLS fetching real bytes) is
``test_gateway_media_fetch_e2e.py``; a unit test cannot falsify that, and a wire
test cannot isolate this.
"""

from __future__ import annotations

import hashlib

import pytest

from agent_runtime.chat_media import artifacts, declarations, digests, grammar, mint
from agent_runtime.device_media.media_handles.scope import (
    build_media_scope, read_artifact_bytes, resolve_handle,
)
from tests._downstream.state_db_scope import seed_chat_message


# ── the fixtures ────────────────────────────────────────────────────────────


def _png(size: int = 64) -> bytes:
    """Bytes that are not a real PNG and do not need to be — nothing in this
    lane decodes an image; the extension is what selects the media type."""

    return b"\x89PNG\r\n\x1a\n" + b"x" * max(0, size - 8)


@pytest.fixture(autouse=True)
def _clean_memo():
    digests.MEMO.clear()
    yield
    digests.MEMO.clear()


# ── the declaration grammar ─────────────────────────────────────────────────


def test_a_declaration_is_a_whole_line_an_absolute_path_and_an_image():
    assert declarations.parse_media_declaration(r"MEDIA:X:\shots\a.png") == r"X:\shots\a.png"
    assert declarations.parse_media_declaration("MEDIA:/var/shots/a.png") == "/var/shots/a.png"
    # Trailing sentence punctuation and a whole-line backtick wrap, exactly as
    # the launcher's parser tolerates them.
    assert declarations.parse_media_declaration(r"MEDIA:X:\shots\a.png.") == r"X:\shots\a.png"
    assert declarations.parse_media_declaration(r"`MEDIA:X:\shots\a.png`") == r"X:\shots\a.png"
    assert declarations.parse_media_declaration(r"MEDIA:'X:\a b\c.png'") == r"X:\a b\c.png"


def test_the_prose_that_TEACHES_the_protocol_never_becomes_a_handle():
    """The runtime's own prompt and half the skill docs contain this literal
    string. It is neither absolute nor an image, and both gates catch it."""

    assert declarations.parse_media_declaration("MEDIA:<absolute path> line verbatim") is None
    assert declarations.parse_media_declaration("MEDIA:` path could be produced.") is None


def test_a_non_image_declaration_is_not_in_the_namespace_at_all():
    """The decision the module docstring argues: the largest MEDIA-delivered
    artifact on this machine is a 1.1 GB MP4."""

    assert declarations.parse_media_declaration(r"MEDIA:X:\clips\proof.mp4") is None
    assert declarations.parse_media_declaration("MEDIA:/home/me/.ssh/id_rsa") is None
    assert declarations.parse_media_declaration(r"MEDIA:X:\docs\report.pdf") is None


def test_a_relative_path_is_not_a_declaration_because_it_names_no_one_file():
    assert declarations.parse_media_declaration("MEDIA:shots/a.png") is None
    assert declarations.parse_media_declaration("MEDIA:../../../etc/a.png") is None


def test_lowercase_is_prose_the_way_both_parsers_already_agree():
    assert declarations.parse_media_declaration(r"media:X:\shots\a.png") is None


def test_declarations_come_back_in_order_and_deduplicated():
    text = (
        "before\n"
        r"MEDIA:X:\shots\a.png" + "\n"
        "middle\n"
        r"MEDIA:X:\shots\b.png" + "\n"
        r"MEDIA:X:\shots\a.png" + "\n"
    )
    assert declarations.media_declarations(text) == [r"X:\shots\a.png", r"X:\shots\b.png"]
    assert declarations.media_declarations(None) == []
    assert declarations.media_declarations("no sentinel here") == []


# ── the derivation ──────────────────────────────────────────────────────────


def test_the_artifact_cap_truncates_and_SAYS_it_truncated(tmp_path):
    texts = []
    for index in range(5):
        shot = tmp_path / f"shot{index}.png"
        shot.write_bytes(_png(32 + index))
        texts.append(f"MEDIA:{shot}")
    seed_chat_message("persona_chat_s", "\n".join(texts))

    scope = build_media_scope(max_artifacts=2)

    assert len(scope.artifacts) == 2
    assert scope.truncated is True


# ── the boundary ────────────────────────────────────────────────────────────


def _one_artifact_scope(tmp_path, *, size: int = 256):
    shot = tmp_path / "proof.png"
    shot.write_bytes(_png(size))
    artifact = mint.artifact_for(str(shot))
    return artifacts.MediaScope({artifact.handle: artifact}, 1, 1, False), shot


def test_a_path_shaped_argument_is_refused_by_the_GRAMMAR_before_any_disk_touch(
    tmp_path, monkeypatch
):
    """The ordering IS the security property. If a path could reach a ``stat``
    at all there would be a traversal surface to argue about; there is not one,
    because nothing downstream of the grammar check ever runs."""

    scope, shot = _one_artifact_scope(tmp_path)

    def _explode(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("a refused handle reached the filesystem")

    monkeypatch.setattr("pathlib.Path.stat", _explode)
    monkeypatch.setattr("pathlib.Path.open", _explode)

    for hostile in (
        str(shot),
        "../../../etc/passwd",
        r"C:\Windows\win.ini",
        "sha256:" + "z" * 64,
        "sha256:" + "a" * 63,
        "",
        None,
        7,
    ):
        refusal = resolve_handle(hostile, scope)
        assert isinstance(refusal, artifacts.MediaRefusal), hostile
        assert refusal.reason == grammar.REASON_HANDLE_INVALID, hostile


def test_a_well_formed_handle_nobody_declared_is_unknown_and_says_nothing_more(
    tmp_path,
):
    """Guessed, deleted-since and never-existed are ONE answer on purpose: three
    would let a caller probe the install by watching which one it got."""

    scope, _ = _one_artifact_scope(tmp_path)

    refusal = resolve_handle("sha256:" + "0" * 64, scope)

    assert isinstance(refusal, artifacts.MediaRefusal)
    assert refusal.refusal_data() == {"reason": grammar.REASON_UNKNOWN_HANDLE}


def test_the_read_re_checks_both_the_size_and_the_digest(tmp_path):
    """A scope is a stat from a moment ago. A file that GREW must not be read
    whole into this process, and a file that CHANGED must not be served under a
    handle that promised other bytes — a poisoned content-addressed cache has no
    invalidation protocol that can ever reach it."""

    scope, shot = _one_artifact_scope(tmp_path)
    artifact = next(iter(scope.artifacts.values()))

    assert read_artifact_bytes(artifact) == _png(256)

    shot.write_bytes(_png(300))
    changed = read_artifact_bytes(artifact)
    assert isinstance(changed, artifacts.MediaRefusal)
    assert changed.reason == grammar.REASON_UNKNOWN_HANDLE

    shot.write_bytes(_png(grammar.MAX_FETCH_BYTES + 2))
    grew = read_artifact_bytes(artifact)
    assert isinstance(grew, artifacts.MediaRefusal)
    assert grew.reason == grammar.REASON_ARTIFACT_TOO_LARGE

    shot.unlink()
    gone = read_artifact_bytes(artifact)
    assert isinstance(gone, artifacts.MediaRefusal)
    assert gone.reason == grammar.REASON_ARTIFACT_UNREADABLE


# ── the constants this module borrowed rather than minted ───────────────────


def test_the_image_set_and_the_cap_have_not_drifted_from_the_gateways():
    """``agent_runtime`` does not import ``gateway`` on any hot path, so the
    parity is asserted HERE. A comment saying "copied from" is a comment; this
    fails when somebody edits one of the two."""

    api_server = pytest.importorskip("gateway.platforms.api_server")

    assert grammar.IMAGE_EXTENSIONS == frozenset(api_server._MEDIA_IMG_EXT)
    assert grammar.MEDIA_TYPES == api_server._MEDIA_MIME
    assert grammar.MAX_FETCH_BYTES == api_server._MEDIA_DATA_URL_MAX_BYTES


def test_the_mint_is_spelled_once():
    assert grammar.handle_for_bytes(b"abc") == "sha256:" + hashlib.sha256(b"abc").hexdigest()
    assert grammar.HANDLE_RE.match(grammar.handle_for_bytes(b""))


def test_a_file_line_declares_only_a_file_directly_in_the_operator_file_store(isolate_agent_runtime_root):
    from agent_runtime.chat_media import declarations
    from agent_runtime.chat_media.grammar import OPERATOR_FILES_DIRNAME
    from agent_runtime.install_roots import roots

    stored = roots.store_root() / OPERATOR_FILES_DIRNAME / f"{'a' * 64}.txt"
    assert declarations.parse_media_declaration(f"FILE:{stored}") == str(stored)
    for line in (f"FILE:{stored.parent.parent / stored.name}", f"FILE:{stored.parent}/../{stored.name}", f"MEDIA:{stored}"):
        assert declarations.parse_media_declaration(line) is None
