"""Which chats were found without any key, so that packing them again unchanged does not look for keys again.

The note holds only hashes: of a chat's exact exported bytes together with everything that decides what a key is. So it
names nothing of a chat that changed in any way, nor of any chat once the check learns or loses a pattern. A chat that
held a key is never noted.
"""

from __future__ import annotations

import contextlib
import json
import pkgutil
import re
from hashlib import sha256
from importlib.util import find_spec

__layer__ = "stores"
__all__ = ["CleanChats", "holds_a_stored_secret"]


def _check_version() -> bytes:
    """The files that hold the check's rules, and its patterns as they stand now, a plugin's own among them."""

    import agent
    from agent import redact

    names = [f"agent.{found.name}" for found in pkgutil.iter_modules(agent.__path__) if found.name.startswith("redact")]
    names += [f"agent.redaction.{found.name}" for found in pkgutil.iter_modules(find_spec("agent.redaction").submodule_search_locations)]
    names += ["agent.file_safety", "agent_runtime.vocabulary.redaction", "agent_runtime.vocabulary.key_lines",
              "agent_runtime.phone_copies.pieces", "agent_runtime.phone_copies.chats"]
    version = sha256()
    for name in sorted(names):
        spec = find_spec(name)
        version.update(sha256(spec.loader.get_data(spec.origin)).digest())
    # MUTATION: leave these out and test_an_unchanged_clean_chat_is_not_checked_again misses the plugin's key.
    for name, value in sorted(vars(redact).items()):
        if isinstance(value, re.Pattern):
            version.update(f"{name}\0{value.pattern}\0{value.flags}\0".encode())
    return version.digest()


def holds_a_stored_secret(text: str) -> bool:
    """Whether a password or key this device has in use stands in *text*: those come and go without the rules changing."""

    from agent.redact import redact_registered_vault_values
    from agent.redact_secret_sources import redact_secret_source_values

    return any(redact_secret_source_values(redact_registered_vault_values(shown)) != shown
               for shown in (text, text.replace('\\"', '"').replace("\\\\", "\\")))


class CleanChats:
    """The note of the last run, and the one of this run: only the chats it saw."""

    def __init__(self) -> None:
        from agent_runtime.devices import pack_note

        self._version, self._found, self._before = _check_version(), set(), frozenset()
        with contextlib.suppress(ValueError, TypeError):  # none yet, or not readable: every chat is checked
            self._before = frozenset(json.loads(pack_note()))

    def _hash(self, data: bytes) -> str:
        return sha256(self._version + data).hexdigest()

    def knows(self, data: bytes) -> bool:
        """Whether exactly *data* was found clean, by the check as it is now."""

        # MUTATION: answer True and test_an_unchanged_clean_chat_is_not_checked_again finds the edited chat's key in the copy.
        if (name := self._hash(data)) not in self._before or holds_a_stored_secret(data.decode("utf-8", "replace")):
            return False
        self._found.add(name)
        return True

    def add(self, data: bytes) -> None:
        self._found.add(self._hash(data))

    def save(self) -> None:
        from agent_runtime.devices import write_pack_note

        if self._found != self._before:
            write_pack_note(json.dumps(sorted(self._found)).encode())
