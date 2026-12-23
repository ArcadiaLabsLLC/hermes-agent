"""Fork-owned: an agent's terminal runs the ``hermes`` of the code that is serving it.

Rows RT-AGENT-TERMINAL-HERMES-RUNS-ANOTHER-INSTALL and
RT-TERMINAL-PAYLOAD-HERMES-LOSES-TO-THE-LOGIN-PROFILE (owner 2026-11-15: "ok thats fine 4 lines ,
dont forget to add to ledger"). Ledger row ``tools/environments/local.py``.

Two facts made a terminal's ``hermes`` another install's:

* ``_resolve_hermes_bin_dir`` (upstream) pinned only a sealed payload's launcher dir. A
  checkout's own published launchers (``<code root>/.hermes/bin``, the dir pm's activation
  already puts first on the serve's PATH) were taken from ``shutil.which`` and only prepended
  when missing, so nothing kept them first.
* The terminal runs ``bash -lic``: the user's login profile (``~/.profile`` prepending
  ``~/.local/bin``) runs AFTER the spawn env is set, so even a pinned dir at the front of the
  spawn env lost to the machine install's ``~/.local/bin/hermes``. Upstream's login prelude
  (``_append_dropped_path_entries``) only re-APPENDS dropped dirs.

Eternia's built-in edition has neither: no file of it is called ``hermes``. It writes one that starts this very
install (:func:`_built_in_launcher_dir`), or a terminal would run the person's own.

The seam is two calls: :func:`pinned_launcher_dir` widens the pinned dir from "a payload's" to "a payload's, else this
checkout's own, else the built-in edition's", and :func:`front_move_line` is a shell line the login prelude runs after the
profile, putting the pinned dir first again. Pinned by ``tests/agent_runtime/chat_tools/test_terminal_pinned_hermes.py``
and ``tests/hermes_cli/test_the_built_in_edition_starts_itself.py``.
"""

from __future__ import annotations

import logging
import os
import shlex
from pathlib import Path

logger = logging.getLogger(__name__)
__layer__ = "policy"
__all__ = ["front_move_line", "pinned_launcher_dir"]

# The checkout-launcher pin. The test suite turns it off (``tests/_downstream/terminal_pinned_hermes_off.py``):
# the runner publishes the checkout's own launchers, which are the test runner's, not a serve's.
PIN_OWN_LAUNCHERS = True

# Tests point the serving code root elsewhere through this fork name, never by patching
# upstream's ``terminal_backends.local.__file__``.
# Product code never sets it.
CODE_ROOT_OVERRIDE: Path | None = None


def _holds_hermes(directory: Path) -> bool:
    names = ("hermes.exe", "hermes.cmd", "hermes") if os.name == "nt" else ("hermes",)
    return any((directory / name).is_file() for name in names)


def _built_in_launcher_dir() -> Path | None:
    """The folder with the ``hermes`` of Eternia's built-in edition, written when it is not there or names another
    interpreter (an AppImage's path changes at each start); None in a developer's install."""
    from agent_runtime.install_roots import own_hermes_argv, roots
    from agent_runtime.vocabulary import write_text_atomic

    own = own_hermes_argv()
    if own is None:
        return None
    folder = roots.store_root() / "hermes_command"
    # Git Bash runs the first on Windows too, and reads a backslash path as an escape.
    texts = {"hermes": f'#!/bin/sh\nexec {shlex.join(part.replace(os.sep, "/") for part in own)} "$@"\n'}
    if os.name == "nt":
        quoted = " ".join(f'"{part}"' for part in own).replace("%", "%%")
        texts["hermes.cmd"] = f"@echo off\r\n{quoted} %*\r\n"
    try:
        for name, text in texts.items():
            target = folder / name
            if not target.is_file() or target.read_bytes() != text.encode("utf-8"):
                write_text_atomic(target, text)
            target.chmod(0o755)
    except OSError:
        logger.warning("this install's own hermes command could not be written", exc_info=True)
        return None
    return folder


def pinned_launcher_dir(payload_dir: Path | None, code_root: Path) -> Path | None:
    """The launcher dir an agent's terminal must reach first, or ``None``.

    A sealed payload's own launcher dir when there is one (upstream's rule, unchanged), else the
    running checkout's published ``.hermes/bin`` when it holds a ``hermes``, else the built-in edition's own.
    ``None`` leaves upstream's ``which`` order in charge (a bare dev checkout with no published launchers).
    """
    if payload_dir is not None and payload_dir.is_dir():
        return payload_dir
    if not PIN_OWN_LAUNCHERS:
        return None
    own = Path(CODE_ROOT_OVERRIDE or code_root) / ".hermes" / "bin"
    # MUTATION: answer None instead and test_an_agents_terminal runs the other one.
    return own if own.is_dir() and _holds_hermes(own) else _built_in_launcher_dir()


def front_move_line(bin_dir: str | None, pinned: bool) -> str:
    """A shell line, run after the login profile, that puts *bin_dir* first on ``PATH``.

    Empty unless the dir is pinned (a payload's or the checkout's own): an unpinned ``which``
    answer keeps upstream's rule that the login PATH's order wins. The line runs once per login
    shell (each spawn, and the env snapshot's one login), so a later copy of the dir in ``PATH``
    is harmless -- the first entry wins and nothing accumulates.
    """
    if not (pinned and bin_dir and os.path.isabs(bin_dir)):
        return ""
    return f"\nPATH={shlex.quote(bin_dir)}:\"$PATH\"; export PATH"
