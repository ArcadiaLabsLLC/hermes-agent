from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import fields, is_dataclass
from datetime import datetime, UTC
from enum import Enum
from functools import singledispatch, cache
from pathlib import Path
from types import NoneType, UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

from agent_runtime.vocabulary.file_locks import HarnessLockUnavailable

__layer__ = "models"


@singledispatch
def to_jsonable(value: Any) -> Any:
    """``value`` as plain JSON data: one implementation per input type (``functools.singledispatch``)."""
    if is_dataclass(value):
        return {field.name: to_jsonable(getattr(value, field.name)) for field in fields(value)}
    return value


@to_jsonable.register
def _datetime_to_jsonable(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


@to_jsonable.register
def _enum_to_jsonable(value: Enum) -> Any:
    return value.value


@to_jsonable.register(list)
@to_jsonable.register(tuple)
def _sequence_to_jsonable(value: list | tuple) -> list:
    return [to_jsonable(item) for item in value]


@to_jsonable.register
def _frozenset_to_jsonable(value: frozenset) -> list:
    return [to_jsonable(item) for item in sorted(value, key=str)]


@to_jsonable.register
def _dict_to_jsonable(value: dict) -> dict:
    return {str(key): to_jsonable(item) for key, item in value.items()}


# The house JSON text: ``to_jsonable`` first, keys sorted, UTF-8 kept. The CLI prints it and the chat
# lanes hash it, so its bytes are a contract: a change re-keys every digest taken over it.
def emit_json(data) -> str:
    return json.dumps(to_jsonable(data), indent=2, ensure_ascii=False, sort_keys=True)


def emit_json_line(data) -> str:
    """ONE line of the same JSON :func:`emit_json` writes.

    A verb that emits a payload per stage as the stage lands is a stream, and a
    stream's framing is the newline — so its encoder may not be the indenting
    one. Everything else is deliberately identical: the same ``to_jsonable``
    normalization, the same key order, the same escaping, so a consumer that
    parses a line here and a block there gets the same object out of both.

    The return value can never contain a newline: ``json.dumps`` escapes a
    ``\\n`` inside a string value as ``\\\\n``, which is what makes a payload
    carrying a multi-line refusal (charsheet ``compose`` writes several) safe to
    frame this way at all.
    """
    return json.dumps(
        to_jsonable(data), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def from_jsonable(cls: type[Any], raw: Any) -> Any:
    return _coerce(cls, raw)


def upgrade(raw: dict[str, Any]) -> dict[str, Any]:
    """Schema upgrade hook. Stage 1 only ships v1 records."""
    if not isinstance(raw, dict):
        return raw
    version = raw.get("schema_version", 1)
    if version != 1:
        raise ValueError(f"unsupported schema_version: {version}")
    return raw


@cache
def _dataclass_type_hints(cls: type[Any]) -> dict[str, Any]:
    return get_type_hints(cls)


def _coerce_union(args: tuple, raw: Any) -> Any:
    for arg in args:
        if arg is NoneType:
            continue
        try:
            return _coerce(arg, raw)
        except Exception:  # the next member of the union may read it
            continue
    return raw


def _coerce_list(args: tuple, raw: Any) -> list:
    item_type = args[0] if args else Any
    return [_coerce(item_type, item) for item in raw]


def _coerce_dict(args: tuple, raw: Any) -> dict:
    value_type = args[1] if len(args) == 2 else Any
    return {str(key): _coerce(value_type, value) for key, value in raw.items()}


def _coerce_frozenset(args: tuple, raw: Any) -> frozenset:
    item_type = args[0] if args else Any
    return frozenset(_coerce(item_type, item) for item in raw)


#: a generic annotation's origin -> how its raw value is read, given the annotation's args
_BY_ORIGIN = {
    UnionType: _coerce_union,
    Union: _coerce_union,
    list: _coerce_list,
    dict: _coerce_dict,
    frozenset: _coerce_frozenset,
}


def _datetime_from_iso(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw
    text = str(raw)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def _coerce_dataclass(cls: type[Any], raw: Any) -> Any:
    upgraded = upgrade(raw)
    hints = _dataclass_type_hints(cls)
    return cls(**{
        field.name: _coerce(hints.get(field.name, Any), upgraded[field.name])
        for field in fields(cls)
        if field.name in upgraded
    })


def _coerce(annotation: Any, raw: Any) -> Any:
    if raw is None:
        return None
    by_origin = _BY_ORIGIN.get(get_origin(annotation))
    if by_origin is not None:
        return by_origin(get_args(annotation), raw)
    if annotation is datetime:
        return _datetime_from_iso(raw)
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return annotation(raw)
    if isinstance(annotation, type) and is_dataclass(annotation):
        return _coerce_dataclass(annotation, raw)
    return raw


# ---------------------------------------------------------------------------
# Wire-shape coercion — ONE home, so the next helper has somewhere to land.
#
# Pass 2 of the dead-code audit found four of these copied across the
# transport/projection cluster, three of them hidden by word-order-inverted or
# differently-abbreviated names (`_atomic_write_json` vs `_write_json_atomic`;
# `_text` vs `_optional_text`). A duplicate is only invisible while it has
# nowhere obvious to live. This module is a stdlib-only leaf with no relative
# imports, so anything in the package may depend on it without risking a
# cycle — which is exactly why it is the home.
# ---------------------------------------------------------------------------


def section_rows(value: Any) -> list:
    """A snapshot section S4 emits as an id-keyed map, read as an ordered list
    of rows (map values).

    Also accepts a plain list (sections S4 does not key) and ``None`` (absent
    section), so a reader never has to branch on which shape it got.
    """

    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, list):
        return list(value)
    return []


def stripped_str(value: Any) -> str | None:
    """A ``str`` stripped, or ``None`` when not a string or blank after strip.

    The strict sibling of :func:`optional_text`: a non-string wire value is
    absent here, never stringified. One owner for the lenient read that
    ``serve_rpc.params._text_param``, ``mission_chat_outcome`` and
    ``persona_open_chat`` each used to spell for themselves.
    """

    if not isinstance(value, str):
        return None
    return value.strip() or None


def optional_text(value: Any) -> str | None:
    """``None`` in, ``None`` out; blank-after-strip is also ``None``.

    The honest name for what three copies of ``_text`` were doing: the return
    is optional, and a whitespace-only wire value is an absent one.
    """

    if value is None:
        return None
    text = str(value).strip()
    return text or None


def optional_str(value: Any) -> str | None:
    """A stripped non-empty ``str``, else ``None`` — a non-string is NOT coerced.

    The config spelling of :func:`optional_text`: a YAML value that is not a
    string (a number, a list, a mapping) is an absent opinion here, never its
    ``str()``. Lane 2B-C folded ``config._clean_config_str`` onto it;
    ``mission_chat_outcome._text`` folds in its lane.
    """

    if not isinstance(value, str):
        return None
    return value.strip() or None


def safe_text(value: Any, *, limit: int) -> str | None:
    """``value`` as ONE bounded line: NULs dropped, whitespace collapsed, cut to
    ``limit``; ``None`` when nothing is left.

    The one owner of the rule (program rule 15). :func:`safe_assignment_text`
    is its empty-string spelling for the store rows that persist ``""``; the
    mission-chat stream reads this one.
    """

    return " ".join(str(value or "").replace("\x00", " ").split())[:limit] or None


_MODEL_LABEL_RE = re.compile(r"[A-Za-z0-9_.:/@+-]{1,220}")


def safe_model_label(value: Any) -> str | None:
    """A model, provider or profile name fit to show as a label: the stripped text when it is one plain token, else None."""

    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if text and _MODEL_LABEL_RE.fullmatch(text) else None


def bounded_text(value: Any, limit: int) -> str:
    """``str(value)`` cut to ``limit``; ``None`` is ``""``. No strip, no collapse.

    The bound for a field stored VERBATIM (a dispatch's ask and reply, a peer's
    media reference): unlike :func:`safe_text` it keeps the text exactly as
    written, only shorter. ``chat_turn``, ``mission_chat_outcome`` and
    ``persona_open_chat`` carry the same body as ``_text`` and fold here in
    their lanes.
    """

    if value is None:
        return ""
    return str(value)[:limit]


def safe_block(value: Any, *, limit: int) -> str | None:
    """Newline-PRESERVING bounded text; ``None`` when nothing is left.

    Where :func:`safe_text` whitespace-collapses, this keeps line structure
    (a key-per-line tool-input block stays readable): NULs become spaces, line
    endings normalise to LF, and text past ``limit`` is cut with a visible
    ``…(rest truncated)…`` marker rather than silently.
    """

    text = str(value or "").replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text) > limit:
        text = f"{text[:limit]}\n…(rest truncated)…"
    return text


def safe_int(value: Any) -> int | None:
    """``int(value)``, or ``None`` when it does not coerce. Never raises."""

    try:
        return int(value)
    except Exception:  # a coercion answers None, it does not raise
        return None


def non_negative_int(value: Any) -> int | None:
    """``int(value)`` when it coerces and is >= 0, else ``None``. Never raises.

    The count/size reading of a foreign field: a negative or unreadable value is
    no measurement, and ``0`` is a real one (unlike :func:`positive_int`).
    """

    parsed = safe_int(value)
    return parsed if parsed is not None and parsed >= 0 else None


def strict_int(value: Any) -> int | None:
    """:func:`safe_int`, but a ``bool`` is not a number here (``True`` is not exit code 1)."""

    return None if isinstance(value, bool) else safe_int(value)


@singledispatch
def number_or_bounded_text(value: Any, *, limit: int) -> int | float | str | None:
    """A foreign field that may be a NUMBER or a TEXT: the number as given, the
    text as :func:`safe_text` bounds it, anything else ``None``.

    ``bool`` is not a number here (``True`` is not a timestamp). One owner for
    the three-arm coercion the provider-refusal block carried inline
    (``reset_at``: an epoch or an ISO string, from a provider's error body).
    One implementation per input type (``functools.singledispatch`` — the
    standard library's type table, as :func:`agent_runtime.vocabulary.clock.iso_timestamp`).
    """

    return None


@number_or_bounded_text.register(bool)
def _number_or_text_from_bool(value: bool, *, limit: int) -> None:
    return None


@number_or_bounded_text.register(int)
@number_or_bounded_text.register(float)
def _number_or_text_from_number(value: float, *, limit: int) -> int | float:
    return value


@number_or_bounded_text.register(str)
def _number_or_text_from_text(value: str, *, limit: int) -> str | None:
    return safe_text(value, limit=limit)


def positive_int(value: Any, *, default: int | None = None) -> int | None:
    """``int(value)`` when it coerces and is > 0, else ``default``. Never raises.

    ``positive_int(x, default=0)`` is the non-negative count a token or call
    tally wants: a negative or unreadable value counts as none. A ``bool`` is not
    a count (``True`` is not 1): lane R3 folded ``profile_runner._positive_int``,
    whose budgets refused it, onto this owner.
    """

    parsed = strict_int(value)
    return parsed if parsed is not None and parsed > 0 else default


def positive_float(value: Any) -> float | None:
    """A positive, finite ``float(value)``, or ``None``. Never raises; a ``bool`` is
    not a number here. The run-budget seconds owner (lane R3 folded
    ``profile_runner._positive_float``; ``mcp_admission``'s copy folds in its lane).
    """

    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0 or number != number or number == float("inf"):
        return None
    return number


def safe_id(value: Any) -> str | None:
    """Sanitize a wire id into one safe to use as a filename or map key.

    ``None`` for anything that sanitizes away entirely, so a caller cannot
    silently address a row keyed on the empty string.
    """

    text = str(value or "").strip()
    if not text:
        return None
    cleaned = "".join(ch if ch.isalnum() or ch in "_.:-" else "_" for ch in text)
    return cleaned.strip("._:-")[:120] or None


def write_json_atomic(path: Path, record: dict[str, Any]) -> None:
    """tmp + rename, so a reader never sees a half-written record.

    The temp file is created in the DESTINATION directory (``os.replace`` is
    only atomic within a filesystem) and is unlinked on any failure, including
    ``KeyboardInterrupt`` — hence ``BaseException``.

    NOT the same helper as upstream's ``utils.atomic_json_write``, and it must
    not be folded into it. That one fsyncs and preserves mode/owner (correct
    for secret-bearing files) but opens the temp file in Python's default text
    mode, so on Windows it writes CRLF. Every record written through THIS one —
    the serve registry, the socket owner lock — is read back and compared as
    LF-canonical bytes, which is why the payload is LF and written untranslated. Two
    writers, two different guarantees, deliberately.
    """

    write_text_atomic(path, json.dumps(record, ensure_ascii=False, default=str, indent=2) + "\n")


def write_text_atomic(path: Path, text: str) -> None:
    """tmp + rename for text, written byte for byte: no newline translation on any platform.

    The text keeps whatever line endings it carries (an operator's CRLF config
    stays CRLF; a JSON record written here is LF). The temp file lives in the
    destination directory and is unlinked on any failure.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="",
        dir=str(path.parent),
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    )
    try:
        with handle:
            handle.write(text)
        os.replace(handle.name, path)
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def read_raw_text(path: Path) -> str | None:
    """The file's text, ``None`` when it is absent or holds only whitespace."""

    if not path.is_file():
        return None
    value = path.read_bytes().decode("utf-8", errors="replace").strip()
    return value or None


#: The store-failure word for each failure kind, most specific first; anything else is ``unwritable``.
_OS_ERROR_REASONS: tuple[tuple[type[BaseException], str], ...] = (
    (HarnessLockUnavailable, "unwritable"),
    (PermissionError, "permission_denied"),
    (FileNotFoundError, "root_missing"),
    (NotADirectoryError, "root_not_a_directory"),
)


def os_error_reason(exc: OSError | HarnessLockUnavailable) -> str:
    """The store-failure vocabulary, one word per condition.

    :class:`~agent_runtime.vocabulary.HarnessLockUnavailable` is in the signature
    since R-D27 and answers ``unwritable``, which is the same answer it fell
    into by accident when :func:`store_lock` still swallowed it. Deliberate now
    and named here rather than at seven call sites: the caller could not perform
    its write, and ``unwritable`` is exactly what the CLI's ``store_unwritable``
    family (D4h) is for — the message an operator reads then carries the lock's
    own sentence, which names the budget and the file it waited on.
    """

    return next((reason for kind, reason in _OS_ERROR_REASONS if isinstance(exc, kind)), "unwritable")


def create_exclusive(path: Path, data: bytes, mode: int) -> None:
    """Create *path* holding *data*, failing with ``FileExistsError`` when it is already there.

    ``O_EXCL``, not a write-if-missing: two serves booting against one root is a real concurrency, and the loser
    must adopt the winner's file rather than overwrite it. *mode* is the creation mode (``umask`` can only narrow
    it); a caller that needs exactly that mode on POSIX chmods afterwards.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def read_json(path: Path) -> Any:
    """``path``'s JSON, read as UTF-8; raises on a missing or undecodable file.

    The one plain reader (program rule 15); callers that must survive a bad
    file catch around it. ``store_file_io.read_json_object`` is the stricter,
    secure-path form and stays separate.
    """

    return json.loads(path.read_text(encoding="utf-8"))


def read_json_dict(path: Path) -> dict[str, Any] | None:
    """``path``'s JSON object, or ``None`` when it is missing, unreadable, undecodable or not an
    object. Never raises: the lenient form of :func:`read_json` for a row a reader may skip."""

    try:
        value = read_json(path)
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def read_versioned_receipt(
    path: Path, *, schema_version: int, valid_states: frozenset[str] | set[str]
) -> tuple[dict[str, Any], str]:
    """A digest-keyed receipt's raw record and its checked ``state``.

    The envelope every receipt store shares (``persona_chat_mints``,
    ``agent_create_reservations``, ``chat_turn_reservations``): read the JSON,
    refuse a foreign ``schema_version``, refuse a state outside the store's
    vocabulary. Raises ``ValueError`` (or the reader's ``OSError`` /
    ``JSONDecodeError``); each store maps that onto its own typed
    ``reservation_corrupt``-style error and builds its own record.
    """

    raw = read_json(path)
    if int(raw.get("schema_version") or 0) != schema_version:
        raise ValueError("unsupported schema_version")
    state = str(raw.get("state") or "")
    if state not in valid_states:
        raise ValueError("invalid state")
    return raw, state


def safe_assignment_token(value: Any) -> str:
    """``value`` as an id-safe token (alnum plus ``_ - .``, trimmed, at most 120
    characters); ``""`` when nothing survives. The persona-assignment rows'
    spelling — unlike :func:`safe_id` it keeps no ``:`` and never returns ``None``."""
    text = "".join(ch if ch.isalnum() or ch in {"_", "-", "."} else "_" for ch in str(value or "").strip())
    return text.strip("._-")[:120]


def safe_optional_token(value: Any) -> str | None:
    token = safe_assignment_token(value)
    return token or None


def dedupe_tokens(values: list[str] | None) -> list[str]:
    """Normalize + de-duplicate a parent-id list, preserving first-seen order.

    The first surviving token is treated as the PRIMARY parent everywhere
    (the ``spawned_by`` mirror, the projection's home owner), so order matters.
    """
    seen: set[str] = set()
    result: list[str] = []
    for value in values or []:
        token = safe_optional_token(value)
        if token and token not in seen:
            seen.add(token)
            result.append(token)
    return result


def unique_texts(values: Any) -> list[str]:
    """``str(v).strip()`` of each value, empties dropped, first-seen order, no repeats.

    ONE authority (lane W3-B): ``mcp_lane`` and ``tool_visibility`` each carried a
    byte-identical private copy (W0-G3 duplicate-body row).
    """
    out: list[str] = []
    for value in values or []:
        text = str(value or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def safe_assignment_text(value: Any, *, limit: int) -> str:
    """:func:`safe_text`, spelled ``""`` for an empty value (store rows persist ``""``)."""
    return safe_text(value, limit=limit) or ""


#: The lowercase hex digits a commit id, digest or id-tail is spelled in: the one set every hex check reads.
HEX_DIGITS = frozenset("0123456789abcdef")


def is_hex(text: str, length: int) -> bool:
    """Is ``text`` exactly ``length`` LOWERCASE hex digits? The one spelling.

    Lowercase only, because every caller has already lowered (or must not
    accept an upper-case spelling of an id it will compare byte-for-byte).
    """
    return len(text) == length and set(text) <= HEX_DIGITS


#: The fields a realm-sync content hash never sees: revision, timestamps and
#: the writer. Timestamp-only differences are never sync conflicts.
SYNC_HASH_EXCLUDE = frozenset({"revision", "created_at", "updated_at", "updated_by"})


def sync_content_hash(entity: Any) -> str:
    """Semantic content hash H(entity) over every field except
    :data:`SYNC_HASH_EXCLUDE` — the one body behind ``board_content_hash`` and
    ``office_content_hash``."""

    payload = to_jsonable(entity)
    if isinstance(payload, dict):
        payload = {key: value for key, value in payload.items() if key not in SYNC_HASH_EXCLUDE}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def canonical_json_sha256(body: Any) -> str:
    """sha256 hex of ``body`` as canonical JSON: sorted keys, compact separators,
    ASCII-escaped, anything non-JSON spelled by ``str``. Stored realm hashes are
    these exact bytes, so the spelling never changes."""

    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
