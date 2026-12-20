"""One door for running ``git`` as a subprocess (program rule 15's ``git_cmd``).

Every fork module that shells out to git builds the same argv — per-invocation
``-c`` config pairs, an optional ``-C <repo>``, the subcommand — and captures
text. That construction lives here once, over upstream's ``utils/git.py`` run; what a FAILURE means stays with each
caller (realm sync raises a typed ``RealmSyncError`` with scrubbed stderr, the
build stamp answers a typed reason token), because those are different
contracts over the same process.

It is the ONE fork git chokepoint, and the bundled phone profile switches it
off (no git binary on a phone): every fork caller imports ``run_git`` from
here, and ``agent_runtime.chat_tools.loop_tool_lifecycles`` answers that import there
with a loud stand-in, so a git call on the phone fails loudly instead of the
module failing to load.

Which git it runs is the host resolver's answer (``agent_runtime.vocabulary.host_tools.git_command``: PM's
Git for Windows where installed, else the bare ``git`` on the caller's PATH).

``config`` pairs last for the one call and are never written to ``.git/config``.
A secret is NEVER ON A COMMAND LINE, where every program on the computer can read
it: only the plain keys in ``_ARGV_KEYS`` become ``git -c`` arguments, every other
pair rides the child's environment (``GIT_CONFIG_COUNT``), and no caller can ask
otherwise. A pair that signs a request in (``http.<address>.extraHeader``) is
narrower still (:func:`_header_guards`): git's network verbs get it and no other does.
A caller that carries one scrubs it from any stderr it surfaces
(``realm_sync.git_redaction.scrub_config_values``).
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from agent_runtime.vocabulary.host_tools import git_command
from utils.git import run_git as _upstream_run_git

__layer__ = "stores"
__all__ = ["ORIGIN_PUSH_URL", "UNTRACKED_PATHS_Z", "VERIFY_HEAD", "run_git"]

#: ``git ls-files`` of the untracked, unignored paths, NUL-separated: the one spelling of that question.
UNTRACKED_PATHS_Z = ("ls-files", "--others", "--exclude-standard", "-z")
#: ``git rev-parse`` of the checked-out commit, quiet when there is none: the one spelling of "what is HEAD".
VERIFY_HEAD = ("rev-parse", "-q", "--verify", "HEAD")
#: ``git remote get-url`` of where ``origin`` pushes: the one spelling of that question.
ORIGIN_PUSH_URL = ("remote", "get-url", "--push", "origin")

#: The config keys that may be read in a process list: who commits, and how files are written.
_ARGV_KEYS = frozenset({"user.name", "user.email", "core.longpaths", "core.autocrlf", "core.quotepath",
                        "commit.gpgsign", "credential.interactive"})
#: The verbs that speak to a remote and touch no working tree: the only ones a sign-in is given to. ``pull`` is
#: not one (its merge runs filters and hooks): fetch signed in, then merge without.
_NETWORK_VERBS = frozenset({"clone", "fetch", "ls-remote", "push"})
_HEADER = ".extraheader"


def _header_guards(headers: Sequence[tuple[str, str]], env: dict[str, str]) -> list[str]:
    """What a call that carries a sign-in also says, as ``-c`` arguments, with its prompts turned off in ``env``.

    Git hands its environment to every program it starts, so the ones a transfer does not need are off: hooks
    (``pre-push``, ``reference-transaction``), credential helpers and askpass. Redirects are off because the
    header's address picks the header once per process: git then sends it to wherever a redirect led (git 2.43,
    read 2026-12-17). What still receives it is git's own ``git-remote-http(s)``, and git's own maintenance.
    """

    env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS="")
    off = [f"core.hooksPath={os.devnull}", "credential.helper=", "core.askPass="]
    for key, _value in headers:
        address = key[: -len(_HEADER)]
        if "://" not in address:
            raise ValueError("a git sign-in header must name the address it is for (http.<address>.extraHeader)")
        off.append(f"{address}.followRedirects=false")
    return [arg for pair in off for arg in ("-c", pair)]


def _place_config(config: Sequence[str], verb: str, env: Mapping[str, str] | None) -> tuple[list[str], Mapping[str, str] | None]:
    """``config`` split into the ``-c`` arguments and the environment that carries the rest."""

    argv: list[str] = []
    hidden: list[tuple[str, str]] = []
    headers: list[tuple[str, str]] = []
    for pair in config:
        key, equals, value = str(pair).partition("=")
        if key.lower().endswith(_HEADER):
            headers.append((key, value))
        elif key.lower() in _ARGV_KEYS or (equals and not value):
            argv += ["-c", str(pair)]
        else:
            hidden.append((key, value if equals else "true"))
    if verb not in _NETWORK_VERBS:
        headers = []
    if not (hidden or headers):
        return argv, env
    child = dict(os.environ if env is None else env)
    if headers:
        argv += _header_guards(headers, child)
    start = int(child.get("GIT_CONFIG_COUNT") or 0)
    for index, (key, value) in enumerate((*hidden, *headers), start):
        child[f"GIT_CONFIG_KEY_{index}"], child[f"GIT_CONFIG_VALUE_{index}"] = key, value
    child["GIT_CONFIG_COUNT"] = str(start + len(hidden) + len(headers))
    return argv, child


def run_git(
    args: Sequence[str],
    *,
    repo: Path | str | None = None,
    config: Sequence[str] | None = None,
    cwd: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
    text: bool = True,
    input: bytes | str | None = None,
    capture_limit: int | None = None,
) -> subprocess.CompletedProcess:
    """``git [-c PAIR ...] [-C REPO] ARGS...``, run by upstream's ``utils.git.run_git``; ``args`` starts with the
    verb, and a ``config`` pair that is not plain rides the environment (module docstring).

    Output is captured as UTF-8 text (undecodable bytes replaced) with stdin closed, and a
    non-zero exit is returned, never raised: the caller reads ``returncode``. ``text=False``
    is the byte-faithful capture (a binary patch or a blob keeps its CRLF), and ``input`` feeds
    stdin (``diff-tree --stdin``); upstream's runner gives neither, so those run the same argv here.
    """

    argv, env = _place_config(config or (), str(args[0]) if args else "", env)
    if repo is not None:
        argv.extend(["-C", str(repo)])
    argv.extend(args)
    if capture_limit is not None:
        if not text or input is not None or not timeout or capture_limit <= 0:
            raise ValueError("Bounded git reads require a deadline and text capture without input.")
        return _bounded_git_read([git_command(), *argv], env, cwd, timeout, capture_limit)
    if text and input is None:
        return _upstream_run_git(argv, cwd=cwd, env=env, timeout=timeout, git=git_command())
    stdin = {"input": input} if input is not None else {"stdin": subprocess.DEVNULL}
    decode = {"text": True, "encoding": "utf-8", "errors": "replace"} if text else {}
    return subprocess.run([git_command(), *argv], cwd=cwd, env=env, timeout=timeout, capture_output=True,
                          check=False, **stdin, **decode)


def _bounded_git_read(argv, env, cwd, timeout, limit):
    """Drain at most limit + 1 bytes. Never collect or propagate a private stderr on this read path."""
    import threading

    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env=env, cwd=cwd) as child:
        timer = threading.Timer(timeout, child.kill)
        timer.start()
        try:
            data = child.stdout.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Git response too large")
            code = child.wait(timeout=timeout)
            return subprocess.CompletedProcess(argv, code, data.decode("utf-8", "replace"), "")
        finally:
            if child.poll() is None:
                child.kill()
            timer.cancel()
            timer.join()
