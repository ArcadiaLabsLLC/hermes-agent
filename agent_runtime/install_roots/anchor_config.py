"""Merge absent ``agent_runtime.<key>`` lines into the platform-default ``config.yaml``.

The text-level editor behind the machine root anchor (:mod:`.root_anchor`): it
decides nothing about WHAT to record, only how to add keys to the operator's
file without touching anything else.

* Only an absent key is written; an existing value (same or different) wins.
* The edit is text-level (append a block, or insert one child line) and is
  verified by re-parsing: the new document must equal the old one plus exactly
  the new keys, or nothing is written. Line endings follow the file's own.
* All keys go in ONE read-modify-write, and the result is re-read from DISK:
  a value that is not ours afterwards is ``LOST_RACE``, never a publish.
* A best-effort lock file beside the config narrows the window two booting
  serves race in. It never blocks past a short wait, and a lock older than
  :data:`_LOCK_STALE_SECONDS` (by age alone) is a crashed holder's and is broken.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from agent_runtime.vocabulary import write_text_atomic

__layer__ = "stores"


class MergeOutcome(str, Enum):
    """What one key's merge did; the anchor reports these values as its own outcomes."""

    PUBLISHED = "published"
    ALREADY_RECORDED = "already_recorded"
    OPERATOR_VALUE_KEPT = "operator_value_kept"
    DECLINED_UNSAFE_MERGE = "declined_unsafe_merge"
    UNWRITABLE = "unwritable"
    LOST_RACE = "lost_race"


@dataclass(frozen=True, slots=True)
class KeyMerge:
    """What one key's merge did, and what the config CARRIES afterwards."""

    outcome: MergeOutcome
    detail: str = ""
    #: The value the config holds for this key once the pass finished: ours on a
    #: publish, the operator's on ``operator_value_kept``, the winner's on
    #: ``lost_race``. ``None`` when nothing was written and nothing was read back.
    recorded: str | None = None


def merge_keys(config_path: Path, values: Mapping[str, str]) -> dict[str, KeyMerge]:
    """Write every absent ``agent_runtime.<key>: <value>`` in ONE pass; one result per key, always."""

    from agent_runtime.vocabulary import yaml_io

    def every(outcome: MergeOutcome, detail: str = "") -> dict[str, KeyMerge]:
        return {key: KeyMerge(outcome, detail) for key in values}

    with _config_write_lock(config_path):
        original_text = ""
        parsed = None
        if config_path.exists():
            try:
                # Bytes, never read_text: text mode would turn the operator's CRLF into LF on the way back out.
                original_text = config_path.read_bytes().decode("utf-8")
            except OSError:
                return every(MergeOutcome.UNWRITABLE, "config_unreadable")
            except UnicodeDecodeError:
                return every(MergeOutcome.UNWRITABLE, "config_not_utf8")
            try:
                parsed = yaml_io.load(original_text)
            except yaml_io.YAMLError:
                return every(MergeOutcome.UNWRITABLE, "config_unparseable")
            if parsed is not None and not isinstance(parsed, dict):
                return every(MergeOutcome.UNWRITABLE, "config_not_a_mapping")

        base: dict = parsed if isinstance(parsed, dict) else {}
        block = base.get("agent_runtime")
        if block is not None and not isinstance(block, dict):
            # Extending `agent_runtime: <scalar/list>` would rewrite an operator value.
            return every(MergeOutcome.DECLINED_UNSAFE_MERGE, "agent_runtime_not_a_mapping")
        existing_block: dict = block if isinstance(block, dict) else {}

        results: dict[str, KeyMerge] = {}
        pending: dict[str, str] = {}
        for key, value in values.items():
            existing = str(existing_block.get(key) or "").strip()
            if not existing:
                pending[key] = value
            elif same_path(Path(existing).expanduser(), Path(value)):
                results[key] = KeyMerge(MergeOutcome.ALREADY_RECORDED, "", existing)
            else:
                # ``detail`` carries the operator's value: the serve frame's contract.
                results[key] = KeyMerge(MergeOutcome.OPERATOR_VALUE_KEPT, existing, existing)
        if not pending:
            return results

        # One key at a time into the SAME text, so the second insertion sees the block the first one created.
        text = original_text
        composed: dict[str, str] = {}
        for key, value in pending.items():
            working_base = {**base, "agent_runtime": {**existing_block, **composed}} if composed else base
            candidate = _composed_text(text, working_base, key, value)
            if candidate is None:
                results[key] = KeyMerge(MergeOutcome.DECLINED_UNSAFE_MERGE, "no_unambiguous_insertion_point")
                continue
            text = candidate
            composed[key] = value
        if not composed:
            return results

        # The whole safety of the text-level edit: the new document parses to the old one plus exactly these keys.
        expected = {**base, "agent_runtime": {**existing_block, **composed}}
        try:
            reparsed = yaml_io.load(text)
            detail = "merged_text_diverged"
        except yaml_io.YAMLError:
            reparsed, detail = None, "merged_text_unparseable"
        if reparsed != expected:
            return results | {key: KeyMerge(MergeOutcome.DECLINED_UNSAFE_MERGE, detail) for key in composed}

        try:
            write_text_atomic(config_path, text)
        except Exception:  # accounted, never raised: best effort by contract
            return results | {key: KeyMerge(MergeOutcome.UNWRITABLE, "config_write_failed") for key in composed}

        # The rename was atomic, but a concurrent publisher's can land after ours: say what is actually there.
        landed = _recorded_values(config_path, composed)
        published_detail = "created" if not original_text else "extended"
        for key, value in composed.items():
            on_disk = landed.get(key)
            if on_disk is None:
                results[key] = KeyMerge(MergeOutcome.LOST_RACE, "post_write_unverifiable")
            elif same_path(Path(on_disk).expanduser(), Path(value)):
                results[key] = KeyMerge(MergeOutcome.PUBLISHED, published_detail, on_disk)
            else:
                results[key] = KeyMerge(MergeOutcome.LOST_RACE, on_disk, on_disk)
        return results


def same_path(left: Path, right: Path) -> bool:
    try:
        return str(left.resolve(strict=False)).casefold() == str(right.resolve(strict=False)).casefold()
    except OSError:  # pragma: no cover - defensive
        return str(left.absolute()).casefold() == str(right.absolute()).casefold()


def _recorded_values(config_path: Path, keys: Mapping[str, str]) -> dict[str, str]:
    """The ``agent_runtime`` values re-read from DISK after our rename (never memoized)."""

    from agent_runtime.vocabulary import yaml_io

    try:
        parsed = yaml_io.load(config_path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml_io.YAMLError):
        return {}
    block = parsed.get("agent_runtime") if isinstance(parsed, dict) else None
    if not isinstance(block, dict):
        return {}
    return {key: value for key in keys if (value := str(block.get(key) or "").strip())}


_ANCHOR_COMMENT = (
    "# Machine root anchor - published by `harness serve` (agent_runtime/install_roots/root_anchor.py)\n"
    "# so ambient processes resolve the operator's real runtime root and chat head home\n"
    "# instead of the platform-default shadow. Written only while absent; your edits win.\n"
)


def _composed_text(original_text: str, base: dict, key: str, value: str) -> str | None:
    """The new config text, or ``None`` when no unambiguous edit exists."""

    # Single-quoted YAML keeps backslashes literal (Windows paths); only quotes double.
    value_line = f"{key}: '{value.replace(chr(39), chr(39) * 2)}'"
    if "agent_runtime" not in base:
        # No block yet: append a whole one below the operator's untouched bytes, in the file's own line endings.
        newline = "\r\n" if "\r\n" in original_text else "\n"
        prefix = original_text
        if prefix and not prefix.endswith("\n"):
            prefix += newline
        if prefix:
            prefix += newline
        return prefix + (_ANCHOR_COMMENT + f"agent_runtime:\n  {value_line}\n").replace("\n", newline)

    # The block exists without this key: insert one child line under its header, at the block's own indent.
    lines = original_text.splitlines(keepends=True)
    headers = [
        index
        for index, line in enumerate(lines)
        if line.rstrip("\r\n").split("#", 1)[0].rstrip() == "agent_runtime:" and not line[:1].isspace()
    ]
    if len(headers) != 1:
        return None
    header = headers[0]
    indent = "  "
    for line in lines[header + 1 :]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = line[: len(line) - len(line.lstrip())]
        if leading:
            indent = leading.rstrip("\r\n")
        break
    newline = "\r\n" if lines[header].endswith("\r\n") else "\n"
    return "".join(lines[: header + 1]) + f"{indent}{value_line}{newline}" + "".join(lines[header + 1 :])


#: Beside the config, never inside it: the operator's document must not grow a key it did not ask for.
_LOCK_SUFFIX = ".anchor.lock"
_LOCK_STALE_SECONDS = 30.0
#: Boot must not block on a diagnostic: past this the merge runs without the lock (the re-read keeps it honest).
_LOCK_WAIT_SECONDS = 2.0
_LOCK_POLL_SECONDS = 0.02


@contextmanager
def _config_write_lock(config_path: Path) -> Iterator[None]:
    """Best-effort exclusion around the read-modify-write; never raises, never blocks past the wait."""

    lock_path = config_path.with_name(config_path.name + _LOCK_SUFFIX)
    held = _acquire_lock(lock_path)
    try:
        yield
    finally:
        if held:
            try:
                lock_path.unlink()
            except OSError:  # pragma: no cover - defensive
                pass


def _acquire_lock(lock_path: Path) -> bool:
    deadline = time.monotonic() + _LOCK_WAIT_SECONDS
    while True:
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            handle = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if _lock_is_stale(lock_path):
                try:
                    lock_path.unlink()
                except OSError:  # pragma: no cover - another breaker won
                    pass
                continue
        except OSError:
            return False
        else:
            try:
                os.write(handle, str(os.getpid()).encode("ascii"))
            except OSError:  # pragma: no cover - the lock is the file, not its body
                pass
            finally:
                os.close(handle)
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(_LOCK_POLL_SECONDS)


def _lock_is_stale(lock_path: Path) -> bool:
    try:
        return time.time() - lock_path.stat().st_mtime > _LOCK_STALE_SECONDS
    except OSError:  # pragma: no cover - it vanished; the next attempt wins
        return False
