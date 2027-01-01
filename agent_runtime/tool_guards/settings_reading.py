"""One reading of an agent's command for every question about Hermes' own settings: which program each part runs, with which
words, on which files.

The rules of ``approval/detection`` ask for ``hermes config set`` where a command starts with it, and for an edit of the
settings under ``~/.hermes``. This reading finds the same two when they are started through something else, named by a
variable, quoted in part, or reached by another path, and spells them out the way the rules read them. It answers no question
itself, so an address, the approval mode and the shared files ask alike. ``saved_keys`` says of each part whether it opens a
file with saved keys, and that is spelled out too.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shlex
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from agent_runtime.tool_guards.execution_scope import where_it_leads
from agent_runtime.tool_guards.saved_keys import KEYS_READ, WORTH_READING, SavedKeys

__layer__ = "models"

_FILES = ("config.yaml", ".env")
_WORTH_READING = re.compile(r"config|\.env|hermes|\*|\?|\[|\$|cfg|sed|yq|perl|rsync|cp|mv|install|ln|tee|<|>|" + WORTH_READING, re.IGNORECASE)
_SPOKEN = re.compile(r"\$\([^()]*\)|`[^`]*`")  # what a command prints, read as a name nobody knows before it runs
_NAME = re.compile(r"\$(?:(\w+)|\{(\w+)\})")
_GIVEN = re.compile(r"(\w+)=(.*)", re.DOTALL)
_HERMES = re.compile(r"(?:.*[/\\])?(?:ai\.)?hermes(?:\.exe)?|hermes_cli(?:\.main)?"
                     r"|(?:.*[/\\])?hermes_cli(?:[/\\](?:__)?main(?:__)?\.py)?", re.IGNORECASE)
_PROFILE = ("-p", "--profile")
_RUNS_TEXT = {"sh", "bash", "zsh", "dash", "ksh", "su", "runuser", "env", "eval", "watch", "ssh"}
_EDITS = {"sed", "gsed", "perl"}
_PLACES = {"cp", "mv", "install", "rsync", "ln"}
# A shorter command is always read: a link to a file with keys may have any name.
_SHORT = 2_000
# Characters, of a command with all that its names stand for, what it carries inside and each path in it.
_MOST_READ = 4_000_000


class _TooMuch(Exception):
    pass


def changes_read(command: str, homes: Iterable[Path], folders: Callable[[], Iterable[str]]) -> list[str]:
    """Each change of Hermes' settings in *command*, as the rules know one. *homes*: whose settings; *folders*: where it may
    be run, for a relative path. A command that takes more reading than
    it is worth is asked for, as one whose changes nobody can tell."""
    if len(command) > _SHORT and not _WORTH_READING.search(command):
        return []
    places = {str(home / name): f"~/.hermes/{name}" for home in homes for name in _FILES}
    left, keys = [_MOST_READ], SavedKeys()
    try:
        return list(dict.fromkeys(change for folder in dict.fromkeys(folders())
                                  for change in _changes(command, folder, places, keys, _Names(os.environ.items(), left), 0)))
    except _TooMuch:
        return ["hermes config edit"]


class _Names(dict[str, str]):
    """What the names of a command stand for, and how much may still be read of it, its inner commands included."""

    def __init__(self, names: Iterable[tuple[str, str]], left: list[int]) -> None:
        super().__init__(names)
        self.left = left

    def read(self, length: int) -> None:
        # MUTATION: count nothing and test_a_command_that_grows_asks_and_is_not_read_to_its_end takes all memory.
        self.left[0] -= length
        if self.left[0] < 0:
            raise _TooMuch

    def fill(self, word: str) -> str:
        """*word* with its names replaced, measured before it is made."""
        self.read(len(word) + sum(len(self.get(name or braced, "")) for name, braced in _NAME.findall(word)))
        return _NAME.sub(lambda name: self.get(name[1] or name[2]) or name[0], word)


def _changes(command: str, folder: str, places: dict[str, str], keys: SavedKeys, known: _Names, depth: int) -> Iterator[str]:
    known.read(len(command) + 1_000)  # with a copy of every name
    for spoken in _SPOKEN.findall(command) if depth < 3 else ():
        yield from _changes(spoken.strip("`$()"), folder, places, keys, _Names(known.items(), known.left), depth + 1)
    try:
        parts = list(_parts(_SPOKEN.sub("$", command)))
    except ValueError:  # an odd quote, as in a text that is written to a file (``<<``): what follows the text still runs
        parts = list(_parts(re.sub("[\"'`\\\\]", " ", command)))
    known.read(100 * len(parts))
    fed = any(_runs_what_it_is_given(words) for words, _onto, _taken, _piped in parts)
    for words, onto, taken, piped in parts:
        while words and (given := _GIVEN.fullmatch(words[0])):
            known[given[1]] = known.fill(given[2])
            words = words[1:]
        words = [known.fill(word) for word in words]
        for target in onto:
            if place := _settings(known.fill(target), folder, places):
                yield f"echo > {place}"
        if keys.opened_by(words, [known.fill(source) for source in taken], folder, piped=piped, fed=fed):
            yield KEYS_READ
        if not words:
            continue
        runs = {word.replace("\\", "/").rsplit("/", 1)[-1].lower() for word in words}
        known.read(len(words) * (len(folder) + (200 if runs & (_EDITS | _PLACES) else 20)))
        if words[0] in ("cd", "pushd"):
            gone = next((word for word in words[1:] if not word.startswith("-")), "~")
            folder = os.path.join(folder, os.path.expanduser(gone))
            continue
        if depth < 3 and runs & _RUNS_TEXT:
            text = [word for word in words if " " in word] or ([" ".join(words[1:])] if words[0] == "eval" else [])
            for carried in text:
                yield from _changes(carried, folder, places, keys, _Names(known.items(), known.left), depth + 1)
        yield from _config_call(words)
        yield from _edit(words, runs, folder, places)


def _runs_what_it_is_given(words: list[str]) -> bool:
    """``xargs``, or a shell with nothing to run but its input."""
    names = [os.path.basename(word) for word in words]
    return "xargs" in names or bool(names) and names[0] in _RUNS_TEXT - {"env"} and all(name.startswith("-") for name in names[1:])


def _parts(command: str) -> Iterator[tuple[list[str], list[str], list[str], bool]]:
    """``(words, files written to by a redirection, files read by one, whether its input is another's output)`` of each
    simple command."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    words, onto, taken, redirected, piped = [], [], [], "", False
    for token in lexer:
        if token and not token.strip(";&|()<>\n"):
            if "<" in token or ">" in token:
                redirected = token
                if words and words[-1].isdigit():
                    words.pop()
                continue
            yield words, onto, taken, piped
            words, onto, taken, redirected, piped = [], [], [], "", token.strip() == "|"
        elif redirected:
            if ">" in redirected:
                onto.append(token)
            elif redirected == "<":
                taken.append(token)
            redirected = ""
        else:
            words.append(token)
    yield words, onto, taken, piped


def _config_call(words: list[str]) -> Iterator[str]:
    """``hermes config set|unset|edit``, whatever stands before ``hermes``; a name only known when it runs counts as one."""
    before, hermes = "", False  # the last word that is no option, and whether Hermes was one of them
    for at, word in enumerate(words):
        # MUTATION: ask for the name alone and test_however_it_is_started's ``$H`` goes unasked.
        if not (word.lower() == "config" and (hermes or "$" in before) or "$" in word and hermes and _HERMES.fullmatch(words[at - 1])):
            if not word.startswith("-") and not (at and words[at - 1] in _PROFILE):
                before, hermes = word, hermes or bool(_HERMES.fullmatch(word))
            continue
        rest = words[at + 1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in _PROFILE else 1:]
        if rest and (rest[0].lower() in ("set", "unset", "edit") or "$" in rest[0]):
            verb = "set" if "$" in rest[0] else rest[0].lower()
            named = rest[1:] or (["$X"] if any(word.endswith("xargs") for word in words[:at]) else [])
            yield " ".join(["hermes config", verb, *(f'"{word}"' if "$" in word else shlex.quote(word) for word in named)])
        return


def _edit(words: list[str], runs: set[str], folder: str, places: dict[str, str]) -> Iterator[str]:
    """An edit in place of the settings, or a file put in their place."""
    spelled = [_settings(word, folder, places) for word in words] if runs & {*_EDITS, "yq"} else []
    changes_in_place = any(re.match(r"-\w*i|--in-?place", word) for word in words)
    if runs & _EDITS and any(spelled):
        yield " ".join(place or shlex.quote(word) for word, place in zip(words, spelled, strict=True))
    elif "yq" in runs and changes_in_place:
        yield from (f"sed -i s/a/b/ {place}" for place in spelled if place)
    elif runs & _PLACES and len(plain := [word for word in words[1:] if not word.startswith("-")]) > 1:
        *taken, into = plain
        for name in ("", *{os.path.basename(word) for word in taken}):
            if place := _settings(os.path.join(into, name) if name else into, folder, places):
                yield f"cp x {place}"


def _settings(word: str, folder: str, places: dict[str, str]) -> str | None:
    """How the rules spell *word*, if it is one of the settings files: by another path, through a link, or as a pattern."""
    if not word or word.startswith("-") or "\n" in word:
        return None
    path = os.path.normpath(os.path.join(folder, os.path.expanduser(word)))
    if any(sign in os.path.basename(path) for sign in "*?["):
        inside, pattern = os.path.split(path)
        return next((spelled for place, spelled in places.items() if fnmatch.fnmatchcase(os.path.basename(place), pattern)
                     and os.path.dirname(place) in (inside, where_it_leads(inside))), None)
    if Path(path).is_relative_to(os.path.expanduser("~/.hermes")):  # the rules read this place themselves
        return places.get(path)
    return places.get(path) or places.get(where_it_leads(path))
