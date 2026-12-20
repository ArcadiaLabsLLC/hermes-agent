"""``agent_runtime.serve.registry.serve_auth`` — the per-root secret minted before the socket.

The invariants under test are the ones a later transport slice will lean on:
the token is minted once and never rewritten, it is scoped to the root it was
asked about, and the value itself never leaves the module.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.serve import serve_auth
from agent_runtime.install_roots import SERVE_AUTH_TOKEN_FILENAME
from agent_runtime.serve import (
    ensure_token,
    read_token,
    serve_auth_token_path,
)


def test_first_boot_mints_a_256_bit_token(tmp_path):
    status = ensure_token(tmp_path)

    assert status.state == "minted"
    assert status.ok is True
    token = read_token(tmp_path)
    assert token is not None
    assert len(token) == 64  # 32 bytes, hex
    assert int(token, 16) >= 0  # it really is hex
    assert serve_auth_token_path(tmp_path).name == SERVE_AUTH_TOKEN_FILENAME


def test_a_second_boot_adopts_the_existing_token_byte_for_byte(tmp_path):
    """Rewriting would lock out every client already holding the value."""

    ensure_token(tmp_path)
    original = serve_auth_token_path(tmp_path).read_bytes()

    status = ensure_token(tmp_path)

    assert status.state == "present"
    assert serve_auth_token_path(tmp_path).read_bytes() == original


def test_each_runtime_root_gets_its_own_token(tmp_path):
    """QA lanes and worktree roots coexist; one root's token must not open another."""

    left = tmp_path / "root-a"
    right = tmp_path / "root-b"
    ensure_token(left)
    ensure_token(right)

    assert read_token(left) != read_token(right)


def test_the_status_payload_carries_the_posture_and_never_the_secret(tmp_path):
    status = ensure_token(tmp_path)
    token = read_token(tmp_path)

    payload = status.payload()

    assert payload == {"token_file": "minted"}
    assert token not in json.dumps({**payload, "path": status.path})


def test_an_unwritable_root_is_reported_as_a_typed_error_not_an_exception(tmp_path):
    """Boot must survive a root it cannot write; the state IS the report."""

    blocked = tmp_path / "not-a-directory"
    blocked.write_bytes(b"i am a file\n")

    status = ensure_token(blocked / "root")

    assert status.state.startswith("error:")
    assert status.ok is False


def test_an_interrupted_mint_self_heals_instead_of_wedging_the_root(tmp_path):
    """An EMPTY token file is not a token — and it must not be permanent.

    A process killed between the ``O_EXCL`` create and the write leaves a
    zero-byte file. Under mint-iff-absent, NOTHING ever repaired it: every
    later boot saw a file that exists, reported ``error:empty_token_file``, and
    every client was refused against a token nobody could hold. Replacing
    it is safe precisely because it is empty — an empty file's value is held by
    no client, so this cannot lock anyone out the way rotating a real token
    would.

    This test replaces one that asserted the wedge (it pinned the report, which
    was right, and the permanence, which was not).
    """

    path = serve_auth_token_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")

    status = ensure_token(tmp_path)

    assert status.state == "minted"
    token = read_token(tmp_path)
    assert token
    # And a later boot is an ordinary no-op, not a second heal.
    assert ensure_token(tmp_path).state == "present"
    assert read_token(tmp_path) == token


def test_two_healers_converge_on_one_token(tmp_path):
    """Both healers replace; the second rename wins the file. Neither may
    report a token it does not hold, so both read the file back."""

    path = serve_auth_token_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")

    first = serve_auth._heal_empty(path)
    second = serve_auth._heal_empty(path)
    on_disk = read_token(tmp_path)

    assert second == on_disk
    assert first != on_disk


def test_an_empty_token_file_we_cannot_replace_is_still_reported(tmp_path, monkeypatch):
    """The typed wedge state stays for the boot that cannot heal — a root we
    cannot write must say so rather than claim a secret."""

    path = serve_auth_token_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")

    def refuse(*args, **kwargs):
        raise PermissionError("read-only root")

    monkeypatch.setattr(serve_auth.os, "replace", refuse)

    status = ensure_token(tmp_path)

    assert status.state == "error:empty_token_file"
    assert read_token(tmp_path) is None
    # No temp files left behind by the failed heal.
    assert not [
        entry.name
        for entry in tmp_path.iterdir()
        if entry.name.startswith(f".{path.name}.")
    ]


def test_a_token_saved_with_crlf_still_reads(tmp_path):
    """The repo's standing EOL trap, applied to a secret: an operator (or a
    Windows editor) rewriting the file must not silently invalidate it."""

    ensure_token(tmp_path)
    path = serve_auth_token_path(tmp_path)
    token = read_token(tmp_path)
    path.write_bytes(token.encode("utf-8") + b"\r\n")

    assert read_token(tmp_path) == token


@pytest.mark.skipif(
    serve_auth.os.name == "nt", reason="POSIX mode bits are meaningless on Windows"
)
def test_posix_mints_the_token_0600(tmp_path):
    ensure_token(tmp_path)

    mode = serve_auth_token_path(tmp_path).stat().st_mode & 0o777

    assert mode == 0o600
