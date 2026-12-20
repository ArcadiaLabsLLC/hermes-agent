"""Fork versions of tests from ``test_auth_nous_provider.py``: the fork pins the store's O_CREAT|O_EXCL 0o600 creation, which also holds on NTFS."""

import pytest

from tests.hermes_cli.test_auth_nous_provider import (  # noqa: F401  (fixtures and helpers)
    _full_state_fixture,
    shared_store_env,
)


@pytest.mark.platforms("linux")
def test_shared_store_write_and_read_roundtrip(shared_store_env):
    """Write → read must preserve refresh_token + OAuth URLs."""
    import os as _os
    import stat as _stat
    from unittest.mock import patch as _patch

    from hermes_cli.auth import (
        _nous_shared_store_path,
        _read_shared_nous_state,
        _write_shared_nous_state,
    )

    # Capture how the store file is CREATED.  The guarantee (#19673, #21148)
    # is that the refresh_token file is opened O_CREAT|O_EXCL with an
    # owner-only mode, closing the TOCTOU window a write-then-chmod would
    # leave.  Asserting the resulting st_mode only pins that on POSIX — NTFS
    # reports 0o666 because os.chmod there only toggles the read-only bit —
    # so the creation call itself is pinned on every platform, and the
    # on-disk bits are additionally pinned where they are meaningful.
    opens: list[tuple[str, int, int]] = []
    real_open = _os.open

    def _spy_open(path, flags, mode=0o777, **kwargs):
        opens.append((str(path), flags, mode))
        return real_open(path, flags, mode, **kwargs)

    state = _full_state_fixture()
    with _patch.object(_os, "open", _spy_open):
        _write_shared_nous_state(state, renewal=False)

    path = _nous_shared_store_path()
    assert path.is_file()

    creations = [
        (p, f, m) for p, f, m in opens if f & _os.O_CREAT and f & _os.O_EXCL
    ]
    assert creations, f"store was not created with O_CREAT|O_EXCL: {opens!r}"
    for _p, _f, m in creations:
        assert m & 0o777 == _stat.S_IRUSR | _stat.S_IWUSR, (
            f"store created with mode {m:#o}, expected 0o600"
        )

    if _os.name != "nt":
        # Where the filesystem records POSIX mode bits, the file on disk must
        # really be owner-only.
        assert path.stat().st_mode & 0o777 == 0o600

    loaded = _read_shared_nous_state()
    assert loaded is not None
    assert loaded["refresh_token"] == "refresh-tok"
    assert loaded["access_token"] == state["access_token"]
    assert loaded["portal_base_url"] == "https://portal.example.com"
    assert loaded["inference_base_url"] == "https://inference.example.com/v1"
    # Volatile agent_key MUST NOT be persisted to the shared store
    # (24h TTL, profile-specific — only long-lived OAuth tokens are
    # cross-profile useful).
    assert "agent_key" not in loaded
