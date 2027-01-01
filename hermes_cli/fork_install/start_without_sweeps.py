"""A chat owner, and the Eternia service, start without Python's memory sweeps.

A start makes half a million objects that stay: modules, classes, tool schemas. Python looks through all of them for
garbage again and again as they grow, one and a half seconds in all, and finds next to nothing. The sweeps come back by
themselves after :data:`SWEEPS_BACK_AFTER_S`, whatever the start did meanwhile; what nothing refers to is freed at once
as ever. What is there by then is set aside for good: each later sweep of everything stopped all threads for 0.6 to 0.9 s
to go through the start's objects again, and now takes a fifth of that. They also leave out the command line of the
``httpx`` library (:func:`_without_httpx_command_line`) and all but one language of the word stemmer
(:func:`_one_language_of_the_stemmer`). Stdlib only: ``hermes_bootstrap`` calls this before the program's
own modules are imported.
"""

from __future__ import annotations

import gc
import importlib
import sys
import threading
import types

#: Long enough for a start and its first message on a slow computer, short enough that little can pile up.
SWEEPS_BACK_AFTER_S = 30.0


def _starts_for_eternia(argv: list[str]) -> bool:
    return "--sessions-only" in argv or ("harness", "serve") in zip(argv, argv[1:])


def _sweeps_back() -> None:
    # MUTATION: leave it out and test_the_sweeps_come_back_by_themselves finds nothing set aside.
    gc.freeze()
    gc.enable()


def start_without_sweeps(argv: list[str] | None = None) -> bool:
    """Whether this process is one of the two and its sweeps wait."""
    if not _starts_for_eternia(sys.argv if argv is None else argv):
        return False
    _without_httpx_command_line()
    _one_language_of_the_stemmer()
    if not gc.isenabled():
        return False
    gc.disable()
    # MUTATION: leave the timer out and test_the_sweeps_come_back_by_themselves waits in vain.
    back = threading.Timer(SWEEPS_BACK_AFTER_S, _sweeps_back)
    back.name, back.daemon = "memory-sweeps-back", True
    back.start()
    return True


def _without_httpx_command_line() -> None:
    """``import httpx`` brings its ``httpx`` command along, and with it click, rich and pygments: a tenth of a second and
    6 MB that nobody calls here. It does without where that part cannot be imported, its own way for an install that
    lacks them; whoever imports those three by name still gets them."""
    # MUTATION: leave it out and test_the_httpx_library_comes_without_its_command finds rich loaded.
    sys.modules.setdefault("httpx._main", None)


def _one_language_of_the_stemmer() -> None:
    """The search over tools stems English words, and its library ``snowballstemmer`` loads 36 languages for that: 2.5 MB.
    It loads none where the module ``Stemmer`` is there, its faster twin, which we do not ship. This stands in for that
    one and loads the language that is asked for, the library's own."""
    def stemmer(language: str):
        # MUTATION: leave the stand-in out and test_the_stemmer_loads_the_language_asked_for finds French loaded.
        try:
            its = importlib.import_module(f"snowballstemmer.{language.lower()}_stemmer")
        except ModuleNotFoundError as exc:
            raise KeyError(f"Stemming algorithm '{language.lower()}' not found") from exc
        return getattr(its, "".join(part.capitalize() for part in language.lower().split("_")) + "Stemmer")()

    def algorithms() -> list[str]:
        import pkgutil

        return [name.removesuffix("_stemmer") for _, name, _ in pkgutil.iter_modules(importlib.import_module("snowballstemmer").__path__)
                if name.endswith("_stemmer")]

    twin = types.ModuleType("Stemmer")
    twin.Stemmer, twin.algorithms = stemmer, algorithms
    sys.modules.setdefault("Stemmer", twin)
