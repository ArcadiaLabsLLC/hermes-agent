"""``runtime.characters.list/status/thumb/cells/sprite`` — the character-sheet read twins; ``recolour``, the first write.

Argv census rows 16-19 (launcher ``argv-census-full-2026-10-03.md``): the four
``harness characters`` read verbs rode ``dispatch_argv``, so their payloads were
untyped and a remote aim could not read them — ``thumb`` and ``sprite --no-sheet``
answer a PATH, which is useless off-box. Each twin builds the argv verb's
``--json`` payload from the same builders (``agent_runtime.agents.characters.charsheet.draft.payloads``,
``status_payload``, ``sprite_payload``) and adds the pixels a remote reader needs
in the ``runtime.media.get`` block shape (:func:`serve_rpc.media.media_block`).

* ``thumb`` adds ``media``: the crop's block when ``withinConsoleBudget``, else
  ``null`` beside the existing ``path`` and the two bound booleans that say which
  bound was missed.
* ``cells`` (``RT-CHARS-APPROVED-ROW-CELLS``) adds ``media``: the approved row's registered
  ``frames × frameW`` by ``frameH`` strip, ``null`` past the media lane's fetch cap.
* ``sprite`` returns the METADATA-ONLY ``character`` (the ``--no-sheet`` shape)
  and, when ``include_sheet`` is true, ``sheet_media`` as a block in place of the
  bare ``spritesheetBase64`` string — ``null`` past the media lane's fetch cap.

**Refusals** use the argv refusal vocabulary: a typed ``CharsheetRefusal``
answers its own ``code`` as ``data.reason`` (``ERR_HANDLER_FAILED``); a missing
draft or uninstalled slug is ``not_found`` (``ERR_NOT_FOUND``); a wrong request
(an unknown row, an out-of-range attempt, ``frame`` with ``direction``) is
``invalid_request`` (``ERR_INVALID_PARAMS``). The argv message rides ``message``.

**Tiers.** The four twins are ``read``: views of the install's character library,
no write beyond the crop cache a thumb renders into. ``runtime.characters.recolour``
(the ``harness characters recolour`` verb, ``agent_runtime.agents.characters.charsheet.draft.recolour``) writes
the draft's palette op log and the installed sheet, so it is ``console``; it runs
under the draft's generation lock and a second writer is refused as ``DraftBusy``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.vocabulary import read_flag, read_text
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = [
    "_runtime_characters_add_state",
    "_runtime_characters_approve_direction",
    "_runtime_characters_auto",
    "_runtime_characters_base",
    "_runtime_characters_cells",
    "_runtime_characters_compose",
    "_runtime_characters_list",
    "_runtime_characters_recolour",
    "_runtime_characters_reopen",
    "_runtime_characters_reroll_direction",
    "_runtime_characters_reroll_row",
    "_runtime_characters_rows",
    "_runtime_characters_sprite",
    "_runtime_characters_status",
    "_runtime_characters_thumb",
    "_runtime_characters_turnaround",
]

class _Invalid(ValueError):
    """A parameter of the wrong type; refused before any draft is loaded."""


def _charsheet_refusal(rid: Any, exc: BaseException, **extra: Any) -> dict:
    from agent_runtime.agents import CharsheetRefusal

    if isinstance(exc, CharsheetRefusal):
        code, reason = ERR_HANDLER_FAILED, str(getattr(exc, "code", "") or "charsheet_refused")
    elif isinstance(exc, FileNotFoundError):
        code, reason = ERR_NOT_FOUND, "not_found"
    else:
        code, reason = ERR_INVALID_PARAMS, "invalid_request"
    return err(rid, code, str(exc) or reason, {"reason": reason, **extra})


def _expected() -> tuple[type[BaseException], ...]:
    from agent_runtime.agents import CharsheetRefusal

    return (ValueError, FileNotFoundError, IndexError, CharsheetRefusal)


def _payload(data: dict) -> dict:
    """The argv ``_characters_emit`` envelope: stamped with the ``home`` it read, plus the draftsman."""
    from agent_runtime.agents import draftsman
    from agent_runtime.install_roots import attach_characters_home

    return {**attach_characters_home(dict(data)), **draftsman()}


def _invalid_param(key: str, sentence: str) -> _Invalid:
    """The :data:`agent_runtime.vocabulary.param_readers.Refuse` this lane hands the shared readers."""

    return _Invalid(sentence)


def _int_or_default(params: dict, key: str, default: int | None) -> int | None:
    value = params.get(key, default)
    if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
        raise _Invalid(f"{key} must be an integer")
    return value


def _params(params: Any) -> dict:
    return params if isinstance(params, dict) else {}


def _draft_verb(rid: Any, draft_id: str, call) -> dict:
    """Load the draft, run one read, answer the argv ``_characters_verb`` payload."""
    from agent_runtime.agents import CharacterDraft

    try:
        draft = CharacterDraft.load(draft_id)
    except _expected() as exc:
        return _charsheet_refusal(rid, exc, draft=draft_id)
    try:
        result = call(draft)
    except _expected() as exc:
        return _charsheet_refusal(rid, exc, draft=draft.id, stage=draft.stage)
    return ok(rid, _payload({"ok": True, "draft": draft.id, "stage": draft.stage, **result}))


@method("runtime.characters.list", tier=TIER_READ)
def _runtime_characters_list(rid: Any, params: dict, context=None) -> dict:
    """``harness characters list --json``: ``{ok, drafts: [row], characters: [row]}``."""
    from agent_runtime.agents import character_library

    try:
        library = character_library()
    except _expected() as exc:
        return _charsheet_refusal(rid, exc)
    return ok(rid, _payload({"ok": True, **library}))


@method("runtime.characters.recolour", tier=TIER_CONSOLE)
def _runtime_characters_recolour(rid: Any, params: dict, context=None) -> dict:
    """``harness characters recolour --json``. Params: ``draft``, ``from``, ``to`` (all required)."""
    params = _params(params)
    try:
        draft_id = read_text(params, "draft", refuse=_invalid_param, required=True)
        source = read_text(params, "from", refuse=_invalid_param, required=True)
        target = read_text(params, "to", refuse=_invalid_param, required=True)
    except _Invalid as exc:
        return _charsheet_refusal(rid, exc)
    return _draft_verb(rid, draft_id, lambda draft: draft.recolour(source, target))


@method("runtime.characters.status", tier=TIER_READ)
def _runtime_characters_status(rid: Any, params: dict, context=None) -> dict:
    """``harness characters status --draft <id> --json``. Params: ``draft`` (required)."""
    try:
        draft_id = read_text(_params(params), "draft", refuse=_invalid_param, required=True)
    except _Invalid as exc:
        return _charsheet_refusal(rid, exc)
    return _draft_verb(rid, draft_id, lambda draft: {"status": draft.status_payload()})


@method("runtime.characters.thumb", tier=TIER_READ)
def _runtime_characters_thumb(rid: Any, params: dict, context=None) -> dict:
    """``harness characters thumb --json`` plus ``media``.

    Params: ``draft`` (required); ``row`` or ``direction``; ``attempt`` (int,
    default -1: the latest); ``frame``, ``scale`` (int); ``square`` (bool).
    """
    from agent_runtime.agents import thumb_result

    params = _params(params)
    try:
        draft_id = read_text(params, "draft", refuse=_invalid_param, required=True)
        options = {"row_key": read_text(params, "row", refuse=_invalid_param) or "",
                   "direction": read_text(params, "direction", refuse=_invalid_param) or "",
                   "attempt": _int_or_default(params, "attempt", -1),
                   "requested_frame": _int_or_default(params, "frame", None),
                   "scale": _int_or_default(params, "scale", None),
                   "square": read_flag(params, "square", refuse=_invalid_param)}
    except _Invalid as exc:
        return _charsheet_refusal(rid, exc)

    def call(draft) -> dict:
        result = thumb_result(draft, **options)
        return {**result, "media": _thumb_media(result)}

    return _draft_verb(rid, draft_id, call)


def _thumb_media(result: dict) -> dict | None:
    """The crop's pixels, only inside the console's decode ceiling."""
    from pathlib import Path

    from agent_runtime.devices import handle_for_bytes
    from agent_runtime.serve.rpc.serve_rpc.media import media_block

    if not result["withinConsoleBudget"]:
        return None
    data = Path(result["path"]).read_bytes()
    return media_block(handle_for_bytes(data), "image/png", data)


@method("runtime.characters.cells", tier=TIER_READ)
def _runtime_characters_cells(rid: Any, params: dict, context=None) -> dict:
    """``harness characters cells --draft <id> --row <key> --json`` plus ``media``.

    Params: ``draft``, ``row`` (both required).
    """
    from pathlib import Path

    from agent_runtime.devices import MAX_FETCH_BYTES, handle_for_bytes
    from agent_runtime.serve.rpc.serve_rpc.media import media_block

    params = _params(params)
    try:
        draft_id = read_text(params, "draft", refuse=_invalid_param, required=True)
        row_key = read_text(params, "row", refuse=_invalid_param, required=True)
    except _Invalid as exc:
        return _charsheet_refusal(rid, exc)

    def call(draft) -> dict:
        result = draft.row_cells(row_key)
        data = Path(result["path"]).read_bytes()
        fits = len(data) <= MAX_FETCH_BYTES
        return {**result, "media": media_block(handle_for_bytes(data), "image/png", data) if fits else None}

    return _draft_verb(rid, draft_id, call)


@method("runtime.characters.sprite", tier=TIER_READ)
def _runtime_characters_sprite(rid: Any, params: dict, context=None) -> dict:
    """``harness characters sprite --no-sheet --json`` plus ``sheet_media``.

    Params: ``slug`` (required); ``include_sheet`` (bool, default true).
    """
    from pathlib import Path

    from agent_runtime.agents import draft as charsheet_draft
    from agent_runtime.devices import MAX_FETCH_BYTES, handle_for_bytes
    from agent_runtime.serve.rpc.serve_rpc.media import media_block

    params = _params(params)
    try:
        slug = read_text(params, "slug", refuse=_invalid_param, required=True)
        include_sheet = read_flag(params, "include_sheet", refuse=_invalid_param, default=True)
    except _Invalid as exc:
        return _charsheet_refusal(rid, exc)
    try:
        character = charsheet_draft.sprite_payload(slug, include_sheet=False)
        result: dict[str, Any] = {"ok": True, "character": character}
        if include_sheet:
            sheet = Path(character["sheet"])
            fits = sheet.stat().st_size <= MAX_FETCH_BYTES
            data = sheet.read_bytes() if fits else b""
            result["sheet_media"] = (
                media_block(handle_for_bytes(data), character["mime"], data) if fits else None)
    except _expected() as exc:
        return _charsheet_refusal(rid, exc, slug=slug)
    return ok(rid, _payload(result))


# ── the generation verbs (RT-EVERY-ACTION-ETERNIA-SENDS-HAS-A-TYPED-CALL-ON-THE-RUNNING-HERMES) ───────────────
#
# ``runtime.characters.<verb>`` for the ten ``harness characters`` verbs Eternia ran as a command line. Each
# runs the argv handler itself (``hermes_cli.harness_parts.characters.operation``), so the payload is the
# verb's ``--json`` payload. The IMAGE-GENERATING ones (turnaround, reroll_direction, rows, reroll_row,
# compose, auto) take the serve's long-run posture: the worker lane through ``defer_or_refuse`` — never the
# reader loop, refused ``runtime_stopping`` when no worker lane takes it — and are bounded only at their
# source (the provider timeouts), as every unbounded method on this serve is. The quick ones (base,
# approve_direction, reopen, add_state) go to the worker lane when there is one (``defer_or_inline``).
#
# A refusal the verb itself answers (``ok: false``) is a 4090 whose ``data`` is that payload plus
# ``reason`` (its typed ``code`` when it has one, else ``characters_refused``). A malformed call is
# -32602 ``invalid_request`` (+ ``field``) before any draft is loaded. All ten are ``console`` tier.

_LONG_RUNNING = frozenset({"turnaround", "reroll_direction", "rows", "reroll_row", "compose", "auto"})

#: verb -> (required text params, optional params)
_GENERATION_PARAMS: dict[str, tuple[frozenset, frozenset]] = {
    "base": (frozenset({"draft", "image"}), frozenset()),
    "turnaround": (frozenset({"draft"}), frozenset()),
    "reroll_direction": (frozenset({"draft", "direction"}), frozenset({"note"})),
    "approve_direction": (frozenset({"draft"}), frozenset({"direction", "all", "attempt"})),
    "rows": (frozenset({"draft"}), frozenset({"only"})),
    "reroll_row": (frozenset({"draft", "row"}), frozenset({"note"})),
    "compose": (frozenset({"draft"}), frozenset({"accept_handedness"})),
    "auto": (frozenset({"draft"}), frozenset({"through"})),
    "reopen": (frozenset({"draft"}), frozenset()),
    "add_state": (frozenset({"draft", "state"}), frozenset()),
}


class _Malformed(ValueError):
    def __init__(self, field: str):
        super().__init__(field)
        self.field = field


def _generation_params(verb: str, params: Any) -> None:
    from hermes_cli.harness_parts.characters.auto import _CHARACTERS_AUTO_STEPS

    required, optional = _GENERATION_PARAMS[verb]
    if not isinstance(params, dict):
        raise _Malformed("params")
    for key in sorted(set(params) - required - optional):
        raise _Malformed(key)
    for key in sorted(required):
        if not isinstance(params.get(key), str) or not params[key].strip():
            raise _Malformed(key)
    for key in ("note", "direction"):
        if key in params and key not in required and not isinstance(params[key], str):
            raise _Malformed(key)
    for key in ("only", "accept_handedness"):
        if key in params and (not isinstance(params[key], list)
                              or not all(isinstance(item, str) and item.strip() for item in params[key])):
            raise _Malformed(key)
    if verb == "approve_direction":
        approve_all = params.get("all", False)
        if type(approve_all) is not bool:
            raise _Malformed("all")
        direction = str(params.get("direction") or "").strip()
        # Exactly one of the argv's mutually exclusive pair.
        if approve_all == bool(direction):
            raise _Malformed("direction")
        attempt = params.get("attempt", -1)
        if type(attempt) is not int or attempt < -1 or (approve_all and attempt != -1):
            raise _Malformed("attempt")
    if verb == "auto" and params.get("through", "compose") not in _CHARACTERS_AUTO_STEPS:
        raise _Malformed("through")


def _generation(rid: Any, params: dict, context: Any, verb: str) -> dict:
    from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_CONFLICT, defer_or_inline, defer_or_refuse

    method_name = f"runtime.characters.{verb}"
    try:
        _generation_params(verb, params)
    except _Malformed as exc:
        return err(rid, ERR_INVALID_PARAMS, "Invalid character request.", {"reason": "invalid_request", "field": exc.field})

    def build() -> dict:
        from hermes_cli.harness_parts.characters.operation import characters_operation_result

        payload = characters_operation_result(verb, params)
        if payload.get("ok") is False:
            return err(rid, ERR_CONFLICT, str(payload.get("error") or "The character step was refused."),
                       {**payload, "reason": payload.get("code") or "characters_refused"})
        return ok(rid, payload)

    if verb in _LONG_RUNNING:
        from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext

        # MUTATION: answer ``defer_or_inline`` here and test_a_generation_never_runs_on_the_reader_loop reddens.
        return defer_or_refuse(rid, method_name, context if context is not None else RpcContext(), build,
                               message="The runtime cannot take a character generation now.")
    return defer_or_inline(rid, method_name, context, build)


@method("runtime.characters.base", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_base(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters base``: ``{draft, image}`` (a path on THIS machine) -> ``{ok, draft, stage, baseImage}``."""
    return _generation(rid, params, context, "base")


@method("runtime.characters.turnaround", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_turnaround(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters turnaround``: ``{draft}`` -> the proposed direction references. Long-run."""
    return _generation(rid, params, context, "turnaround")


@method("runtime.characters.reroll_direction", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_reroll_direction(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters reroll-direction``: ``{draft, direction, note?}``. Long-run."""
    return _generation(rid, params, context, "reroll_direction")


@method("runtime.characters.approve_direction", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_approve_direction(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters approve-direction``: ``{draft, direction, attempt?}`` or ``{draft, all: true}``."""
    return _generation(rid, params, context, "approve_direction")


@method("runtime.characters.rows", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_rows(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters rows``: ``{draft, only?: [row key]}``; a batch that died names its resume in ``next``. Long-run."""
    return _generation(rid, params, context, "rows")


@method("runtime.characters.reroll_row", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_reroll_row(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters reroll-row``: ``{draft, row, note?}``. Long-run."""
    return _generation(rid, params, context, "reroll_row")


@method("runtime.characters.compose", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_compose(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters compose``: ``{draft, accept_handedness?: ['<row>:<basis>']}``. Long-run."""
    return _generation(rid, params, context, "compose")


@method("runtime.characters.auto", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_auto(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters auto``: ``{draft, through?}`` -> the SUMMARY line plus ``receipts`` (every earlier line). Long-run."""
    return _generation(rid, params, context, "auto")


@method("runtime.characters.reopen", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_reopen(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters reopen``: ``{draft}``."""
    return _generation(rid, params, context, "reopen")


@method("runtime.characters.add_state", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_characters_add_state(rid: Any, params: dict, context: Any = None) -> dict:
    """``harness characters add-state``: ``{draft, state}`` (``'jumping:6'`` / ``'cheer:4:fixed'``)."""
    return _generation(rid, params, context, "add_state")
