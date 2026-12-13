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

``config`` pairs are rendered as ``git -c`` arguments and never written to
``.git/config``; a caller that carries a credential in one scrubs it from any
stderr it surfaces (``realm_sync.git_redaction._scrub_config_values``).
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from agent_runtime.vocabulary.host_tools import git_command
from utils.git import run_git as _upstream_run_git

__layer__ = "stores"
__all__ = ["UNTRACKED_PATHS_Z", "run_git"]

#: ``git ls-files`` of the untracked, unignored paths, NUL-separated: the one spelling of that question.
UNTRACKED_PATHS_Z = ("ls-files", "--others", "--exclude-standard", "-z")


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
) -> subprocess.CompletedProcess:
    """``git [-c PAIR ...] [-C REPO] ARGS...``, run by upstream's ``utils.git.run_git``.

    Output is captured as UTF-8 text (undecodable bytes replaced) with stdin closed, and a
    non-zero exit is returned, never raised: the caller reads ``returncode``. ``text=False``
    is the byte-faithful capture (a binary patch or a blob keeps its CRLF), and ``input`` feeds
    stdin (``diff-tree --stdin``); upstream's runner gives neither, so those run the same argv here.
    """

    argv = [*(arg for pair in config or () for arg in ("-c", str(pair)))]
    if repo is not None:
        argv.extend(["-C", str(repo)])
    argv.extend(args)
    if text and input is None:
        return _upstream_run_git(argv, cwd=cwd, env=env, timeout=timeout, git=git_command())
    stdin = {"input": input} if input is not None else {"stdin": subprocess.DEVNULL}
    decode = {"text": True, "encoding": "utf-8", "errors": "replace"} if text else {}
    return subprocess.run([git_command(), *argv], cwd=cwd, env=env, timeout=timeout, capture_output=True,
                          check=False, **stdin, **decode)
