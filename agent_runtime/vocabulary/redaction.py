from __future__ import annotations

import json
import re
from functools import singledispatch
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from agent.redact import is_secret_field_name as _upstream_is_secret_field_name
from agent.redact import redact_registered_vault_values, redact_sensitive_text

__layer__ = "models"


# ═══════════════════════════════════════════════════════════════════════════
# Secret-shaped assignment — ONE rule, ONE home.
# ═══════════════════════════════════════════════════════════════════════════
#
# THE DEFECT THIS MODULE RETIRES (2026-07-25)
# -------------------------------------------
# The runtime carried TWELVE independent spellings of "a secret-ish key,
# followed by a separator, followed by a value" — in ``realm_sync``,
# ``repo_context`` and ``stream``,
# ``profile_runner``, ``prompt_observability``, ``operator_channels``,
# ``persona_chat_continuity``, ``persona_chat_history``, ``snapshot``, and this
# module. Every single one wrote the separator as ``\s*[:=]``.
#
# That cannot match JSON. In ``{"token": "ghp_…"}`` the key's CLOSING QUOTE
# sits between the key word and the ``:``, so ``token\s*[:=]`` never fires.
# Confirmed empirically on all twelve:
#
#     token: ghp_abcdefghij1234567890              -> CAUGHT
#     {"token": "ghp_abcdefghij1234567890"}        -> MISSED
#     {"api_key": "sk-abcdefghij1234567890"}       -> MISSED
#     {"a": {"client_secret": "abcdefghij123456"}} -> MISSED
#
# Blast radius: EVERY realm-sync artifact is JSON (``store/workspaces/*.json``,
# ``store/realms/*.json``, board ``board.json`` + ``cards/*.json``, office
# ``office.json`` + ``actors/*.json``), so ``_assert_no_secret_artifacts`` was
# blind on the whole publish surface; and the redaction lanes surfaced
# JSON-encoded credentials verbatim into ``safe_details``, proof excerpts,
# prompt observability, and archived chat transcripts.
#
# THE FIX: :data:`SECRET_KEY_SEPARATOR`. Compose every rule from it. Never
# hand-roll ``\s*[:=]`` again — a thirteenth spelling is a thirteenth blind
# spot.
#
# GROUP CONTRACT (load-bearing — several call sites rebuild output as
# ``f"{match.group(1)}=[redacted]"``): the separator is a character class with
# a quantifier plus non-capturing groups ONLY. It never shifts group numbering.
# ``tests/agent_runtime/test_secret_assignment.py`` pins that for every pattern
# exported here.
SECRET_KEY_SEPARATOR = r"['\"]?\s*[:=]\s*"

# ── Key vocabularies ───────────────────────────────────────────────────────
# Three, not twelve. They differ on purpose:
#
#   GATE  — the realm-sync PUBLISH gate. Deliberately conservative: a match
#           hard-fails an operator's whole publish, so a false positive is a
#           denial-of-service on the feature. Paired with a long, restricted
#           value shape.
#   ENV   — env-var-shaped names (``HERMES_API_KEY``, ``DB_PASSWORD``), where
#           the secret word is a SEGMENT of a longer SCREAMING_SNAKE name.
#   TEXT  — prose/diagnostic redaction. The union of every vocabulary the
#           chat / prompt / repo-context lanes used. Redaction is display-only,
#           so over-matching costs readability, never safety — this one is
#           deliberately the broadest and, like the lanes it replaces, is NOT
#           anchored on ``\b`` (it matches ``xtoken:`` too, on purpose).
GATE_SECRET_KEYS = (
    r"api[_-]?key|authorization|bearer|client[_-]?secret|oauth[_-]?token"
    r"|password|private[_-]?key|secret|token"
)
ENV_SECRET_KEYS = (
    r"(?:[A-Za-z0-9]+_)*(?:SECRET|TOKEN|PASSWORD|PASS|CREDENTIAL|API_?KEY|KEY)(?:_[A-Za-z0-9]+)*"
)
TEXT_SECRET_KEYS = (
    r"api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token"
    r"|authorization|bearer|credential|passwd|password|private[_-]?key|secret|token"
)

# ── Composed patterns ──────────────────────────────────────────────────────

#: Realm-sync PUBLISH GATE (``_assert_no_secret_artifacts``) and realm-sync
#: ``_redact_text``. One group: the key word.
#:
#: The value shape (>= 16 chars of ``[A-Za-z0-9_./+=:-]``) is what keeps the
#: gate from refusing a publish over ``{"secret": false}`` or
#: ``{"token_count": 20208}``. It is load-bearing — do NOT relax it to a
#: permissive redaction value shape, or every realm publish becomes a coin
#: flip. Verified against 14,315 live JSON artifacts: zero false positives.
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(" + GATE_SECRET_KEYS + r")\b" + SECRET_KEY_SEPARATOR + r"['\"]?[A-Za-z0-9_./+=:-]{16,}"
)

#: Env-var-shaped redaction used by stream and packet projection.
#: One group: the full key (``HERMES_API_KEY``, not just ``API_KEY``).
ENV_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(" + ENV_SECRET_KEYS + r")" + SECRET_KEY_SEPARATOR + r"(?:\"[^\"]*\"|'[^']*'|[^\s'\"]+)"
)

#: Prose/diagnostic redaction, GREEDY value (``\S+`` — runs to whitespace).
#: Two groups: (1) key, (2) value. Used where the lane either drops the whole
#: line on a hit or rewrites it as ``key: [redacted]``, so swallowing trailing
#: punctuation costs nothing. Consumers: ``operator_channels``,
#: ``persona_chat_history``, ``snapshot``, ``persona_chat_continuity``.
TEXT_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)(" + TEXT_SECRET_KEYS + r")" + SECRET_KEY_SEPARATOR + r"(\S+)"
)

#: Prose redaction, SURGICAL value (``[^\s,;]+`` — stops at a list separator).
#: Two groups: (1) key, (2) value. Used where the redacted text must stay
#: readable around the removed value — prompt capture and repo-context
#: excerpts that are fed back to an agent. Consumers: ``redact_prompt_text`` below
#: and the test seam's repo-context excerpts
#: (``tests/_downstream/_seams.py``).
TEXT_SECRET_VALUE_ASSIGNMENT_RE = re.compile(
    r"(?i)(" + TEXT_SECRET_KEYS + r")" + SECRET_KEY_SEPARATOR + r"([^\s,;]+)"
)

#: What a captured model prompt hides: the surgical assignment rule plus the bare
#: provider-key shapes. Two-group matches keep ``key=<redacted>``; one-group
#: matches are replaced whole.
_PROMPT_SECRET_PATTERNS = (
    TEXT_SECRET_VALUE_ASSIGNMENT_RE,
    re.compile(r"(?i)\b(sk-[A-Za-z0-9_-]{12,})\b"),
    re.compile(r"(?i)\b(xox[baprs]-[A-Za-z0-9-]{12,})\b"),
)


def _redacted_prompt_match(match: re.Match[str]) -> str:
    return f"{match.group(1)}=<redacted>" if match.lastindex and match.lastindex >= 2 else "<redacted>"


def redact_prompt_text(value: str) -> str:
    """Prompt text with every secret value replaced, line structure kept.

    Consumers: the model-input record and system-prompt section receipts
    (``chat_turn``) and the observability views (``prompt_observability``).
    """
    text = value
    for pattern in _PROMPT_SECRET_PATTERNS:
        text = pattern.sub(_redacted_prompt_match, text)
    return text


# ── file labels ───────────────────────────────────────────────────────────────


def safe_file_labels(value: Any) -> list[str]:
    """Bare file NAMES from a list of paths: the last segment of each, dropped
    when it carries a secret VALUE (:func:`has_secret_value`) or falls outside
    ``[A-Za-z0-9_.-]{1,96}``. A secret WORD in a file name is not a secret. The
    one owner: ``progress``, ``observability`` and ``profile_runner`` call it."""

    if not isinstance(value, list):
        return []
    labels: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if not text:
            continue
        label = Path(text.replace("\\", "/")).name
        if not label or has_secret_value(label):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", label):
            continue
        labels.append(label)
    return labels


#: A runtime clarify ticket (``clarify-<12 hex>``, ``persona_chat_continuity.clarify_tickets``)
#: is a LOOKUP KEY the asking agent echoes back whole, never a capability secret
#: (RT-DISPATCH-DELIVERY-CLARIFY-TOKEN-MASKED). One spelling: the chat wire's shield
#: (``persona_chat_continuity.bounds``) and the display reads below spare it.
CLARIFY_TICKET_RE = re.compile(r"(?<![A-Za-z0-9_-])clarify-[0-9a-f]{12}(?![A-Za-z0-9_-])")

#: The cut form (6 + ``...`` + 4) upstream's redactor made of a ticket before
#: b636d3b44b; delivery rows stored then still carry it, and it is no secret either.
_CUT_CLARIFY_TICKET_RE = re.compile(r"clarif\.\.\.[0-9a-f]{4}")

#: Quoting and punctuation a prose ``clarify_token: <ticket>.`` wraps its value in.
_VALUE_WRAPPING = "`'\".,;:)]}"


def has_text_secret_assignment(text: str) -> bool:
    """Whether *text* carries a :data:`TEXT_SECRET_ASSIGNMENT_RE` assignment whose
    value is not a clarify ticket (whole or in its old cut form).

    A teammate's question delivered to an asker carries ``clarify_token: <ticket>``;
    the display reads hid the whole message for it ("Message hidden by redaction
    boundary", RT-DELIVERED-QUESTION-HIDDEN-IN-CONSOLE). Any other assignment on the
    same text still counts, and a ticket glued to more text (no whitespace) is not
    spared, so a secret cannot ride beside one.
    """

    for match in TEXT_SECRET_ASSIGNMENT_RE.finditer(str(text or "")):
        value = match.group(2).strip(_VALUE_WRAPPING)
        # MUTATION: return True here and test_delivered_question_is_shown_in_history reddens.
        if CLARIFY_TICKET_RE.fullmatch(value) or _CUT_CLARIFY_TICKET_RE.fullmatch(value):
            continue
        return True
    return False


#: The in-band marker a masked line is replaced by. One spelling for the read
#: projection (``persona_chat_history``) and the live mirror (``chat_live_log``).
REDACTED_SECRET_LINE = "[redacted line — contained a secret]"


def mask_secret_lines(text: str) -> str:
    """``text`` with every line that carries a secret assignment
    (:func:`has_text_secret_assignment`) replaced by :data:`REDACTED_SECRET_LINE`,
    then every bare key shape upstream knows hidden (:func:`mask_known_key_shapes`).

    The ONE per-line masker: the whole line goes, never a surgical cut, so a
    value the pattern half-matched cannot survive beside the key. Split and
    joined on ``\n`` only; callers normalize line endings, strip and bound --
    after this, so a cut never halves a key the scrubber would have seen whole.
    """

    # MUTATION: return the joined lines without mask_known_key_shapes and
    # test_a_child_s_returned_bare_key_is_masked_in_the_live_chat_log reddens.
    return mask_known_key_shapes("\n".join(
        REDACTED_SECRET_LINE if has_text_secret_assignment(line) else line
        for line in text.split("\n")
    ))


def mask_known_key_shapes(text: str) -> str:
    """``text`` with every bare credential shape upstream's scrubber knows
    (``hf_…``, ``glpat-…``, ``sk-…`` …) replaced by its non-reusable
    ``«redacted:<prefix>…»`` marker, and nothing else changed.

    For the display lanes whose own rule is assignment-shaped (a ``key: value``
    line or message is hidden whole): a key written bare beside prose never
    matched that rule (RT-FU-A-BARE-KEY-IN-A-STREAM-FRAME-OR-CHAT-LOG-LINE-IS-NOT-ASKED-OF-THE-ONE-SCRUBBER,
    seen 2026-11-21 through a child's returned summary into the live chat log and
    the chat history, and a board card into the snapshot). No fork pattern list:
    upstream decides (:func:`_redact_upstream`), so a shape it learns is hidden
    here with no fork edit. Idempotent.

    Memoized by text (:class:`_MaskMemo`): a chat's stored rows are scrubbed once,
    not again on every read of the chat
    (RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT)."""

    text = str(text)
    # MUTATION: return ``_redact_upstream(text)`` here and
    # test_a_stored_rows_text_is_scrubbed_once_across_reads reddens.
    return _MASK_MEMO.mask(text)


class _MaskMemo:
    """``text -> _redact_upstream(text)``, least recently used dropped past ``capacity``.

    The scrubber is a pure function of the text and upstream's static patterns, but for
    one input: the vault values registered at the moment (``redact_registered_vault_values``,
    which the scrubber applies first). A hit is passed through that vault pass again, so a
    value registered after the text was first scrubbed is hidden on the next read; a value
    registered earlier stays hidden (its marker is in the kept answer). Texts longer than
    ``max_chars`` are scrubbed every time and never kept."""

    def __init__(self, capacity: int, max_chars: int) -> None:
        import threading
        from collections import OrderedDict

        self._lock = threading.Lock()
        self._entries: OrderedDict[str, str] = OrderedDict()
        self._capacity = capacity
        self._max_chars = max_chars

    def mask(self, text: str) -> str:
        if len(text) > self._max_chars:
            return _redact_upstream(text)
        with self._lock:
            kept = self._entries.get(text)
            if kept is not None:
                self._entries.move_to_end(text)
        if kept is not None:
            # MUTATION: return ``kept`` unpassed and
            # test_a_vault_value_registered_after_the_first_scrub_is_hidden_on_the_next reddens.
            return redact_registered_vault_values(kept)
        masked = _redact_upstream(text)
        with self._lock:
            self._entries[text] = masked
            self._entries.move_to_end(text)
            while len(self._entries) > self._capacity:
                self._entries.popitem(last=False)
        return masked

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


#: Texts kept: a few large live chats' stored rows (the owner's Neko chat held 878 on 2026-11-23).
_MASK_MEMO = _MaskMemo(capacity=8192, max_chars=65536)


def scrub_tree(
    value: Any,
    *,
    scrub: Callable[[str], str],
    list_cap: int,
    leaf: Callable[[Any], Any] = lambda item: item,
) -> Any:
    """A JSON-shaped tree with every string passed through ``scrub``.

    The ONE walk (program §3 / sheet ``stream.md``): a mapping keeps its keys
    (as ``str``) and walks its values, a list or tuple becomes a list of at most
    ``list_cap`` walked items, a string is scrubbed, anything else goes through
    ``leaf``. The scrubber is the caller's — the patterns are single-homed here,
    but which one applies is the reader's question. Dispatch is the standard
    library's type table (``functools.singledispatch``), so a subclass takes its
    base's arm exactly as the ``isinstance`` ladder it replaces did.
    """

    return _scrub(value, scrub, list_cap, leaf)


@singledispatch
def _scrub(value: Any, scrub: Callable[[str], str], list_cap: int, leaf: Callable[[Any], Any]) -> Any:
    return leaf(value)


@_scrub.register(dict)
def _scrub_mapping(value: dict, scrub: Callable[[str], str], list_cap: int, leaf: Callable[[Any], Any]) -> Any:
    return {str(key): _scrub(item, scrub, list_cap, leaf) for key, item in value.items()}


@_scrub.register(list)
@_scrub.register(tuple)
def _scrub_sequence(value: Any, scrub: Callable[[str], str], list_cap: int, leaf: Callable[[Any], Any]) -> Any:
    return [_scrub(item, scrub, list_cap, leaf) for item in value[:list_cap]]


@_scrub.register(str)
def _scrub_text(value: str, scrub: Callable[[str], str], list_cap: int, leaf: Callable[[Any], Any]) -> Any:
    return scrub(value)


# ── transport diagnostics (folded in from ``mobile_core``'s ``redact.py``) ────
#
# The July mobile core carried three rules the patterns above do not cover,
# and embedded-hermes plan D0 folds them here before that copy is re-homed:
# a ``Bearer <token>`` credential written with a SPACE (the assignment patterns
# need ``:``/``=``), a credential HEADER whose vocabulary includes cookies, and
# signed URL query values (``X-Amz-Signature=…``, ``?key=…``). Plus the mapping
# rule: a value under a credential-named key is masked whatever its shape.

#: The in-band marker for a surgically removed transport credential.
REDACTED_VALUE = "[REDACTED]"

BEARER_TOKEN_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")

#: Two groups: (1) header name, (2) value.
CREDENTIAL_HEADER_RE = re.compile(
    r"(?i)\b(authorization|proxy-authorization|x-api-key|api-key|cookie|set-cookie)"
    r"\s*[:=]\s*([^\s,;]+)"
)

#: Query-parameter name fragments whose value is a signature or credential.
SIGNED_QUERY_MARKERS = (
    "signature", "credential", "security-token", "access_token",
    "api_key", "apikey", "token", "sig", "key",
)

_URL_RE = re.compile(r"https?://[^\s\]\[<>{}\"']+")


def _signed_query_name(name: str) -> bool:
    lowered = name.lower()
    return lowered.startswith("x-amz-") or any(marker in lowered for marker in SIGNED_QUERY_MARKERS)


def redact_url(url: str) -> str:
    """``url`` with userinfo dropped and signed query values masked; shape kept."""

    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return REDACTED_VALUE
    if not parts.scheme or not parts.netloc:
        return url
    host = f"{parts.hostname or ''}:{port}" if port else parts.hostname or ""
    query = [
        (name, REDACTED_VALUE if _signed_query_name(name) else value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, host, parts.path, urlencode(query), parts.fragment))


def _redact_upstream(text: str) -> str:
    """``text`` through upstream's one scrubber: every credential SHAPE it knows.

    ``force`` — the operator's ``security.redact_secrets`` opt-out is for tool
    output, never a fork surface. ``file_read`` — a prefixed key becomes the
    non-reusable ``«redacted:ghp_…»`` (no head/tail characters on a display), and
    upstream's word-keyed assignment pass is skipped: it reads
    ``credential_profile: stagec-smoke`` as a secret, the word-for-a-value
    defect the tool-IO lane retired (2026-10-02). Assignments stay the fork's
    value-shaped :data:`TEXT_SECRET_VALUE_ASSIGNMENT_RE`. RULED 2026-11-21 in
    RT-ONE-SECRET-SCRUBBER-DECIDES-WHAT-IS-HIDDEN: owner said "when there is a
    decision for this session, do an analysis on it and go with reccomended"."""

    return redact_sensitive_text(text, force=True, file_read=True)


def _fork_transport_passes(value: str, secrets: tuple[str, ...]) -> str:
    text = BEARER_TOKEN_RE.sub(f"Bearer {REDACTED_VALUE}", str(value))
    text = CREDENTIAL_HEADER_RE.sub(lambda match: f"{match.group(1)}: {REDACTED_VALUE}", text)
    text = _URL_RE.sub(lambda match: redact_url(match.group(0)), text)
    for secret in filter(None, secrets):
        text = text.replace(secret, REDACTED_VALUE)
    return text


def redact_transport_text(value: str, *, secrets: tuple[str, ...] = ()) -> str:
    """Transport diagnostic text with bearer tokens, credential headers, signed
    URLs and each exact ``secrets`` value masked, after every shape upstream's
    scrubber knows (:func:`_redact_upstream`)."""

    return _fork_transport_passes(_redact_upstream(str(value)), secrets)


# ── secret VALUES in a tool's input or result (the operator tool-IO lane) ─────
#
# THE DEFECT THIS RETIRES (2026-10-02): the tool-IO lane blanked any LINE that
# contained a secret WORD. ``open_app_tab`` answered an auth refusal as one line
# of JSON whose prose said "no access token", and the operator console showed
# ``[redacted line — contained a secret]`` in place of the whole result —
# failure_class, message and next step included — while no secret was in it.
# A word is not a secret; a value is. So this lane scrubs VALUES: a mapping
# value under a secret-named field, a value written as a secret assignment in
# prose, a bearer/header credential, a signed URL, and every credential shape
# upstream's ``agent.redact`` knows. Field names and prose survive.

#: Field-name tails upstream's :func:`agent.redact.is_secret_field_name` does not
#: know (RT-ONE-SECRET-SCRUBBER-DECIDES-WHAT-IS-HIDDEN): every other tail the fork
#: once listed here (``token``, ``secret``, ``password``, ``api_key``,
#: ``private_key``, ``access_key`` …) is upstream's to decide.
FORK_ONLY_SECRET_FIELD_TAILS = ("passphrase", "authorization", "cookie")

#: A JWT whose header segment is 8 or 9 characters after ``eyJ``: upstream's JWT
#: shape starts at 10, the fork's at 8, so this is the one value shape the fork
#: still holds. Every other credential shape (``sk-``, ``ghp_``, ``xox?-``,
#: ``AKIA``, ``AIza``, provider prefixes, key blocks …) is upstream's.
_SHORT_JWT_RE = re.compile(
    r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{8,9}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


def is_secret_field_name(key: Any) -> bool:
    """Is ``key`` a field whose VALUE is a secret? Upstream's
    :func:`agent.redact.is_secret_field_name` decides, after control characters
    are removed (``"pass\\nword"`` is read as ``password``), on the name as
    written and as folded; the fork adds only
    :data:`FORK_ONLY_SECRET_FIELD_TAILS`, matched as a whole name or an ``_``-tail
    after camelCase/``-``/``.``/space fold to ``_``."""

    text = _CONTROL_CHARS_RE.sub("", str(key))
    folded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text).lower()
    folded = re.sub(r"[\s.\-]+", "_", folded).strip("_")
    # The folded name goes to upstream too: ``x-api-key`` is ``x_api_key`` there.
    if _upstream_is_secret_field_name(text) or _upstream_is_secret_field_name(folded):
        return True
    return any(folded == tail or folded.endswith(f"_{tail}") for tail in FORK_ONLY_SECRET_FIELD_TAILS)


def _redact_assignment_value(match: re.Match[str]) -> str:
    value = match.group(2)
    if REDACTED_VALUE in value and not value.replace(REDACTED_VALUE, "", 1).strip("\"'}])"):
        return match.group(0)  # already scrubbed: a second pass changes nothing
    return f"{match.group(0)[: match.start(2) - match.start(0)]}{REDACTED_VALUE}"


def scrub_secret_values(text: str) -> str:
    """``text`` with every secret VALUE hidden and everything else -- field
    names, prose, line structure -- kept. Idempotent.

    ONE decider (RT-ONE-SECRET-SCRUBBER-DECIDES-WHAT-IS-HIDDEN): upstream's
    :func:`agent.redact.redact_sensitive_text` (``force=True``, so the operator's
    ``security.redact_secrets`` opt-out never reaches a fork surface) owns every
    credential shape it knows, and a shape upstream learns is hidden here with no
    fork edit. The fork's passes run after it and add only what upstream lacks: a
    bare ``Bearer <token>``, a ``name=value`` credential header, signed URL
    query values, prose ``key: value`` assignments (:func:`_redact_upstream`
    says why upstream's are skipped), and an 8-9 character JWT header. Where a
    fork pass matches upstream's output (``X-Api-Key: ***``) it writes its own
    :data:`REDACTED_VALUE`, so a reader sees one marker per fork rule."""

    text = _fork_transport_passes(_redact_upstream(str(text)), ())
    text = TEXT_SECRET_VALUE_ASSIGNMENT_RE.sub(_redact_assignment_value, text)
    return _SHORT_JWT_RE.sub(REDACTED_VALUE, text)


def scrub_secret_value_tree(value: Any) -> Any:
    """A JSON-shaped copy of ``value`` with secret VALUES replaced: a value under
    a secret-named field (a boolean or ``None`` there is a fact, not a secret,
    and is kept), and every string through :func:`scrub_secret_values`. A string
    that is itself a JSON object or array is decoded and walked, so a tool that
    answers ``{"error": "<json>"}`` is read field by field, not as one line.
    Dispatch is the type table (``functools.singledispatch``), as in
    :func:`scrub_tree`."""

    return _value_tree(value)


@singledispatch
def _value_tree(value: Any) -> Any:
    return value


@_value_tree.register(dict)
def _value_tree_mapping(value: dict) -> Any:
    return {
        str(key): REDACTED_VALUE if _holds_secret(key, item) else _value_tree(item)
        for key, item in value.items()
    }


@_value_tree.register(list)
@_value_tree.register(tuple)
def _value_tree_sequence(value: Any) -> Any:
    return [_value_tree(item) for item in value]


@_value_tree.register(str)
def _value_tree_text(value: str) -> Any:
    decoded = _decoded_json_container(value)
    return scrub_secret_values(value) if decoded is None else _value_tree(decoded)


def _holds_secret(key: Any, item: Any) -> bool:
    """A secret-named field holds a secret unless its value is a bare fact
    (a boolean or ``None``)."""

    return is_secret_field_name(key) and item is not None and not isinstance(item, bool)


def _decoded_json_container(text: str) -> dict | list | None:
    """``text`` as the JSON object or array it spells, else ``None``."""

    stripped = text.strip()
    if stripped[:1] not in ("{", "["):
        return None
    try:
        decoded = json.loads(stripped)
    except ValueError:
        return None
    return decoded if isinstance(decoded, (dict, list)) else None


def has_secret_value(text: str) -> bool:
    """Does ``text`` carry a secret VALUE -- would :func:`scrub_secret_values`
    change it? The one test a lane asks before refusing an opaque id or a label,
    where a scrubbed copy would be a wrong id rather than a safe one."""

    text = str(text)
    return scrub_secret_values(text) != text


# ── local paths (the "pathish" half of the old word lists) ────────────────────
#
# A path is not a secret, but an absolute one names the operator's machine
# (``/home/<user>``, ``C:\Users\<user>``). The display lanes used to drop the
# whole field when one appeared -- or when anything had a slash in it. One
# policy instead: an absolute path is shortened to a root-relative label (or,
# outside every root, to its last segment); a relative path is already a label.

#: An absolute path token: a drive (``C:\``, ``C:/``), a UNC or ``//`` share, a
#: home (``~/``), or a POSIX root with at least two segments (``/tmp`` and a
#: ``/help`` command name in prose name no machine). The look-behind keeps a
#: URL's ``//host/path`` and a relative ``a/b`` out. A space stays inside the
#: path when the next word carries a separator (``C:\Users\Jo Smith\x``), so a
#: name with a space is not cut in half and half-leaked.
#: The look-behind also holds ``…``: a token right after one is the tail of a
#: path some lane ALREADY shortened (``…/ref/examples/web-counter``), and cutting
#: it again emitted ``……/web-counter`` (RT-TOOL-TARGET-DOUBLE-SHORTENED). A path
#: is shortened once, by whichever lane saw it whole.
_LOCAL_PATH_RE = re.compile(
    r"(?<![\w.:/\\~…-])"
    r"(?:[A-Za-z]:[\\/]|\\\\|//|~[\\/]|/(?=[^\s/\\]+/))"
    r"(?:[^\s'\"`<>|]|[ ](?=[^\s/\\'\"`<>|]*[\\/]))*"
)
_PATH_TRAILING_PUNCTUATION = ".,;:)]}"


#: The Launcher's generated-document tree's top-level segments (case-exact):
#: ``/doc/…``, ``/runtime/…``, ``/ref/…`` are virtual tree paths a tool names,
#: not the operator's machine, so every display lane keeps them as written.
GENERATED_TREE_ROOTS = ("doc", "runtime", "ref")


def generated_tree_path(path: Any) -> str | None:
    """The path's tree root (``doc`` / ``runtime`` / ``ref``) when it is shaped like a
    generated-tree path as given, else None. ``doc/x``, ``./doc/x``, ``C:\\doc\\x``,
    ``/Doc/x`` and ``//doc`` never match."""

    if not isinstance(path, str) or not path.startswith("/"):
        return None
    first = path[1:].split("/", 1)[0]
    return first if first in GENERATED_TREE_ROOTS else None


def mask_local_paths(text: str, *, roots: tuple[str, ...] = ()) -> str:
    """``text`` with every absolute path shortened: under one of ``roots`` it
    becomes the path relative to that root, anywhere else ``…/<last segment>``.
    A generated-tree path (:func:`generated_tree_path`) is a label and is kept.
    Relative paths and everything else are kept. Idempotent."""

    normalized_roots = tuple(
        str(root).replace("\\", "/").rstrip("/").lower() + "/" for root in roots if str(root).strip()
    )

    def _label(match: re.Match[str]) -> str:
        token = match.group(0)
        trailing = len(token) - len(token.rstrip(_PATH_TRAILING_PUNCTUATION))
        path, tail = (token[:-trailing], token[-trailing:]) if trailing else (token, "")
        posix = path.replace("\\", "/")
        if generated_tree_path(posix):
            return token
        for root in normalized_roots:
            if posix.lower().startswith(root) and len(posix) > len(root):
                return posix[len(root):] + tail
        segments = [segment for segment in posix.split("/") if segment and not segment.endswith(":")]
        name = segments[-1] if segments and segments[-1] != "~" else ""
        return (f"…/{name}" if name else "…") + tail

    return _LOCAL_PATH_RE.sub(_label, str(text))


def scrub_display_text(text: str, *, roots: tuple[str, ...] = ()) -> str:
    """Display text for any reader: absolute paths shortened
    (:func:`mask_local_paths`), secret VALUES replaced
    (:func:`scrub_secret_values`), every other word kept. The one policy the
    progress, event and observability lanes share -- no word list decides."""

    return scrub_secret_values(mask_local_paths(text, roots=roots))


def clip_display_text(value: Any, limit: int = 500, ellipsis: str = "...") -> str:
    """:func:`scrub_display_text` over *value*'s whitespace-collapsed text, cut to ``limit - 3``
    characters plus *ellipsis* when longer than *limit*; ``""`` for no text."""

    text = scrub_display_text(" ".join(str(value or "").strip().split()))
    return f"{text[:limit - 3]}{ellipsis}" if len(text) > limit else text
