"""The public list of every provider's models (models.dev: 330 providers, 11,000 models, 7.6 MB) is read one provider after
another, and what is equal in it is held once.

Upstream reads and writes it in one piece: for 150 to 230 ms nothing else of Hermes runs, and 28 MB stay. In parts it is
12 to 20 ms at most, and 9 MB stay (measured). Each answer is what upstream's own reading gives; nobody writes into it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from agent_runtime.vocabulary import or_leave, when_whole

__layer__ = "lanes"
__all__ = ["hold_the_model_list_once", "read_the_model_list_in_parts"]

_BETWEEN = re.compile(r"[\s,]*").match
_ONE = json.JSONDecoder().raw_decode


def hold_the_model_list_once() -> None:
    """Before anybody reads it: Eternia asks the serve for models while the chats are still loading."""
    when_whole("agent.models_dev", "the-list-in-parts", or_leave(read_the_model_list_in_parts))


def read_the_model_list_in_parts(models_dev: Any) -> None:
    """``models_dev``: ``agent.models_dev``, once it is whole. What it reads and writes with is its own name for each."""
    if hasattr(models_dev.atomic_json_write, "__wrapped__"):  # each profile's registration calls this
        return
    # All of them or none: a name that is gone is met before the first is set.
    _json, asks = models_dev.json, _Asks(models_dev.requests)
    writes = _writes_in_parts(models_dev.atomic_json_write, models_dev.atomic_write_text)
    models_dev.json, models_dev.requests, models_dev.atomic_json_write = _ReadsInParts(), asks, writes


def _in_parts(text: str) -> Any:
    """``json.loads`` of an object of objects."""
    at = _BETWEEN(text, 0).end()
    if text[at:at + 1] != "{":
        return json.loads(text)
    try:
        return _each_once(_entries(text, at + 1))
    except (ValueError, IndexError, AttributeError):
        return json.loads(text)  # it says what is wrong with it


def _entries(text: str, at: int) -> Iterator[tuple[str, Any]]:
    while text[at := _BETWEEN(text, at).end()] != "}":
        name, at = _ONE(text, at)
        colon = _BETWEEN(text, at).end()
        if text[colon] != ":":
            raise ValueError("no value")
        value, at = _ONE(text, _BETWEEN(text, colon + 1).end())
        yield name, value
    if text[at + 1:].strip():
        raise ValueError("something after its end")


def _each_once(entries: Iterator[tuple[str, Any]]) -> dict[str, Any]:
    """The prices, limits and kinds of input of most models are another model's as well."""
    words: dict[str, str] = {}
    parts: dict[str, Any] = {}
    whole = {}
    for name, entry in entries:
        for model in (entry.get("models") or {}).values():
            for field, value in model.items():
                if type(value) is str:
                    model[field] = words.setdefault(value, value)
                elif type(value) is dict or type(value) is list:
                    # By how it is written: 1 and 1.0, or another order, are two.
                    # MUTATION: key by what it equals and test_it_reads_as_upstream_does finds 1 where 1.0 was.
                    model[field] = parts.setdefault(repr(value), value)
        whole[name] = entry
    return whole


class _ReadsInParts:
    """``json`` for the file."""

    def load(self, file: Any) -> Any:
        return _in_parts(file.read())

    def __getattr__(self, name: str) -> Any:
        return getattr(json, name)


class _Asks:
    """``requests`` for the download."""

    def __init__(self, requests: Any) -> None:
        self._requests = requests

    def get(self, *args: Any, **how: Any) -> Any:
        answer = self._requests.get(*args, **how)
        answer.json = lambda: _in_parts(answer.content.decode("utf-8-sig"))
        return answer

    def __getattr__(self, name: str) -> Any:
        return getattr(self._requests, name)


def _writes_in_parts(whole: Any, write_text: Any) -> Any:
    def atomic_json_write(path: Any, data: Any, **how: Any) -> None:
        try:
            written = ",".join(f"{json.dumps(name, ensure_ascii=False)}:{json.dumps(entry, ensure_ascii=False, separators=(',', ':'))}"
                               for name, entry in data.items())
            write_text(path, f"{{{written}}}", preserve_mode=True)
        except (AttributeError, UnicodeEncodeError):  # no object, or half a letter in it: upstream's way has room for both
            whole(path, data, **how)

    atomic_json_write.__wrapped__ = whole
    return atomic_json_write
