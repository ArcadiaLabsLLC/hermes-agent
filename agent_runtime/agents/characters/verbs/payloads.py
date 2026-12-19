"""The payload shapes every ``characters`` verb emits: errors, refusals, ``next`` hints, rows.

Separate so the interactive verbs, the autopilot and the payload-contract dump
build one shape from one place.
"""

from __future__ import annotations

from agent_runtime.vocabulary import emit_json
from agent_runtime.agents.characters.charsheet.errors import CharactersBusy, CharsheetRefusal, DraftBusy

__layer__ = "lanes"
__all__ = [
    "_CHARACTERS_EXPECTED",
    "_attempt_label",
    "_characters_emit",
    "_characters_error",
    "_characters_next",
    "_characters_print",
    "_characters_refusal_extra",
    "_characters_verb",
]


# ───────────────────────── character sheets (charsheet) ─────────────────────────
#
# The launcher's transport for pets is a one-shot `--json` subprocess, so the
# character QA panel's backend is the same thing: these verbs, and nothing else.
# Each handler loads a draft and calls exactly one CharacterDraft method — the
# stage machine refuses out-of-order calls, so there is no ordering logic here to
# get out of sync with the backend's.


def _characters_error(args, exc: BaseException, **extra) -> int:
    """The pets error shape, verbatim: flat `{"ok": false, "error": …}`, exit 2.

    Not `emit_harness_error`: that emits the Stage-42 envelope (`error` as a
    nested object with a code taxonomy), and a launcher panel that already parses
    the pets shape should not have to learn a second one for its sibling verbs.
    """
    from agent_runtime.agents.characters.charsheet.draft.payloads import draftsman

    data = {"ok": False, "error": str(exc)}
    data.update(extra)
    sink = getattr(args, "operation_result_sink", None)
    if sink is not None:  # the typed ``runtime.characters.*`` door: the same payload, no stdout
        sink({**data, **draftsman()})
        return 2
    print(emit_json({**data, **draftsman()}) if getattr(args, "json", False) else data["error"])
    return 2


def _characters_next(verb: str, *flags: str, alternatives=()) -> dict:
    """The machine next-step hint: `{verb, cmd}`, and sometimes a second way on.

    Measured cause (turn-efficiency plan, Stage 4b): one authoring turn spent
    seven `--help` elements and a `characters --help` working out which verb came
    next and how to spell it. Every one of those is a full API round-trip that
    re-sends the whole turn context — 60-120k prompt tokens each, late in a heavy
    turn. A payload that names its own successor answers the question before it
    is asked, and it answers it for a caller with no skill in context at all.

    A COMMAND, not a verb name: a bare name still costs a `--help` to turn into a
    command line, which is the round-trip being removed. It is spelled with the
    `hermes` entrypoint the skill teaches rather than `python -m hermes_cli.main`
    — both resolve, but the long one is noise in every trace row and the operator
    trace truncates commands at 500 chars.

    `alternatives` carries the second legal move when there genuinely are two
    (a failed batch: re-roll the row that died, or resume the ones that never
    landed). One shape, so a consumer reads `next["cmd"]` and, if it wants the
    fork, `next["alternatives"]` — never a different key per verb.

    ADDITIVE and OPTIONAL. The payloads are ruled supersets, so a new key breaks
    no consumer; a verb with no next step omits `next` rather than carrying an
    empty one, because a hint naming a verb the draft would refuse costs the
    caller exactly the round-trip this exists to save.
    """
    hint = {
        "verb": verb,
        "cmd": " ".join(["hermes", "harness", "characters", verb, *flags, "--json"]),
    }
    if alternatives:
        hint["alternatives"] = list(alternatives)
    return hint


def _characters_print(args, data: dict, human: str) -> int:
    """Print one payload as it stands: ``--json`` with the draftsman stamp, else the human line."""
    from agent_runtime.agents.characters.charsheet.draft.payloads import draftsman

    sink = getattr(args, "operation_result_sink", None)
    if sink is not None:  # the typed ``runtime.characters.*`` door: the same payload, no stdout
        sink({**data, **draftsman()})
        return 0
    print(emit_json({**data, **draftsman()}) if getattr(args, "json", False) else human)
    return 0


def _characters_emit(args, data: dict, human: str) -> int:
    """Every ``characters`` success payload: stamped with the ``home`` it read, then printed.

    An empty library from a wrong home is a well-formed ``ok: true``; the ``home`` block
    (``agent_runtime.install_roots.root_observability.attach_characters_home``) is how the envelope says
    which home answered (D3.17).
    """
    from agent_runtime.install_roots import attach_characters_home

    return _characters_print(args, attach_characters_home(dict(data)), human)


def _attempt_label(index: int, total: int | None = None) -> str:
    """How an attempt is SHOWN to a person: 1-based, and counted the same way.

    **A QA surface relabels, never renumbers.** Attempt indices are 0-based
    everywhere a machine reads them — the `status --json` history, `--attempt`,
    the revision store's one resolver — and the payloads emitted beside these
    lines keep that. But the store's own files are `attempt-1.png`,
    `attempt-2.png`, and a human line that said "attempt 0 of 3" put two
    different bases in one sentence and left an operator correlating a crop to
    a store file off by one. Every human line that shows an attempt renders it
    here, so the two numbering systems meet in exactly one place.
    """
    shown = f"attempt {index + 1}"
    return f"{shown} of {total}" if total is not None else shown


# What the backend raises for a refusal the operator can act on: a wrong stage, an
# unauthored direction, an unknown row key (ValueError); a missing draft or an
# uninstalled slug (FileNotFoundError); an --attempt out of range (IndexError);
# and the two TYPED refusals the charsheet package raises for conditions that are
# not about the request at all (`CharsheetRefusal` — a draft another generation
# already holds, a provider call past its deadline). Anything else is a bug and
# keeps its traceback.
#
# The typed pair deliberately does NOT ride `ValueError`. This tuple is the
# taxonomy the character lane actually reads — `emit_harness_error` /
# `_error_code_for_exception` are never called by any `characters` verb — so
# these two are caught HERE, and their `code` travels on the flat payload rather
# than being flattened into `invalid_request` by a mapping nothing on this lane
# consults.
_CHARACTERS_EXPECTED = (ValueError, FileNotFoundError, IndexError, CharsheetRefusal)


def _characters_refusal_extra(draft, exc: BaseException) -> dict:
    """What a TYPED charsheet refusal adds to the flat error payload.

    Two keys, both additive on a ruled superset (`_characters_next`):

    * ``code`` — the stable token (`draft_busy`, `provider_timeout`). A consumer
      that had to branch on the message text was branching on prose; the
      launcher's `CharaAuthoringOutcome.refused` already ignores keys it does
      not know, so this costs it nothing and gains it a test it can write.
    * ``busy`` — the HOLDER, for `draft_busy` only: verb, pid, host, start time,
      age, and the lock path. The last one is not decoration. There is no pid
      liveness on Windows (`os.kill(pid, 0)` kills the process — this repo's
      mutation gate refuses the probe for that reason), so a lock a crashed
      generation left behind is cleared by hand until the age ceiling laps it,
      and a refusal that withheld the path would leave the operator guessing.

    The ``next`` hint is `status` and nothing else. There genuinely is no second
    legal move — hermes cannot cancel a running generation
    (`serve.py`'s `cancel_denied`), so "wait, and look at what has landed" is
    the whole of it — and `_characters_next` is explicit that `alternatives`
    carries a second move only when there are two.
    """

    code = getattr(exc, "code", "")
    if not code:
        return {}
    extra: dict = {"code": code}
    if isinstance(exc, DraftBusy):
        details = getattr(exc, "safe_details", None)
        if details:
            extra["busy"] = dict(details)
        extra["next"] = _characters_next("status", "--draft", draft.id)
    elif isinstance(exc, CharactersBusy):
        extra["cap"] = exc.safe_details.get("cap")
    return extra


def _characters_verb(args, call, on_error=None) -> int:
    """Load `--draft`, run one backend call, emit the house payload.

    *call* takes the draft and returns `(payload_dict, human_line)`. The draft id
    and the stage AFTER the call ride on every response: a verb can advance the
    stage, and the caller's next legal verb depends on knowing that it did.

    *on_error*, when given, takes `(draft, exception)` and returns extra keys for
    the REFUSAL payload — the one place a verb knows something about its own
    failure that the flat error shape cannot carry. It runs only for refusals a
    caller can act on (`_CHARACTERS_EXPECTED`); a bug still keeps its traceback.
    """
    from agent_runtime.agents.characters.charsheet.draft.draft import CharacterDraft

    draft_id = str(getattr(args, "draft", "") or "").strip()
    try:
        draft = CharacterDraft.load(draft_id)
    except _CHARACTERS_EXPECTED as exc:
        return _characters_error(args, exc, draft=draft_id)
    try:
        result, human = call(draft)
    except _CHARACTERS_EXPECTED as exc:
        extra = dict((on_error(draft, exc) or {}) if on_error is not None else {})
        # LAST, so a typed refusal's own hint wins. `rows`'s `on_error` builds a
        # resume naming the rows that never landed — exactly right for a batch
        # that died mid-flight, and exactly wrong for a batch that was never
        # admitted because another writer holds the draft.
        extra.update(_characters_refusal_extra(draft, exc))
        return _characters_error(args, exc, draft=draft.id, stage=draft.stage, **extra)
    data = {"ok": True, "draft": draft.id, "stage": draft.stage}
    data.update(result)
    return _characters_emit(args, data, human)
