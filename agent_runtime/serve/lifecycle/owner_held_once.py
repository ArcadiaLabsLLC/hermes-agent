"""Two things upstream holds once for each home of an owner: its own words, and a large write buffer for each log file."""

from __future__ import annotations

import functools
import os
from typing import Any

__layer__ = "lanes"
__all__ = ["hold_hermes_words_once", "write_logs_with_small_buffers"]

#: Python gives each open file 128 KB. A log line is written out as it comes, so nothing ever waits in there.
_LOG_BUFFER = 8192


def write_logs_with_small_buffers(hermes_logging: Any) -> None:
    """A file that is open already keeps its buffer until it is opened anew."""
    handler = hermes_logging._ManagedRotatingFileHandler
    open_file = handler._open
    if hasattr(open_file, "__wrapped__"):  # each profile's registration calls this
        return
    small = functools.partial(open, buffering=_LOG_BUFFER)

    @functools.wraps(open_file)
    def _open(self: Any) -> Any:
        self._builtin_open = small  # what Python's own FileHandler opens with
        return open_file(self)

    handler._open = _open


def hold_hermes_words_once(i18n: Any) -> None:
    """A home's own words are laid over a copy, so none sees another's."""
    load, folder = i18n._load_bundled, i18n._locales_dir
    if hasattr(load, "__wrapped__"):
        return
    held: dict[str, tuple[Any, dict[str, str]]] = {}  # by file: as many as Hermes brings

    @functools.wraps(load)
    def _load_bundled(lang: str) -> dict[str, str]:
        path = os.path.join(folder(), f"{lang}.yaml")
        try:
            state = os.stat(path)
        except OSError:
            return load(lang)
        mark = state.st_mtime_ns, state.st_size
        known, words = held.get(path, (None, {}))
        if known != mark:
            # MUTATION: hand out what is held itself and test_hermes_words_are_held_once finds one home's words in the other.
            words = load(lang)
            if words:
                held[path] = mark, words
        return dict(words)

    i18n._load_bundled = _load_bundled
