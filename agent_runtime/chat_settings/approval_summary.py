"""One plain sentence of what a step that waits for a person does, worked out by rule from its command.

A sentence is only given for a command a rule covers whole: one program, every word of it understood, flagged for what
the sentence says and for nothing more. Two commands joined, a script, a pattern or a variable has none: the person reads
the command itself then.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable, Mapping
from typing import Any

__layer__ = "models"
__all__ = ["approval_summary", "prompt_extra"]

#: Letters, digits and what a plain name, path or option is written with. All else may join, expand or quote a command.
_PLAIN = re.compile(r"[\w ./:@=+,~'\"-]+")
_NAMES_MAX = 4


def approval_summary(command: str | None, description: str | None) -> str | None:
    # MUTATION: drop the test of the whole text and test_a_summary_covers_the_whole_step_or_is_not_given's joined
    # commands are told by their first half.
    if not command or not _PLAIN.fullmatch(command):
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    for start, flagged_as, sentence in _RULES:
        if tuple(words[:len(start)]) == start and (description or "").strip() in flagged_as:
            return sentence(words[len(start):])
    return None


def prompt_extra(prompt: Mapping[str, Any]) -> dict[str, str] | None:
    """What a chat is told of a waiting approval beyond upstream's own closed ``approval.request``, joined to it by
    ``prompt_id``. Read from the masked command, as the list of approvals reads it: the sentence holds what is shown."""
    summary = approval_summary(prompt.get("command"), prompt.get("description")) if prompt.get("kind") == "approval" else None
    return {"prompt_id": prompt["prompt_id"], "summary": summary} if summary else None


def _names_told(names: list[str]) -> str | None:
    """The names as a sentence lists them; None for one that does not say by itself what it is."""
    if not 0 < len(names) <= _NAMES_MAX or any(
            name.startswith(("-", "+", "=")) or not name.strip() or {".", ".."} & set(name.split("/")) for name in names):
        return None
    # MUTATION: leave the quotes out and test_a_step_a_rule_covers_whole_is_told_in_one_sentence reads two folders in one.
    told = ["your home folder" if name in ("~", "~/") else f'"{name}"' if re.search(r"[ ,]", name) else name for name in names]
    return told[0] if len(told) == 1 else f"{', '.join(told[:-1])} and {told[-1]}"


def _options(words: list[str], known: dict[str, str]) -> tuple[set[str], list[str]] | None:
    """The options, each by its one letter, and the other words; None when one is not *known*."""
    given, rest = set(), []
    for word in words:
        if word.startswith("--"):
            letters = known.get(word, "?")
        elif word.startswith("-"):
            letters = word[1:] or "?"
        else:
            rest.append(word)
            continue
        if not set(letters) <= set(known.values()):
            return None
        given |= set(letters)
    return given, rest


def _delete_sentence(words: list[str]) -> str | None:
    read = _options(words, {"--recursive": "r", "-R": "R", "--force": "f", "--verbose": "v"})
    named = _names_told(read[1]) if read else None
    if named is None:
        return None
    inside = f", with everything in {'it' if len(read[1]) == 1 else 'them'}" if read[0] & {"r", "R"} else ""
    return f"Deletes {named} for good{inside}."


def _reset_sentence(words: list[str]) -> str | None:
    if not words:
        return "Throws away every change in this checkout that is not committed."
    named = _names_told(words) if len(words) == 1 else None
    return named and (f"Moves this branch to {named}: commits after it leave the branch, and changes that are not "
                      "committed are lost.")


def _clean_sentence(words: list[str]) -> str | None:
    read = _options(words, {"--force": "f", "-d": "d", "-x": "x"})
    if read is None or read[1] or "f" not in read[0]:
        return None
    what = "every file and folder" if "d" in read[0] else "every file"
    return f"Deletes {what} here that git does not track{', ignored ones too' if 'x' in read[0] else ''}."


def _push_sentence(words: list[str]) -> str | None:
    read = _options(words, {"--force": "f"})
    # Without both names git's settings say which branches it is.
    if read is None or "f" not in read[0] or len(read[1]) != 2 or _names_told(read[1]) is None or ":" in read[1][1] \
            or read[1][1] == "HEAD":
        return None
    return f"Overwrites the branch {read[1][1]} on {read[1][0]}: commits that are only there are lost."


def _branch_sentence(words: list[str]) -> str | None:
    named = _names_told(words)
    return named and f"Deletes the git branch {named}, with the commits that are nowhere else."


_FORCE_PUSH = {"git force push (rewrites remote history)", "git force push short flag (rewrites remote history)"}
#: How the command starts, all it may have been flagged as, and its sentence from the words that follow.
_RULES: tuple[tuple[tuple[str, ...], set[str], Callable[[list[str]], str | None]], ...] = (
    (("rm",), {"recursive delete", "recursive delete (long flag)", "recursive delete (flags after operands)",
               "delete in root path"}, _delete_sentence),
    (("git", "reset", "--hard"), {"git reset --hard (destroys uncommitted changes)"}, _reset_sentence),
    (("git", "clean"), {"git clean with force (deletes untracked files)"}, _clean_sentence),
    (("git", "push"), _FORCE_PUSH, _push_sentence),
    (("git", "branch", "-D"), {"git branch force delete"}, _branch_sentence),
)
