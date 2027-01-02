"""Which commands and scripts of an agent open the keys and sign-ins that Hermes keeps in its homes: such a one asks the
person, each time.

What counts is the file tools' own list (``agent.file_safety``). A command counts when it hands such a file, or a folder with
one in it, to a program that opens it. Listing, testing for, removing or writing one does not: the names are no secret, and
the changes have rules of their own.
"""
from __future__ import annotations

import fnmatch
import os
import re
import time
from collections.abc import Iterable, Iterator, Sequence
from functools import cached_property, lru_cache

from agent_runtime.observability import FOLDERS, work_summed
from agent_runtime.tool_guards.path_identity import only_as_written
from agent_runtime.upstream_doors import key_folders, key_names
from agent_runtime.vocabulary import reading_of_its_own, real_path

__layer__ = "models"

SAVED_KEYS_DESCRIPTION = "read the keys or sign-ins that Hermes keeps"
#: How ``settings_reading`` spells such a command for the rule.
KEYS_READ = "hermes-saved-keys read"
WORTH_READING = (r"json|auth|token|\bkey|secret|environ|vault|webapp|pairing|whatsapp|matrix|browser-profile|migration|raw"
                 r"|\b(?:tar|zip|7za?|scp|e?grep|fgrep|rg|ag|ack|diff|find|fd|security)\b")
_BEFORE = {"sudo", "command", "time", "env", "if", "then", "elif", "else", "while", "until", "do", "!", "{"}
#: They name, test, remove or write a file and show nothing of it.
_SHOWS_NOTHING = {"ls", "stat", "test", "[", "[[", "chmod", "chown", "touch", "rm", "rmdir", "unlink", "mkdir", "echo", "printf",
                  "du", "realpath", "readlink", "dirname", "basename", "find", "fd", "tee", "tree", "cd", "pushd", "export"}
_SEARCHES = {"grep", "egrep", "fgrep", "zgrep", "rg", "ag", "ack"}
#: The last of their files is where they write.
_COPIES = {"cp", "mv", "install", "rsync", "scp", "ln"}
_EDITS = {"sed", "gsed", "perl", "yq"}
#: Options of a search whose next word is neither the text looked for nor a place.
_WITH_A_VALUE = {"-A", "-B", "-C", "-m", "-t", "-T", "-g", "-j", "--type", "--type-not", "--glob", "--include", "--exclude", "--exclude-dir"}
#: Programs that go through a whole folder by themselves, and those that do with one of these letters.
_WHOLE = {"zip", "7z", "7za", "rsync", "rg", "ag", "ack", "find", "fd", "mv"}
_WHOLE_WITH = {"tar": "", "cp": "rRa", "scp": "r", "diff": "r", "grep": "rR", "egrep": "rR", "fgrep": "rR", "zgrep": "rR"}
_RUNS_CODE = re.compile(r"(?:python[\d.]*|node|deno|bun|perl|ruby|php|lua|osascript|powershell|pwsh|cmd|[gm]?awk|sqlite3)(?:\.exe)?")
_IN_CODE = re.compile(r"[^\s'\"`()\[\]{},;=<>|&]+")
_OF_THE_SYSTEM = re.compile(r"secret-tool (?:lookup|search)|security (?:find-(?:generic|internet)-password|dump-keychain|export)")
_WEB_PLACE = re.compile(r"\b(?:https?|wss?|s?ftps?|ssh|git)://(?![/\\])[^=:,]*", re.IGNORECASE)
#: ``file:///C:/x`` is ``C:/x`` there.
_FILE_ADDRESS = re.compile(r"\bfile:/{2,3}(?:localhost/)?(?=[a-z]:[\\/])", re.IGNORECASE)
_PART_WITH_A_DRIVE = re.compile(r"(?:@*[A-Za-z]:(?=[\\/]))?[^=:,]*")
_ENVIRON = re.compile(r"/proc/(?!self/|thread-self/)[^/]+/(?:task/[^/]+/)?environ")


def saved_keys_rule() -> tuple[str, str]:
    """``(pattern, description)`` for ``approval.detection.patterns``."""
    # MUTATION: leave this rule out there and no case of test_a_command_that_opens_saved_keys_asks asks.
    return re.escape(KEYS_READ) + r"\b", SAVED_KEYS_DESCRIPTION


def script_opens_saved_keys(code: str) -> bool:
    """Whether a script of the code tool names one of the files."""
    from agent_runtime.tool_guards.execution_scope import terminal_folders

    keys, folders = SavedKeys(), terminal_folders()
    return any(keys.names_one(word, folder) for word in dict.fromkeys(_IN_CODE.findall(code)) for folder in folders)


def _homes() -> tuple[str, ...]:
    """``file_safety.hermes_credential_homes``, each folder on the way looked at once."""
    home, root, _users = key_folders()
    try:
        profiles = [entry.path for entry in os.scandir(root / "profiles") if entry.is_dir()]
    except OSError:
        profiles = []
    return tuple(dict.fromkeys(map(real_path, (home, root, *profiles))))


@lru_cache(maxsize=4)
def _stores_of(homes: tuple[str, ...], _moment: int) -> tuple[frozenset[str], tuple[str, ...]]:
    """The list for these homes, which is asked for several times by one command: made again when a home comes or goes, and
    every few seconds, for a link. It is ``file_safety.credential_locations`` without what other programs keep under the
    user's home (``.ssh``, ``.netrc``), with each folder on the way looked at once: 800 looks for eighteen homes where that
    function takes 6,500 (measured), and at each of them other threads come first."""
    from agent.file_safety import HOME_CREDENTIAL_DIRS, HOME_CREDENTIAL_FILES, deny_key

    with reading_of_its_own():
        others = {deny_key(real_path(os.path.join(home, *name.split("/")))) for home in key_folders()[2]
                  for name in (*HOME_CREDENTIAL_FILES, *HOME_CREDENTIAL_DIRS)}
        # MUTATION: leave real_path out and test_the_list_is_upstreams_own misses what a link leads to.
        files, folders = ([deny_key(real_path(os.path.join(home, *name.split("/")))) for home in homes for name in names]
                          for names in key_names())
    return frozenset(files) - others, tuple(folder for folder in folders if folder not in others)


class SavedKeys:
    """The files and folders as they are on this computer now, and which command opens one."""

    def __init__(self) -> None:
        self._asked: dict[tuple[str, str], bool] = {}

    @cached_property
    def _stores(self) -> tuple[frozenset[str], tuple[str, ...]]:
        with work_summed(FOLDERS), reading_of_its_own():
            return _stores_of(_homes(), int(time.monotonic() // 5))

    def names_one(self, word: str, folder: str) -> bool:
        """Whether *word* is, or matches, one of the files, or lies in one of the folders."""
        if (word, folder) not in self._asked:
            self._asked[word, folder] = bool(word) and "\n" not in word and self._names_one(word, folder)
        return self._asked[word, folder]

    def _names_one(self, word: str, folder: str) -> bool:
        path = os.path.normpath(os.path.join(folder, os.path.expanduser(word)))
        if _ENVIRON.fullmatch(path):
            return True
        if any(sign in path for sign in "*?[{"):
            return self._matches(path)
        return any(self._is_one(spelled) for spelled in _spellings(path))

    def _is_one(self, path: str) -> bool:
        files, folders = self._stores
        return path in files or any(path == store or path.startswith(store + os.sep) for store in folders)

    def _matches(self, pattern: str) -> bool:
        files, folders = self._stores
        fixed = re.split(r"[*?\[{]", pattern, maxsplit=1)[0].rpartition(os.sep)[0]
        for spelled in _spellings(fixed or os.sep):
            asked = re.sub(r"\{[^{}]*\}", "*", spelled.rstrip(os.sep) + pattern[len(fixed):]).split(os.sep)
            for store in (*files, *folders):
                parts = store.split(os.sep)
                # ``*`` takes no hidden file; braces may.
                if (len(asked) == len(parts) or store in folders and len(asked) > len(parts)) and all(
                        fnmatch.fnmatchcase(part, sign) and not (part.startswith(".") and sign[0] in "*?[" and "{" not in pattern)
                        for part, sign in zip(parts, asked, strict=False)):
                    return True
        return False

    def lie_under(self, word: str, folder: str, *, only: Sequence[str] = (), but: Sequence[str] = (), hidden: bool = True) -> bool:
        """Whether one of them is somewhere in the folder *word*. *only* and *but* are the names a program looks at and
        leaves out, *hidden* whether it looks into hidden ones."""
        files, folders = self._stores
        for path in _spellings(os.path.normpath(os.path.join(folder, os.path.expanduser(word)))):
            for store in (*files, *folders):
                if not store.startswith(path.rstrip(os.sep) + os.sep):
                    continue
                inside = store[len(path.rstrip(os.sep)) + 1:].split(os.sep)
                name = "token.json" if store in folders else inside[-1]
                if (hidden or not any(part.startswith(".") for part in inside)) and (
                        not only or any(fnmatch.fnmatchcase(name, sign) for sign in only)) and not any(
                        fnmatch.fnmatchcase(part, sign.strip("/")) for part in inside for sign in but):
                    return True
        return False

    def opened_by(self, words: Sequence[str], taken: Iterable[str], folder: str, *, piped: bool, fed: bool) -> bool:
        """Whether this simple command opens one. *taken*: the files its input comes from; *piped*: its input is another's
        output; *fed*: a program of the same command runs what others print."""
        if any(self.names_one(word, folder) for word in taken):
            return True
        words = list(words)
        while words and words[0] in _BEFORE:
            words.pop(0)
        if not words:
            return False
        program = _program(words[0])
        if program in _SHOWS_NOTHING and not fed:
            return program in ("find", "fd") and any(word in ("-exec", "-execdir", "-ok", "-okdir", "-x", "-X") for word in words) \
                and self._tree_opened(program, words[1:], folder, piped=piped)
        if _OF_THE_SYSTEM.search(f"{program} {' '.join(words[1:3])}") or _raw_key(words):
            return True
        if program in _EDITS and any(re.match(r"-\w*i|--in-?place", word) for word in words):
            return False  # it changes the file, for which there are other rules
        # MUTATION: look into every word with a space in it and a commit's message that names a file asks.
        runs_code = fed or any(_RUNS_CODE.fullmatch(_program(word)) for word in words[:4])
        read = _files_read(program, words[1:])
        return any(self.names_one(path, folder) for word in (words[0], *read) for path in _paths(word, runs_code)) \
            or self._tree_opened(program, words[1:], folder, piped=piped)

    def _tree_opened(self, program: str, words: list[str], folder: str, *, piped: bool) -> bool:
        """Whether a program that goes through whole folders comes by one of them."""
        if not _goes_through_folders(program, words):
            return False
        into = [os.path.join(folder, value) for value in _given_to(words, "-C", "--directory")] if program == "tar" else []
        folder = into[0] if into else folder
        read = [word for word in _files_read(program, words) if not word.startswith("-")]
        if program in _SEARCHES and not piped and not read:
            read.append(".")  # none is named: it goes through where it stands
        only = _given_to(words, "--include", "-g", "--glob", "-name", "-iname", "-G")
        but = _given_to(words, "--exclude", "--exclude-dir", "--ignore", "-x")
        hidden = program not in ("rg", "ag", "fd") or bool({"--hidden", "-.", "-uu", "-uuu", "-H", "-u"} & set(words))
        return any(self.lie_under(word, folder, only=[sign for sign in only if not sign.startswith("!")],
                                  but=[*but, *(sign[1:] for sign in only if sign.startswith("!"))], hidden=hidden) for word in read)


def _spellings(path: str) -> Iterator[str]:
    """*path* as the list spells one, and where its links lead."""
    from agent.file_safety import deny_key, local_drive_spelling

    yield deny_key(path)
    if only_as_written(path):
        yield deny_key(local_drive_spelling(path))
        return
    if (led := _where_it_leads(path)) is not None:
        yield deny_key(led)


def _where_it_leads(path: str) -> str | None:
    from terminal_backends.hosted_scope import hosted_scope

    # A hosted agent's path names a file of its sandbox: it is compared as written, and nothing here is looked up by it.
    return os.path.realpath(path) if hosted_scope() is None and os.path.lexists(path) else None


def _program(word: str) -> str:
    return word.replace("\\", "/").rsplit("/", 1)[-1].lower()


def _goes_through_folders(program: str, words: list[str]) -> bool:
    if program in _WHOLE:
        return True
    if program not in _WHOLE_WITH:
        return False
    if program == "tar":
        return "--create" in words or bool(words and re.match(r"-?\w*[cru]", words[0]))
    letters = "".join(word for word in words if re.fullmatch(r"-\w+", word))
    return bool(set(_WHOLE_WITH[program]) & set(letters) or {"--recursive", "--archive"} & set(words))


def _raw_key(words: Sequence[str]) -> bool:
    """``hermes config get KEY --raw``: without it Hermes hides a key's middle."""
    return "--raw" in words and "config" in words and "get" in words


def _files_read(program: str, words: list[str]) -> list[str]:
    """The words of a command that may name what it reads: neither what it searches for nor where it writes."""
    if program in _SEARCHES:
        words = [word for at, word in enumerate(words) if not (at and words[at - 1] in _WITH_A_VALUE)]
    plain = [at for at, word in enumerate(words) if not word.startswith("-")]
    skipped = None
    if program in _SEARCHES and not any(re.match(r"-\w*[ef]|--(?:regexp|file)\b", word) for word in words):
        skipped = next(iter(plain), None)
    elif program in _COPIES and len(plain) > 1 and not any(word.startswith(("-t", "--target")) for word in words):
        skipped = plain[-1]
    return [word for at, word in enumerate(words) if at != skipped]


def _given_to(words: Sequence[str], *options: str) -> list[str]:
    """What each of *options* is given, unless it is turned around (``! -name``)."""
    found = []
    for at, word in enumerate(words):
        option, equals, value = word.partition("=")
        if option in options and not (at and words[at - 1] in ("!", "-not")):
            found += [value] if equals else [*words[at + 1:at + 2]]
    return found


def _parts_of(word: str) -> list[str]:
    """*word* at each ``=``, ``:`` and ``,``, but on Windows not behind a drive's letter."""
    if os.name != "nt":
        return re.split(r"[=:,]", word)
    return _PART_WITH_A_DRIVE.findall(_FILE_ADDRESS.sub("file:", word))


def _paths(word: str, code: bool) -> Iterator[str]:
    """What in *word* may be a path: itself, what an option is given (``--file=x``, ``-Fa=@x``, ``-Tx``), a part of a list.
    Neither the place a web address names nor what stands behind a drive's letter is one by itself."""
    yield word
    if word.startswith("-") and not word.startswith("--"):
        yield word[2:]
    if re.search(r"[=:,@]", word):
        for part in _parts_of(_WEB_PLACE.sub("", word)):
            yield part.lstrip("@")
    if code:
        yield from _IN_CODE.findall(word)
