"""The handle grammar, the type tables and the refusal reasons every media module shares."""

from __future__ import annotations

import hashlib
import re

__layer__ = "stores"

__all__ = [
    "ABSOLUTE_PATH_RE",
    "FILE_DECLARATION_PREFIX",
    "HANDLE_PREFIX",
    "HANDLE_RE",
    "IMAGE_EXTENSIONS",
    "MAX_FETCH_BYTES",
    "MEDIA_DECLARATION_PREFIX",
    "MEDIA_TYPES",
    "OPERATOR_FILES_DIRNAME",
    "OPERATOR_FILE_EXTENSIONS",
    "OPERATOR_FILE_TYPES",
    "REASON_ARTIFACT_TOO_LARGE",
    "REASON_ARTIFACT_UNREADABLE",
    "REASON_CONVERSATION_OWNER_CHANGED",
    "REASON_HANDLE_INVALID",
    "REASON_UNKNOWN_HANDLE",
    "extension",
    "handle_for_bytes",
]

#: The one handle grammar. A namespace with a prefix rather than a bare digest,
#: so the algorithm is on the wire: the day a second one is needed, a handle
#: says which it is instead of being 64 hex characters of unstated provenance.
HANDLE_PREFIX = "sha256:"
HANDLE_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

#: See the module docstring: ``_MEDIA_DATA_URL_MAX_BYTES`` reused, not minted.
MAX_FETCH_BYTES = 5 * 1024 * 1024

#: The extension allowlist, and therefore the whole of what a handle can name.
#: Spelled here rather than imported: ``agent_runtime`` does not depend on the
#: ``gateway`` package on any hot path. The parity is a TEST
#: (``test_media_handles.py``) against ``api_server._MEDIA_IMG_EXT``, so drift is
#: caught rather than merely deprecated in a comment.
IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
)

#: extension → media type, ``api_server._MEDIA_MIME``'s table, pinned by the same
#: parity test.
MEDIA_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

#: The sentinel the runtime's own prompt teaches
#: (``persona_runtime.py``: "a ``MEDIA:`` line alone on its own line is a
#: DECLARATION"). Case-sensitive, exactly as the launcher's parser is
#: (``local_document_reference.dart``: ``kDeclaredMediaPrefix``) — lowercase is
#: prose, and a case-insensitive match here would put every sentence about the
#: protocol into the namespace.
MEDIA_DECLARATION_PREFIX = "MEDIA:"

#: RT-MISSION-CHAT-MESSAGE-TAKES: an operator's reviewed file, staged by
#: ``agent_runtime.chat_turn.engine.operator_files`` and named on the user row as ``FILE:<path>``.
#: Owned HERE (the stores layer) so the lanes-layer writer imports it rather than
#: this module importing upward. A ``FILE:`` line is in scope ONLY when its path
#: sits directly in ``<store root>/operator_files/`` with an extension below: the
#: model can type ``FILE:~/.ssh/id_rsa`` as easily as a ``MEDIA:`` line, and the
#: containment is what keeps that out of the namespace, as the image allowlist
#: does for ``MEDIA:``.
FILE_DECLARATION_PREFIX = "FILE:"
OPERATOR_FILES_DIRNAME = "operator_files"
#: admitted media type -> stored extension (``text/*`` is the family row). The
#: inverse is what a fetched file's media type is read from.
OPERATOR_FILE_EXTENSIONS: dict[str, str] = {
    "text/*": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "application/json": ".json",
    "application/xml": ".xml",
    "application/yaml": ".yaml",
    "application/pdf": ".pdf",
}
OPERATOR_FILE_TYPES: dict[str, str] = {
    ext: ("text/plain" if media_type == "text/*" else media_type)
    for media_type, ext in OPERATOR_FILE_EXTENSIONS.items()
}

#: The argument was not the handle grammar. This is the arm a path-shaped
#: argument lands in, which is why it is the one refusal that is checked before
#: anything touches a disk.
REASON_HANDLE_INVALID = "handle_invalid"
#: Well-formed, and in no scope this caller can reach. Deliberately the same
#: answer for "deleted since it was indexed", "never existed" and "guessed",
#: because distinguishing them would answer a probe.
REASON_UNKNOWN_HANDLE = "unknown_handle"
#: In scope, over :data:`MAX_FETCH_BYTES`. Carries the cap so the client learns
#: the number instead of inferring it from a silence.
REASON_ARTIFACT_TOO_LARGE = "artifact_too_large"
#: In scope, and the bytes could not be produced NOW — vanished between the
#: derivation and the read, or unreadable. A real state and not a 500.
REASON_ARTIFACT_UNREADABLE = "artifact_unreadable"
#: Well-formed, and declared only in chats another account owns: the one owner rule's own reason
#: (``conversation_owner.require_session_owner``), so a device tells "not your chat's" from "gone".
REASON_CONVERSATION_OWNER_CHANGED = "conversation_owner_changed"

#: An absolute path, anchored the two ways this stack actually produces them: a
#: Windows drive (``X:\Eternia\...``, the whole corpus on this machine) and a
#: POSIX root. A RELATIVE path is not a media declaration — it would be resolved
#: against whatever directory the serve happens to be in, which is a different
#: file on every install.
ABSOLUTE_PATH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/])")


def extension(reference: str) -> str:
    dot = reference.rfind(".")
    slash = max(reference.rfind("/"), reference.rfind("\\"))
    if dot <= slash:
        return ""
    return reference[dot:].lower()



def handle_for_bytes(data: bytes) -> str:
    """The handle a blob would have. The mint, spelled once."""

    return HANDLE_PREFIX + hashlib.sha256(data).hexdigest()


