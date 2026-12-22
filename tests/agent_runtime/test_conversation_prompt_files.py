"""D2.01 S1: the reviewed-file table a chat's attachments are held to, and the limits it publishes."""

from agent_runtime.chats import (
    FILE_MEDIA_TYPES, MAX_FILE_BYTES, MAX_FILE_COUNT, MAX_FILES_TOTAL_BYTES, files_capability)


def test_the_published_limits_are_the_launcher_composers():
    assert files_capability() == {
        "max_count": MAX_FILE_COUNT, "max_file_bytes": MAX_FILE_BYTES,
        "max_total_bytes": MAX_FILES_TOTAL_BYTES, "media_types": list(FILE_MEDIA_TYPES)}
    assert (MAX_FILE_COUNT, MAX_FILE_BYTES, MAX_FILES_TOTAL_BYTES) == (8, 256 * 1024, 512 * 1024)
