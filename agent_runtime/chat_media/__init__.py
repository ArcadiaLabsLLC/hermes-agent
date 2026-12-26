"""Chat media as content handles: the handle grammar, the type tables and refusal words, which lines of a message
declare a file, and minting a reply's declared files into handles.

The door of the fork feature ``chat-media``, ordered below ``agents``, ``chats`` and ``devices``: those features
name a picture by its handle and mint a reply's handles from here, and the devices feature builds a media scope,
resolves a handle and fetches a paired install's bytes on top of it (``agent_runtime.device_media.media_handles``).
Upstream code, the serve's RPC methods and every other fork feature import only the names in ``__all__``; the
modules here import one another, never this door. Its modules, lowest first:

- ``grammar``: the handle grammar, the image and operator-file type tables, the refusal reasons.
- ``artifacts``: a local artifact, a paired install's artifact, a refusal, and a scope of them.
- ``declarations``: which ``MEDIA:`` / ``FILE:`` lines in a message body declare a file.
- ``digests``: the per-file digest memo, keyed on the stat triple (the process's one memo).
- ``typed_remotely``: what a device or install typed, naming no file of this computer.
- ``operator_message``: Admission for operator-authored text, shared by RPC, CLI and steer.
- ``stored_marks``: what upstream writes into a stored message for its attachments, taken back out.
- ``mint``: one declared path to an artifact, and the handles one reply mints.
- ``patch_diff_artifacts``: the diff files a chat's patch calls wrote: where they are kept, how many stay live, and
  which chat each one belongs to.

Why a handle and never a path, and the image and size bounds, are argued once in
``agent_runtime/device_media/media_handles/__init__.py``.
"""

from agent_runtime.vocabulary import lazy_door

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "patch_diffs_archive_dir": "agent_runtime.chat_media.patch_diff_artifacts",
    "patch_diffs_dir": "agent_runtime.chat_media.patch_diff_artifacts",
    "diff_counts": "agent_runtime.chat_media.patch_diff_artifacts",
    "live_patch_diffs": "agent_runtime.chat_media.patch_diff_artifacts",
    "patch_diff_artifacts": "agent_runtime.chat_media.patch_diff_artifacts",
    "PATCH_DIFF_MAX_BYTES": "agent_runtime.chat_media.patch_diff_artifacts",
    "patch_diff_of": "agent_runtime.chat_media.patch_diff_artifacts",
    "PATCH_DIFF_RETAIN": "agent_runtime.chat_media.patch_diff_artifacts",
    "PATCH_DIFF_TRUNCATION_MARKER": "agent_runtime.chat_media.patch_diff_artifacts",
    "record_patch_diff": "agent_runtime.chat_media.patch_diff_artifacts",
    "result_diff": "agent_runtime.chat_media.patch_diff_artifacts",
    "ABSOLUTE_PATH_RE": "agent_runtime.chat_media.grammar",
    "artifact_for": "agent_runtime.chat_media.mint",
    "DECLARATION_ADMITS": "agent_runtime.chat_media.declarations",
    "extension": "agent_runtime.chat_media.grammar",
    "FILE_DECLARATION_PREFIX": "agent_runtime.chat_media.grammar",
    "handle_for_bytes": "agent_runtime.chat_media.grammar",
    "HANDLE_PREFIX": "agent_runtime.chat_media.grammar",
    "HANDLE_RE": "agent_runtime.chat_media.grammar",
    "IMAGE_EXTENSIONS": "agent_runtime.chat_media.grammar",
    "MAX_FETCH_BYTES": "agent_runtime.chat_media.grammar",
    "MAX_REPLY_ARTIFACTS": "agent_runtime.chat_media.mint",
    "MEDIA_DECLARATION_PREFIX": "agent_runtime.chat_media.grammar",
    "media_declarations": "agent_runtime.chat_media.declarations",
    "MEDIA_TYPES": "agent_runtime.chat_media.grammar",
    "MediaArtifact": "agent_runtime.chat_media.artifacts",
    "MediaRefusal": "agent_runtime.chat_media.artifacts",
    "MediaScope": "agent_runtime.chat_media.artifacts",
    "mint_reply_media": "agent_runtime.chat_media.mint",
    "OPERATOR_FILE_EXTENSIONS": "agent_runtime.chat_media.grammar",
    "OPERATOR_FILE_TYPES": "agent_runtime.chat_media.grammar",
    "OPERATOR_FILES_DIRNAME": "agent_runtime.chat_media.grammar",
    "attached_paths": "agent_runtime.chat_media.stored_marks",
    "by_name": "agent_runtime.chat_media.stored_marks",
    "notice_line": "agent_runtime.chat_media.stored_marks",
    "outward_answer": "agent_runtime.chat_media.stored_marks",
    "outward_notice": "agent_runtime.chat_media.stored_marks",
    "outward_preview": "agent_runtime.chat_media.stored_marks",
    "outward_reply": "agent_runtime.chat_media.stored_marks",
    "outward_text": "agent_runtime.chat_media.stored_marks",
    "parse_media_declaration": "agent_runtime.chat_media.declarations",
    "REASON_ARTIFACT_TOO_LARGE": "agent_runtime.chat_media.grammar",
    "REASON_ARTIFACT_UNREADABLE": "agent_runtime.chat_media.grammar",
    "REASON_CONVERSATION_OWNER_CHANGED": "agent_runtime.chat_media.grammar",
    "REASON_HANDLE_INVALID": "agent_runtime.chat_media.grammar",
    "REASON_UNKNOWN_HANDLE": "agent_runtime.chat_media.grammar",
    "RemoteMediaArtifact": "agent_runtime.chat_media.artifacts",
    "remote_words": "agent_runtime.chat_media.typed_remotely",
    "shown_message": "agent_runtime.chat_media.stored_marks",
    "split_attached_block": "agent_runtime.chat_media.stored_marks",
    "typed_and_attached": "agent_runtime.chat_media.stored_marks",
    "with_shown_text": "agent_runtime.chat_media.stored_marks",
    "unmarked": "agent_runtime.chat_media.typed_remotely",
    "normalize_operator_message": "agent_runtime.chat_media.operator_message",
    "operator_text_admission": "agent_runtime.chat_media.operator_message",
    "OperatorMessageInvalid": "agent_runtime.chat_media.operator_message",
}

__all__ = sorted(_LAZY_EXPORTS)

__layer__ = "models"

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
