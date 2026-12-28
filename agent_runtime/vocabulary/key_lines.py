"""Which line of a text holds a key: the test of what is about to leave this computer (realm sync, skill sharing,
website publishing).

The shapes are ``redaction``'s and upstream's scrubber's; only a bot's token is listed here, which the scrubber's words
miss inside an address or with a dash in every run. What this module adds is the question a
refusal needs and a scrubber does not: is the value a real one? A scrubber may hide ``sk-your-key-here`` for nothing;
a refusal over it stops a person's work (``is_made_up``).
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from agent_runtime.vocabulary.redaction import (
    BEARER_TOKEN_RE, CLARIFY_TOKEN_RE, ENV_SECRET_KEYS, SECRET_KEY_SEPARATOR, SECRET_ASSIGNMENT_RE, has_secret_assignment,
    is_secret_field_name, mask_known_key_shapes,
)

__layer__ = "models"
__all__ = ["is_made_up", "key_line"]

PRIVATE_KEY_BLOCK_RE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
_KEY_BODY_RE = re.compile(r"[A-Za-z0-9+/]{24,}")
#: How far behind its first line a private key's own text begins at the latest (an encrypted one has two header lines).
_KEY_BODY_WITHIN = 400

_ASSIGNED_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])([A-Za-z][A-Za-z0-9_.-]{2,80})" + SECRET_KEY_SEPARATOR + r"['\"]?([^\s'\"`,;<>(){}\[\]]{8,})")
_ENV_NAME_RE = re.compile(r"(?i)" + ENV_SECRET_KEYS)
_WORD_RE = re.compile(r"[^\s'\"`<>(),;]{12,}")
#: A longer word is a picture or another file written out as text.
_WORD_MAX = 4096
_ADDRESS_RE = re.compile(
    r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]{1,20}://([^\s/@:'\"<>]{0,200}):([^\s/@'\"<>]{1,400})@([^\s/:'\"<>?#]{1,253})")

#: Telegram's token of a bot, alone or as an address has it (``/bot<token>/getMe``).
_BOT_TOKEN_RE = re.compile(r"(?<!\d)\d{8,12}:([A-Za-z0-9_-]{35})(?![A-Za-z0-9_-])")

#: Words a person writes where the key would stand, and runs no key maker gives.
_MADE_UP_RE = re.compile(
    r"(?i)your|example|placeholder|change[_-]?me|replace|redacted|insert|dummy|fake|sample|here\b|x{4,}|\*{3}|\.{3}|…"
    r"|12345678|abcdefgh|(.)\1{5,}")
_CODE_RE = re.compile(r"^(?:\$|os\.|process\.|import\.|self\.|this\.|env\.|config\.|settings\.|~|\./|\.\./|%.*%$)")
#: A key may begin with one of these; so do a path, an anchor and a tag, which hold no long run of letters and digits.
_ODD_FIRST = ("/", "%", "&", "@", "!")
_FILE_NAME_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,4}$")
#: ``Authorization: <scheme> <value>``, in a header, in ``curl -H`` and in JSON; a scheme is one word of letters.
_AUTHORIZATION_RE = re.compile(r"(?i)\bauthorization" + SECRET_KEY_SEPARATOR + r"['\"]?(?:[a-z]+\s+)?([^\s'\"`,;<>(){}\[\]]{16,})")
_DATE_RE = re.compile(r"\d{4}-\d\d-\d\d")
_ID_RE = re.compile(r"(?i)(?:[a-z_-]+[:_-])?[0-9a-f]+(?:-[0-9a-f]+)*")
_RUN_RE = re.compile(r"[A-Za-z0-9]{12,}")
_HOSTS_OF_NOBODY_RE = re.compile(r"(?i)^(?:localhost|127\.|0\.0\.0\.0|host$|hostname$|.*\bexample\b|.*\.(?:test|invalid|local)$)")


def is_made_up(value: str) -> bool:
    """Whether ``value`` stands where a key would and is none: a placeholder, a variable, code, a plain word."""

    if _CODE_RE.search(value) or _MADE_UP_RE.search(value):
        return True
    value = value.strip("'\"`.,;:)]}")
    if value.startswith(_ODD_FIRST) and (_FILE_NAME_RE.search(value) or not _has_a_long_run(value)):
        return True
    if _DATE_RE.match(value) or CLARIFY_TOKEN_RE.fullmatch(value):
        return True
    return not (re.search(r"[0-9]", value) and re.search(r"[A-Za-z]", value))


def _key_places(text: str) -> Iterator[int]:
    """Where in ``text`` each key begins."""

    for found in PRIVATE_KEY_BLOCK_RE.finditer(text):
        body = _KEY_BODY_RE.search(text, found.end(), found.end() + _KEY_BODY_WITHIN)
        if body is not None and not is_made_up(body.group(0)):
            yield found.start()
    for found in _ASSIGNED_RE.finditer(text):
        name, value = found.groups()
        if text[found.end():found.end() + 1] in ("(", "["):
            continue  # a call or a look-up, not a value
        if not is_made_up(value) and _names_a_key(name, value):
            yield found.start()
    for pattern in (_AUTHORIZATION_RE, BEARER_TOKEN_RE):
        for found in pattern.finditer(text):
            value = found.group(found.lastindex or 0).split()[-1]
            if len(value) >= 16 and _has_a_long_run(value) and not is_made_up(value):
                yield found.start()
    for found in _ADDRESS_RE.finditer(text):
        _user, password, host = found.groups()
        if len(password) >= 6 and not is_made_up(password) and not _HOSTS_OF_NOBODY_RE.search(host):
            yield found.start()
    # MUTATION: leave it out and test_a_key_is_found_whatever_way_it_is_written lets a bot's address go.
    for found in _BOT_TOKEN_RE.finditer(text):
        if not _MADE_UP_RE.search(found.group(1)):
            yield found.start()
    yield from _bare_keys(text)


def _names_a_key(name: str, value: str) -> bool:
    if is_secret_field_name(name):
        return True
    # ``course_key: ocw:18-06-linear-algebra`` names a row, ``key: undo:<sha256>`` and ``row_key: <uuid>`` too.
    if name.lower() == "key" or (not name.isupper() and _ID_RE.fullmatch(value)):
        return False
    return len(value) >= 16 and _has_a_long_run(value) and _ENV_NAME_RE.fullmatch(name) is not None


def _has_a_long_run(value: str) -> bool:
    """Whether letters and digits stand mixed and unbroken in it, as a key's do and a name's do not."""

    return any(re.search(r"[0-9]", run) and re.search(r"[A-Za-z]", run) for run in _RUN_RE.findall(value))


def _bare_keys(text: str) -> Iterator[int]:
    """The scrubber reads the few words that could be a key, not the whole text: a tenth of the time or less."""

    words = [found for found in _WORD_RE.finditer(text) if _could_be_a_key(found.group(0))]
    if not words or mask_known_key_shapes(shown := "\n".join(word.group(0) for word in words)) == shown:
        return
    for word in words:
        if mask_known_key_shapes(word.group(0)) != word.group(0):
            yield word.start()


def _could_be_a_key(word: str) -> bool:
    # A lone ``eyJ…`` is a page mark or other small JSON in base64; a sign-in token has its dots.
    return len(word) <= _WORD_MAX and "://" not in word and not (word.startswith("eyJ") and "." not in word) \
        and _has_a_long_run(word) and not is_made_up(word)


def key_line(text: str) -> int | None:
    """The first line of ``text`` (from 1) that holds a key, or None."""

    first = min(_key_places(text), default=None)
    if first is None and has_secret_assignment(text):
        first = SECRET_ASSIGNMENT_RE.search(text).start()
    return None if first is None else text.count("\n", 0, first) + 1
