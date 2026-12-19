"""The ONE line-ending canonicalization for realm sync.

Lifted VERBATIM out of realm sync on 2026-09-12, when the SKILL family joined
the three-way pull model
(``EterniaLauncher/docs/archive/mission_control/held-skill-publish-direction.md``
§4.1); every realm-sync caller imports :func:`canonicalize_text_bytes` from the
vocabulary door, proven by the EOL suite (``tests/agent_runtime/test_realm_sync_eol.py``).

Why it lives here: the skill feature's EOL-agnostic package hash
(:func:`agent_runtime.skills.content_hash.skill_package_sync_hash`) needs the same rule without importing
:mod:`agent_runtime.realms.sync.realm_sync`, and a second copy of it is exactly the defect that produced the phantom hold
the note's §1 measured: a Windows editor wrote a package with CRLF, a realm's copy held the same content with
LF, and two hashes of one package disagreed forever.
"""

from __future__ import annotations

__layer__ = "models"


def canonicalize_text_bytes(raw: bytes) -> bytes:
    """Normalize text bytes' line endings to LF — the ONE canonicalization
    chokepoint for realm sync.

    Realm-sync artifacts are read from stores that write CRLF on Windows
    (``atomic_json_write`` / ``str.write_text`` use text mode) while the pull
    lane writes LF (``json.dumps(...).encode()``). Committing those raw bytes
    turns every publish into a whole-file CRLF<->LF churn and reports
    ``changed=true`` on no-op runs; diffs/merges between members carry EOL noise.
    LF-normalizing at the write/copy boundary keeps the repo tree byte-stable.

    Binary/asset artifacts (skill PNG/JPG/…) are detected by a NUL byte — git's
    own text/binary heuristic — and passed through byte-for-byte untouched. The
    3-way merge classifiers and office/board baselines hash the PARSED model
    (EOL-agnostic), so canonicalizing bytes here never desyncs those hashes.
    """

    if b"\x00" in raw:
        return raw
    return raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
