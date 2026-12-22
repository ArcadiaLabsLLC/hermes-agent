"""A file named by reference on an old chat's message, and the ``FILE:`` lines a chat may show from it."""

from __future__ import annotations

import pytest

from agent_runtime.chat_turn import operator_files as of


# Killing mutation: return [] for a reference that names nothing -> a silent drop.
@pytest.mark.parametrize("ref", ["sha256:" + "a" * 64 + ".txt", "sha256:" + "a" * 64 + ".exe", "../etc/passwd"])
def test_resolve_refs_refuses_an_unknown_reference(tmp_path, ref):
    with pytest.raises(of.OperatorFilesInvalid) as caught:
        of.resolve_refs([ref], store_root=tmp_path)
    assert caught.value.reason == of.REASON_FILE_INVALID


def test_a_file_line_joins_the_media_scope_only_inside_the_operator_file_store(isolate_agent_runtime_root):
    """``media_handles`` learns the ``FILE:`` prefix (one table, two rows). Killing mutation: admit
    every ``FILE:`` payload (drop the containment) -> the out-of-store line parses."""

    from agent_runtime.chat_media import declarations, mint

    stored = of.files_dir() / f"{'a' * 64}.txt"
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"scope me\n")
    line = f"FILE:{stored}"
    assert declarations.parse_media_declaration(line) == str(stored)
    outside = stored.parent.parent / stored.name
    assert declarations.parse_media_declaration(f"FILE:{outside}") is None
    assert declarations.parse_media_declaration(f"MEDIA:{stored}") is None  # images only on MEDIA:
    assert declarations.media_declarations(f"hi\n{line}\nMEDIA:/x/a.png") == [str(stored), "/x/a.png"]
    artifact = mint.artifact_for(str(stored))
    assert (artifact.media_type, artifact.size_bytes) == ("text/plain", 9)
