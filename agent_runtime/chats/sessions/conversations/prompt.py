"""The reviewed-file limits a chat's attachments are held to; one table for server and Launcher.

The prompt packet these limits once validated rode ``runtime.conversation.send``, retired with the
profile-scoped conversation path (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT). The operator
chat's files (``operator_files``) are held to the same table and publish it in the serve manifest.
"""
from __future__ import annotations


__layer__ = "lanes"

#: Reviewed-file limits. Hermes owns these numbers; the serve manifest publishes
#: them as ``limits.files`` and Eternia's composer reads them from there, so
#: server and UI agree (owner ruling D2.01, 2026-10-10).
MAX_FILE_COUNT = 8
MAX_FILE_BYTES = 256 * 1024
MAX_FILES_TOTAL_BYTES = 512 * 1024
#: ``text/*`` admits every text subtype; the rest are exact.
FILE_MEDIA_TYPES = ("text/*", "application/json", "application/xml", "application/yaml",
                    "text/csv", "application/pdf")
def files_capability() -> dict:
    return {"max_count": MAX_FILE_COUNT, "max_file_bytes": MAX_FILE_BYTES,
            "max_total_bytes": MAX_FILES_TOTAL_BYTES, "media_types": list(FILE_MEDIA_TYPES)}

