"""What passes between the packers, the list and the taking back, and the blanking of keys every packer does."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import singledispatch
from typing import Any

from agent_runtime.vocabulary import ERR_HANDLER_FAILED, REDACTED_VALUE, Refusal, is_secret_field_name, key_line, scrub_secret_values

__layer__ = "models"
#: A provider checks these fields of a message against its own signature: each is kept as it is, or dropped whole.
SIGNED_FIELDS = ("reasoning", "reasoning_content", "reasoning_details", "codex_reasoning_items", "codex_message_items")
__all__ = ["SIGNED_FIELDS", "LeftOut", "Packed", "PackedFile", "PhoneCopyRefused", "TakenBack", "blanked"]


@dataclass(frozen=True, slots=True)
class PackedFile:
    """One file of the copy. *data* is the same bytes as long as nothing in it changed, so an unchanged one is not
    sent again. *too_big*: it is kept, but Hermes' import would not take it back as it is."""

    key: str
    kind: str
    title: str
    data: bytes
    too_big: bool = False


@dataclass(frozen=True, slots=True)
class LeftOut:
    """Something of the person's that is not, or not whole, in the copy: ``key_blanked`` (a key in it was blanked),
    ``secret_file``, ``unreadable``, ``withheld``, ``files_gone`` (*part* files a chat names were deleted here before a copy
    was made) or ``no_room``."""

    title: str
    part: str
    why: str


@dataclass(slots=True)
class Packed:
    files: list[PackedFile] = field(default_factory=list)
    left_out: list[LeftOut] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class TakenBack:
    """*outcome*: ``restored``, ``already_here``, ``differs_here`` (the one here stays; it can be asked for beside
    it), ``beside``, ``deleted_here``, ``other_account``, ``no_agent``, ``too_big``, ``damaged`` or ``no_place`` (a chat
    that is here looks for the file in a folder that a copy does not write to)."""

    key: str
    title: str
    outcome: str


class PhoneCopyRefused(Refusal):
    """``store_damaged``: this phone's own store does not read whole, so nothing is packed from it."""

    wire_codes = {"store_damaged": ERR_HANDLER_FAILED}

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason, self.detail = reason, detail or None


def blanked(value: Any, *, own_record: bool = False) -> Any:
    """*value*, a text or a JSON tree, with every known kind of key in it blanked, as the shared scrubber hides them, and
    whole each line that ``key_line`` would still stop from leaving. Text that is JSON, as a tool call's arguments are,
    stays JSON text. A password in plain words is not recognised.
    *own_record*: a record of Hermes' own, whose ``slot_token`` is no key: only what its fields say counts."""

    return _clean(value, own_record)


@singledispatch
def _clean(value: Any, own_record: bool) -> Any:
    return value


@_clean.register
def _clean_fields(value: dict, own_record: bool) -> dict:
    return {key: REDACTED_VALUE if not own_record and _is_key(key, item) else _clean(item, own_record)
            for key, item in value.items()}


@_clean.register
def _clean_list(value: list, own_record: bool) -> list:
    return [_clean(item, own_record) for item in value]


@_clean.register
def _clean_text(value: str, own_record: bool) -> str:
    if value.lstrip()[:1] in ("{", "["):
        try:
            tree = json.loads(value)
        except ValueError:
            pass
        else:
            return value if (clean := _clean(tree, own_record)) == tree else json.dumps(clean, ensure_ascii=False)
    # MUTATION: return ``value`` and test_keys_never_leave_the_phone finds the memory's keys in the copy.
    value = scrub_secret_values(value)
    if key_line(value) is None:
        return value
    return "\n".join(REDACTED_VALUE if key_line(line) else line for line in value.split("\n"))


def _is_key(name: Any, value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    return is_secret_field_name(name) or (
        isinstance(value, str) and key_line(value) is None and key_line(f"{name}={value}") is not None)
