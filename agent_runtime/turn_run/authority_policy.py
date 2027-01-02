"""The fork's turn policy around a turn on upstream's session authority: one seam in
``gateway/run_turn_runner.py::TurnRunner.run_sync`` enters :func:`authority_turn`.

A turn in a profile one persona owns runs under the request that persona's chat lane composes
(``GPTPersonaRuntime.mission_chat_request``): tool scope and block, MCP admission, approval scope, the
workspace, root and profile scopes, the credential refusal, the persona's system prompt, standing rule and
skills, the chat's speed and root, the wall and checkpoint, and the post-run API-call and token budgets. The
reasoning effort stays the gateway's: a typed session ``/reasoning``, else the persona profile's own
(``gateway.session_policy``). Whatever cannot hold refuses the turn before a model call; no rule is skipped
with a warning.
"""

from __future__ import annotations

import contextlib
import copy
import functools
import json
import os
from contextlib import contextmanager
from dataclasses import replace

from agent_runtime.turn_run.turn_starter import (
    _as_for_a_persons_message, _attendance, _sent_from_an_app, _turn_requester)

__layer__ = "lanes"
__all__ = ["LENT_ROUTE_KEYS", "authority_turn", "harness_guard_loaded"]

_NO_MODEL = ("No model is chosen for this chat, so nothing was sent. Choose a model for the chat or its agent, "
             "then send the message again.")
_LIMIT = "This reply went past a limit set for its agent, so it was ended. What it already did stays done."
#: What a lent local model's route puts in place of the chat's own: where to ask, with which key, spoken how.
LENT_ROUTE_KEYS = ("provider", "base_url", "api_key", "api_mode")
#: In a chat's own settings while the system prompt it keeps was made with its agent's memory off.
_MEMORY_OFF = "_eternia_memory_off"
#: The same, for a prompt made without some tools' guidance (``talk_only.guidance_off``).
_GUIDANCE_OFF = "_eternia_guidance_off"
_MODEL_UNSET = {"code": "model_unset", "title": _NO_MODEL, "text": _NO_MODEL}


@contextmanager
def authority_turn(turn_runner):
    """The persona's policy for the turn ``turn_runner`` (a gateway ``TurnRunner``) is about to run. One that only makes
    a new chat's agent ready (``ready_agent``) names whose message it stands in for; it answers no submission, so it leaves no facts."""

    from agent_runtime.chats import owner_turn_refused
    from agent_runtime.turn_run.authority_turn_facts import record_turn_facts
    from agent_runtime.chat_turn import ProfileRunnerError, RunBudgetExceeded

    from agent_runtime.turn_run.submission_lends import LendUnread

    ctx, seen, record = turn_runner._ctx, {}, None
    ahead_for = getattr(turn_runner, "made_ready_for", None)
    try:
        _fill_an_unstored_chats_model(ctx)
        _withhold_toolsets(ctx)
        submission_id = (ctx.persist_user_display_metadata or {}).get("submission_id")
        run, record = _run_record(submission_id, ProfileRunnerError)
        plain = seen["plain"] = _plain_profile(record, seen)
        # MUTATION: read a plain turn's owner and test_a_plain_profiles_turn_needs_no_session_owner fails on it.
        with (_stream_closed_on_failure(ctx), _author_scopes(turn_runner),
              _attendance(None if plain else turn_runner._approval_owner, submission_id, run) if ahead_for is None
              else _as_for_a_persons_message(),
              _lends(turn_runner) as lent, contextlib.ExitStack() as held,
              contextlib.nullcontext() if plain else _in_step("agent's rules", _policy(turn_runner, run, record, lent, seen, held))):
            yield
    except LendUnread as exc:
        seen["notice"] = exc.notice  # the reply's own text names no reason
        raise
    except RunBudgetExceeded:
        seen["notice"] = {"code": "run_limit_reached", "title": _LIMIT, "text": _LIMIT}
        raise
    # MUTATION: drop this and test_an_agent_with_no_model_says_so's turn fails with no notice.
    except RuntimeError as exc:
        if getattr(exc, "reason", None) != "model_unset":  # ``ChatModelUnsetError``: no tier names one, nothing composed
            raise
        seen["notice"] = _MODEL_UNSET
        raise ProfileRunnerError(_MODEL_UNSET["text"]) from exc
    finally:  # a refused turn's line too, before message.complete; it never raises: the turn's outcome stands
        if not seen.get("plain"):
            owner_turn_refused(seen.get("notice"))
            record_turn_facts(ctx, seen.get("turn"), seen.get("notice"),
                              unread_steers=seen.get("unread_steers") or _latched_steers(turn_runner))
        if record is not None:
            record.unlink(missing_ok=True)  # read once: the run it lent is over, or was refused


@contextlib.contextmanager
def _stream_closed_on_failure(ctx):
    """Upstream closes the reply's text stream when the turn returns; for one that raises it waits five seconds first."""
    try:
        yield
    except BaseException:
        # MUTATION: leave this out and test_a_persona_turn_past_its_budget's streams are cut off, not closed.
        if (stream := (getattr(ctx, "stream_consumer_holder", None) or [None])[0]) is not None:
            stream.finish()
        raise


def _plain_profile(record, seen):
    """Whether no agent owns the profile this turn runs in. Owner 2026-12-21 (Q4): a person's plain hermes outside the
    launcher is unaffected, so its turn needs no session owner; under the launcher, or for a lent run, it is refused."""
    from agent_runtime.agents import profile_personas
    from agent_runtime.install_roots import launcher_spawned
    from hermes_constants import get_hermes_home

    if personas := profile_personas(get_hermes_home()):
        if len(personas) > 1:
            # MUTATION: leave it to the composing and the chat says that some actions may already have run.
            names = " and ".join(sorted(persona.display_name or persona.id for persona in personas))
            _refuse(seen, "profile_shared_by_agents", f"{names} share one profile, so it is not clear whose rules this "
                    "chat runs under, and nothing was sent. Give each agent a profile of its own, then send the message "
                    "again.")
        return False
    # MUTATION: drop the record and test_a_turn_no_one_persona_governs' Work run is run without its agent's rules.
    if launcher_spawned(os.environ) or record is not None:
        _refuse(seen, "profile_without_agent", "No agent owns this profile, so Eternia runs no turn in it.")
    return True


def _fill_an_unstored_chats_model(ctx):
    """A messaging app's own chat has no stored policy, whose read fills an agent's profile from the install's model and
    providers (``agents.agent_profile_config``): its config is filled here."""
    from agent_runtime.agents import agent_profile_config
    from gateway.session_policy import active_policy
    from hermes_constants import get_hermes_home

    if active_policy() is None:
        ctx.user_config = agent_profile_config(get_hermes_home(), ctx.user_config or {})


def _withhold_toolsets(ctx):
    """The toolsets a bundled install switches off, in the config this turn's agent is chosen by. The agent's own build
    subtracts them for every kind of agent; here they are part of the cache key, so a grant or a revoke rebuilds it."""
    from agent_runtime.install_roots import with_withheld_toolsets
    from agent.skill_utils import parse_config_string_list

    config = ctx.user_config or {}
    section = config.get("agent") if isinstance(config.get("agent"), dict) else {}
    own = parse_config_string_list(section.get("disabled_toolsets")) or None
    withheld = with_withheld_toolsets(own)
    # MUTATION: leave the config alone and test_a_grant_is_one_agents_and_a_revoke_holds_from_the_next_turn reddens.
    if withheld is not own:
        ctx.user_config = {**config, "agent": {**section, "disabled_toolsets": withheld}}


def _refuse(seen, code, text):
    """End the turn before its model is asked, for a reason the chat shows."""
    from agent_runtime.chat_turn import ProfileRunnerError

    seen["notice"] = {"code": code, "title": text, "text": text}
    raise ProfileRunnerError(text)


def _refuse_a_chat_that_says_too_little(seen, store, chat):
    """A chat with no agent or account on record under the Launcher, and one whose settings do not read."""
    from agent_runtime.install_roots import launcher_spawned

    # MUTATION: drop this and test_a_chat_nobody_stamped_runs_no_turn_under_the_launcher reaches the model.
    if launcher_spawned(os.environ) and (chat is None or chat.unstamped):
        _refuse(seen, "chat_without_owner", "This chat records no agent or account, so its turn is refused.")
    # MUTATION: drop this and test_a_chat_whose_settings_do_not_read_says_so's turn ends with no reason.
    if chat is not None and any(store.sessions.get(str(row["id"])).model_config_corrupt for row in (chat.root, chat.row)):
        _refuse(seen, "chat_unreadable", "This chat's settings can't be read, so nothing was sent. Start a new chat "
                                         "with this agent to go on.")


def _claimed(seen, ctx, store):
    """The turn's chat. One somebody opened by writing to the agent's bot is made the agent's and its account's before
    its first turn, and so is a branch upstream made, which takes its chat's limits along."""
    from types import SimpleNamespace

    from agent_runtime import chats
    from agent_runtime.agents import profile_agent
    from agent_runtime.chat_binding import stamp_chat_owner, whose_outside
    from agent_runtime.chat_settings import take_limits_along
    from agent_runtime.vocabulary import NotFound
    from hermes_constants import get_hermes_home

    chat, home = chats.chat_in(store, ctx.session_id), get_hermes_home()
    held = chat is not None and chat.instance_id is not None
    if held:  # one begun with /new reads as the copy's whose chat was before it, until it is claimed for itself
        own = store.sessions.get(ctx.session_id).model_config or {}
        # MUTATION: leave it out and test_a_chat_begun_with_new's chat stays the old copy's, in no list.
        held = not own.get("_reset_from") or bool(own.get("persona_instance_id") or chat.root.get("message_count"))
        # The row as it reads says whether it is a branch, so no other chat is read once more.
        facts, root = chats.row_metadata(chat.root), str(chat.root["id"])
        if facts.get("_branched_from") and not (store.sessions.get(root).model_config or {}).get("persona_instance_id"):
            with _a_copy_that_is_here(seen, chat):
                if profile_agent(home, facts["persona_instance_id"]) is None:
                    raise NotFound(chat.instance_id)
            # As what it reads as: a paired install's and a monitor's stay theirs, one in an app stays that app's.
            # MUTATION: leave either out and test_a_branch_is_stamped_as_what_it_is's branch is the operator's own.
            stamp = {key: facts.get(key) for key in ("persona_instance_id", "client_scope", "lens_monitor_id", "peer_install_id")}
            if chat.from_an_app:
                row = chat.root
                seat = whose_outside(home, ctx.source) or whose_outside(home, SimpleNamespace(
                    platform=SimpleNamespace(value=row["source"]), chat_id=row.get("chat_id"), user_id=row.get("user_id"),
                    user_name=None))
                stamp.update({key: value for key, value in (seat or {}).items() if key.startswith("channel_")})
            # MUTATION: leave it out and test_no_turn_of_a_branch_runs_before_its_limits_stand's branch has every tool.
            stamp_chat_owner(stamp, session_id=root, agent=(facts.get("persona_id"), facts["persona_instance_id"]),
                             take_limits=take_limits_along)
            chat = chats.chat_in(store, ctx.session_id)
            # MUTATION: run it and the same test's damaged file lets one turn of the branch through.
            if not (store.sessions.get(root).model_config or {}).get("persona_instance_id"):
                _refuse(seen, "permissions_unreadable", "What this chat's agent may do can't be read, so nothing was sent.")
    if held or (stamp := whose_outside(home, ctx.source)) is None:
        return chat
    if (agent := profile_agent(home, stamp["persona_instance_id"])) is None:
        _refuse(seen, "retired_persona_instance", "The agent of this bot was removed, so nothing was sent.")
    # MUTATION: leave it unstamped and test_each_person_has_a_chat_of_their_own's chat is in no list of Eternia's.
    stamp_chat_owner(stamp, session_id=ctx.session_id, agent=agent)
    return chats.chat_in(store, ctx.session_id)


@contextmanager
def _a_copy_that_is_here(seen, chat):
    """Refuses the turn composed inside when its chat's agent copy was removed or its record does not read, and when the
    engine its provider needs is left out."""
    from agent_runtime.providers import ProviderDependencyError, unsent_reason
    from agent_runtime.vocabulary import NotFound, PersonaInstancesUnreadable

    try:
        yield
    except NotFound as gone:
        if chat is None or str(gone) != chat.instance_id:
            raise
        _refuse(seen, "retired_persona_instance", "The agent of this chat was removed, so nothing was sent. Start a new "
                                                  "chat with an agent to go on.")
    except PersonaInstancesUnreadable:
        _refuse(seen, "agent_unreadable", "The record of this chat's agent can't be read, so nothing was sent.")
    except ProviderDependencyError as lacking:
        # MUTATION: raise it as it is and test_a_turn_on_a_damaged_engine_says_so_before_the_model_is_asked has no words.
        if (unsent := unsent_reason(lacking, lacking.provider)) is not None:
            _refuse(seen, *unsent)
        raise


def _is_with_a_guest(turn_runner, seen, chat):
    """Whether the chat is with somebody who is not marked as the agent's owner; ends a turn none of them wrote."""
    from agent_runtime import chat_binding
    from agent_runtime.turn_run.guest_turn import keep_reply
    from hermes_constants import get_hermes_home

    ctx = turn_runner._ctx
    guest = chat_binding.with_a_guest(get_hermes_home(), chat.root if chat is not None else {"source": ctx.source.platform.value})
    # Nobody can write there from here (``acting_account``); this ends what was waiting when its person was unmarked, and
    # what the gateway starts by itself.
    # MUTATION: run it and test_a_guests_chat_takes_only_the_guests_words sends Ana the answer to it.
    if guest and not _sent_from_an_app(turn_runner._approval_owner):
        keep_reply(get_hermes_home(), ctx.source, None)
        _refuse(seen, "chat_of_a_guest", "This is somebody else's chat with your agent, so nothing was sent. Write in a chat "
                                         "of your own.")
    if guest:
        keep_reply(get_hermes_home(), ctx.source, {})  # nothing left of a turn before
    return guest


def _prepare(turn, seen):
    """The turn made ready to run, or refused in words where its provider cannot be used."""
    from agent_runtime.providers import refuse_an_unusable_chosen_credential, unsent_reason

    request = turn.request
    try:
        # MUTATION: leave it out and test_a_used_up_sign_in_says_so's saved key is spent.
        refuse_an_unusable_chosen_credential(request)
        turn.prepare(turn.ledger)
    except Exception as exc:  # asked here, where the install's keys are the ones read
        # MUTATION: raise it as it is and test_a_provider_that_cannot_be_used's chat only says something went wrong.
        if (unsent := unsent_reason(exc, request.provider)) is not None:
            _refuse(seen, *unsent)
        raise


def _offer_its_tools(turn, turn_runner, guest, left_out=()):
    """Sets the toolsets the turn is offered, and answers the tools it is refused. ``left_out``: the tools the chat's
    own memory switch takes away."""
    from agent_runtime.chat_tools import AllToolsBut, as_block
    from agent_runtime.turn_run.guest_turn import TOOLS
    from agent_runtime.turn_run.operator_turn_runtime import _blocked_tool_names_for_run, _enabled_toolsets_for_run
    from agent_runtime.turn_run.ready_agent import built_from

    ctx, request = turn_runner._ctx, turn.request
    # MUTATION: block by name and test_a_guest_only_talks's guest gets no turn at all.
    blocked = AllToolsBut(TOOLS) if guest else _blocked_tool_names_for_run(request)
    if left_out:
        blocked = as_block(blocked) | frozenset(left_out)
    turn_runner.built_from = built_from(ctx, request)
    _leave_an_agent_built_with_other_tools(turn_runner, blocked, request.skip_memory)
    turn.toolsets = _enabled_toolsets_for_run(request, turn.admitted_servers)
    if turn.toolsets is not None and not guest and "bot_room" in (ctx.enabled_toolsets or ()):
        turn.toolsets = [*turn.toolsets, "bot_room"]  # a hosted room member keeps the room's own tools
    ctx.enabled_toolsets = turn.toolsets
    # Union: what the authority already took away (a room's clarify) stays away.
    # Upstream reads the saved notes for whoever is offered the memory toolset, left out or not.
    # MUTATION: leave it on and test_an_agent_is_built_with_its_notes_or_without's agent holds both notes.
    no_memory = (*left_out, *(("memory",) if request.skip_memory else ()))
    ctx.disabled_toolsets = sorted({*(ctx.disabled_toolsets or ()), *(request.disabled_toolsets or ()), *no_memory}) or None
    return blocked


@contextmanager
def _in_step(name, held):
    """*held* entered as one named step of a recording; the turn it is held for is not."""
    from agent_runtime.observability import work_step

    with contextlib.ExitStack() as stack:
        with work_step(name):
            given = stack.enter_context(held)
        yield given


@contextmanager
def _policy(turn_runner, run, record, lent, seen, held):
    """The persona's policy around the turn, composed with this chat's app functions already bound (the lane
    offers their toolset only while the registry holds them)."""

    from agent_runtime import agent_lifecycle, chat_binding, chats
    from agent_runtime.characters import face_names
    from agent_runtime.chat_settings import unstored_chat_config
    from agent_runtime.chats import wear_faces
    from agent_runtime.chat_turn import live_turns
    from agent_runtime.turn_run import operator_turn_scopes, talk_only
    from agent_runtime.turn_context import TurnGiven, own_character, remembered
    from agent_runtime.turn_run.authority_turn_facts import own_message, skipped_question_note
    from agent_runtime.chat_turn import chat_folder_path_for, chosen_folder
    from agent_runtime.turn_run.owner_suggestions import suggestion_after
    from agent_runtime.turn_run.ready_agent import begin_ready_agent
    from agent_runtime.chat_tools import AllToolsBut, bound_tool_block, look_back_asks, story_in_hand
    from agent_runtime.turn_run.guest_turn import as_a_guest, keep_reply
    from agent_runtime.turn_run.operator_turn_policy import OperatorTurn
    from agent_runtime.turn_run.story_turn import know_the_turns_chat
    from agent_runtime.chat_turn import ProfileRunnerError
    from agent_runtime.turn_run.profile_runner.status import _binding_for_profile
    from agent_runtime.turn_run.profile_runner.workdir import _validate_workdir
    from agent_runtime.turn_run.submission_lends import lent_text
    from agent_runtime.chat_turn import sent_by_a_person
    from gateway.session_authorities import active_authority
    from gateway.session_persistence import authority_persistence
    from gateway.session_policy import active_policy
    from hermes_cli.runtime_provider import frozen_runtime_config
    from hermes_constants import get_hermes_home

    ctx = turn_runner._ctx
    store = authority_persistence(active_authority(turn_runner._runner))
    chat = _claimed(seen, ctx, store)
    _refuse_a_chat_that_says_too_little(seen, store, chat)
    guest = _is_with_a_guest(turn_runner, seen, chat)
    # The agent's current chat follows the person, from this computer, their phone or their other one. The old engine
    # moved it on every turn but a separate chat's, so another agent's request took the person's schedules along.
    # Before the model is asked: an owner that dies mid-reply has it already. Before the turn is composed: a chat on its
    # agent's bare name is put on a copy here, whose folder this message works in.
    # MUTATION: drop either test and test_only_the_persons_turn's schedule, agent, room or goal round moves the chat.
    by_a_person = own_message(ctx) is not None  # it opens the admissions' file
    if by_a_person and sent_by_a_person() and chat_binding.make_current(
            chat, place=agent_lifecycle.reuse_or_place):
        chat = chats.chat_in(store, ctx.session_id)
    know_the_turns_chat(ctx.session_id, chat)
    thinking = None
    if active_policy() is None:  # once the chat is its agent's; what a stored policy resolves to has it already
        profiles = ctx.user_config or {}
        ctx.user_config, thinking = unstored_chat_config(profiles, store, ctx.session_id)
        if ctx.user_config.get("model") != profiles.get("model"):
            # Upstream takes the model from here and its provider from the profile's file.
            # MUTATION: leave it out and test_an_agents_own_provider_answers_in_a_messaging_app asks the profile's.
            held.enter_context(frozen_runtime_config(ctx.user_config))
    root = str(chat.root["id"]) if chat is not None else ctx.session_id
    agents: list = []
    # MUTATION: leave it out and test_an_ordinary_message_opens_no_chat_for_its_level counts the openings.
    held.enter_context(story_in_hand(chat, (root, ctx.session_id)))
    left_out = () if guest or talk_only.remembers(store, root, chat) else talk_only.PAST_CHATS
    given, folder_is_chosen = TurnGiven(), (
        bool(run.get("workdir")) or chosen_folder(store, chat, active_policy()) is not None)
    # MUTATION: pass no instance and test_what_looks_the_running_turn_up's row tool finds no calling agent.
    with _a_copy_that_is_here(seen, chat):
        runner, request, invocation = _policy_from_persona(
            ctx, run, root, chat.instance_id if chat is not None else None, _turn_account(store, ctx.session_id, run),
            (lambda persona, _copy, **_: agents.append(persona) or {}) if guest else
            functools.partial(_given, given, by_a_person=by_a_person, root=root,
                              turn_id=str(ctx.inbound_message_id or ctx.run_generation or ""), history=_history(ctx),
                              folder_is_chosen=folder_is_chosen, run_workdir=run.get("workdir"),
                              kept_agent=_kept_agent(turn_runner), message=ctx.message,
                              record=chat.root if chat is not None else None))
    if guest:
        request = as_a_guest(request, agents[0], ctx.message)
    else:
        request = talk_only.as_talk(request, ctx.message)
        if left_out:
            # MUTATION: leave it out and test_a_chat_that_remembers_nothing_is_sent_no_outside_memory reddens.
            request = replace(request, skip_memory=True)
    held.enter_context(invocation)
    held.enter_context(own_character())
    _validate_workdir(request.workdir)
    binding = _binding_for_profile(request.profile)
    if binding.readiness != "ready":
        raise ProfileRunnerError(binding.summary)
    turn = seen["turn"] = OperatorTurn(runner, binding, request)
    turn.guidance_off = talk_only.guidance_off(request, left_out)
    turn.note = "" if guest else "\n\n".join(filter(None, (given.note, skipped_question_note(root))))
    typed, composed = ctx.message, request.user_message
    turn.tail = composed[len(typed):] if isinstance(typed, str) and typed and composed.startswith(typed) else ""
    with operator_turn_scopes.scopes(turn) as scope:
        _refuse_without_the_harness_guard(ProfileRunnerError)
        turn.tail += "" if guest else lent_text(*lent, ctx.session_id)
        turn.mcp_scope = scope
        turn.stopped = functools.partial(_stopped_before_its_agent, turn_runner)
        turn.waits_for_servers = functools.partial(_say_what_it_waits_for, turn_runner)
        scope.enter_context(_local_model(turn_runner, request, seen))
        _prepare(turn, seen)
        turn.tail += "" if guest else remembered(
            chat, store, ctx, _history(ctx), turn.runtime, functools.partial(_a_person_sent_it, turn_runner, chat))
        blocked = _offer_its_tools(turn, turn_runner, guest, left_out)
        scope.enter_context(look_back_asks(talk_only.look_back(
            persona_id=request.terminal_envelope_scope.persona_id, root=root,
            mode=request.terminal_envelope_scope.permission_mode)))
        scope.enter_context(bound_tool_block(blocked, session_ids=(ctx.session_id, request.session_id)))
        scope.enter_context(_lens_limits(run, record, request, ProfileRunnerError))
        turn.live = scope.enter_context(live_turns.live_turn(
            turn_id=request.turn_id or "", session_id=ctx.session_id or "",
            persona_instance_id=request.persona_instance_id or "", agent=None, request=request))
        if turn.live is not None:
            owner = turn_runner._approval_owner
            turn.live.owner_chat = (owner[1] if owner else ctx.session_id) or ""
        ctx.AIAgent = functools.partial(_policy_agent, turn, blocked, seen, guest)
        run_conversation = turn_runner._run_conversation_with_approval

        def with_policy(agent, *args):
            # MUTATION: leave it out and test_an_agents_own_model_answers_in_a_messaging_app thinks as its profile.
            agent.reasoning_config = thinking or agent.reasoning_config
            begin_ready_agent(agent)
            wear_faces(agent, () if guest else face_names(get_hermes_home()), turn_runner)
            if isinstance(blocked, AllToolsBut) and "memory" not in blocked:  # asked each turn: either model may have changed
                # MUTATION: leave it out and test_no_look_back_on_another_model reddens.
                agent.skip_background_review = talk_only.looks_back_elsewhere(agent)
            with (_keeping_unread_steers(agent, seen), _door(turn, agent, ctx), _run_folder(
                    agent, ctx.session_key, request.workdir, chat_folder_path_for(request.persona_instance_id, root),
                    lent=bool(run.get("workdir"))),
                  _slot_env(given.slot_bindings, ctx.session_key), _slot_worktrees(ctx, given.workspace_id, request),
                  suggestion_after(agent, root, own_message(ctx))):
                ended = run_conversation(agent, *args)
                if chat is not None and chat.from_an_app:  # one that ran as the owner's is no answer for a guest
                    keep_reply(get_hermes_home(), ctx.source, ended if guest else None)
                return ended

        with _swapped(turn_runner, "_run_conversation_with_approval", with_policy):
            yield


def _a_person_sent_it(turn_runner, chat):
    """Whether the turn answers its person's own message, written here, on a device of theirs or in a messaging app."""
    from agent_runtime.chat_turn import sent_by_a_person
    from agent_runtime.turn_run.authority_turn_facts import own_message

    return (own_message(turn_runner._ctx) is not None and sent_by_a_person()
            or chat.from_an_app and _sent_from_an_app(turn_runner._approval_owner))


def _latched_steers(turn_runner):
    """What a person added to a turn that ended before it had an agent: the authority still holds it, for that agent."""
    if (owner := turn_runner._approval_owner) is None:
        return []
    authority, session_id, generation = owner
    latched, texts = authority.pending_steers.get(session_id, (None, ()))
    return [str(text) for text, _voice in texts] if latched == generation else []


@contextmanager
def _keeping_unread_steers(agent, seen):
    """What a person added to a turn and nobody read is kept for the turn's facts (``upstream_doors.keep_unread_steers``)."""
    from agent_runtime.upstream_doors import keep_unread_steers

    with keep_unread_steers(agent, lambda texts: seen.update(unread_steers=texts)):
        yield


def _stopped_before_its_agent(turn_runner):
    """Whether a Stop of this turn waits for its agent: the authority keeps it and stops the agent as it is adopted."""
    if (owner := turn_runner._approval_owner) is None:
        return False
    authority, session_id, generation = owner
    return authority.pending_stops.get(session_id) == generation


def _say_what_it_waits_for(turn_runner, servers):
    """In the chat's own status event, as a compaction is; none ends it."""
    from persistence.core.errors import AuthorityRefusal

    with contextlib.suppress(AuthorityRefusal):  # its turn is over
        turn_runner._publish_execution("status.update", {
            "kind": "waiting_for_tools" if servers else "", "text": _waiting_words(servers)})


def _waiting_words(servers):
    names = [name if len(name) <= 40 else f"{name[:39]}…" for name in sorted(servers)]
    if not names:
        return ""
    if len(names) > 3:
        return f"Waiting for {len(names)} tool servers to start"
    named = " and ".join([*([", ".join(names[:-1])] if names[1:] else []), names[-1]])
    return f"Waiting for the tool server{'s' if names[1:] else ''} {named} to start"


def _leave_an_agent_built_with_other_tools(turn_runner, blocked, skip_memory):
    """A chat's kept agent was built without the tools blocked then, which upstream's cache key does not name: when the
    chat's permission has changed since, the turn builds another. So it does for one made ready under other settings, and
    when the agent's memory was switched on or off."""
    from agent_runtime.turn_run.ready_agent import settings_changed

    agent = _kept_agent(turn_runner)
    kept = getattr(agent, "_eternia_blocked", None)
    # MUTATION: drop this and test_a_narrower_choice_holds_every_turn's chat stays without its tools.
    # MUTATION: leave the memory out and test_a_chat_follows_its_agents_memory keeps notes and tool.
    if (kept is not None and (kept != frozenset(blocked) or agent._eternia_skip_memory != skip_memory)
            or settings_changed(agent, turn_runner.built_from)):
        turn_runner._runner._evict_cached_agent(turn_runner._ctx.session_key)


def _given(given, persona, instance, *, by_a_person, **turn):
    """What the turn's agent is told beside the message, in a chat on Talk only without what describes tools."""
    from agent_runtime.turn_context import given_to_turn
    from agent_runtime.turn_run import talk_only

    give = functools.partial(given_to_turn, given)
    if talk_only.only_talks_now(persona, turn["root"], by_a_person=by_a_person):
        return talk_only.given_to_talk(give, persona, instance, **turn)
    return give(persona, instance, **turn)


def _renew_a_prompt_made_otherwise(agent, skip_memory, guidance_off):
    """A chat keeps the system prompt it was begun with. One made with the agent's memory on is made again, once, when it
    is off, and the other way round; so is one that tells of tools the chat no longer has, or misses those it has again.
    A chat marks what its prompt was made without; one without a mark had it all."""
    from agent_runtime.upstream_doors import agent_session_store

    if getattr(agent, "_cached_system_prompt", None) or (store := agent_session_store(agent)) is None:
        return  # a kept agent's prompt is of its own setting: one of the other was not kept
    now = {_MEMORY_OFF: skip_memory or None, _GUIDANCE_OFF: guidance_off}
    if (chat := store.sessions.get(agent.session_id)) is None or all(
            ((chat.model_config or {}).get(mark) or None) == value for mark, value in now.items()):
        return
    if chat.system_prompt:
        store.sessions.request_prompt_refresh(agent.session_id)
        # Upstream puts the tools of the chat's turn before back on the agent first, and would tell of those.
        # MUTATION: keep them and test_a_running_chat_switched_to_talk's prompt lists the skills.
        store.sessions.update_tool_pin(agent.session_id, None)
    # MUTATION: leave the mark out and test_a_chat_follows_its_agents_memory's second turn has no notes, or a new prompt.
    store.sessions.patch_model_config(agent.session_id, now)


def _kept_agent(turn_runner):
    """The agent the gateway kept from this chat's turn before; None for none."""
    entry = turn_runner._runner._agent_cache.get(turn_runner._ctx.session_key)
    return entry[0] if isinstance(entry, tuple) else entry


def _history(ctx):
    """The chat's messages before this one, as the gateway loads them for the turn."""
    from gateway.session_api_turn import api_execution

    api = api_execution.get()
    return ctx.history if api is None or api["history"] is None else api["history"]


@contextmanager
def _lens_limits(run, record, request, refusal):
    """A Lens Episode's token budget and act gate, armed in this process around its turn, and what it spent left for
    its sender (``run_record.take_spent``). The arming is Lens's own, reached through the plugin's registration as the
    answerers are. Only Lens lends one, and a turn it cannot arm is refused."""
    if "lens" not in run:
        yield
        return
    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.vocabulary import LENS_CALLER
    from hermes_cli.plugin_rpc import plugin_rpc_handler
    from utils.files import atomic_write_text

    lends = getattr(plugin_rpc_handler("plugin.eternia-harness.submission.lend"), "__self__", None)
    # MUTATION: drop the requester test and test_only_lens_lends_a_lens_turn's device gets a monitor's reach.
    if lends is None or turn_requester() != LENS_CALLER:
        raise refusal("Lens's limits could not be put on this turn, so it was not run.")
    with lends.lens_turn(run["lens"], request.client_message_id) as budget:
        try:
            yield
        finally:
            atomic_write_text(record.with_suffix(".spent"), json.dumps(budget.summary()))


def _turn_account(store, session_id, run):
    """The account the turn's tools act for, as ``verified_turn_account`` answers it: the one its chat records, and
    only when whoever the admission proves started the turn may act for it. This computer may for any account's chat
    here; a paired device for the account its pairing bound; an Episode for its monitor's; anyone else for none."""
    from types import SimpleNamespace

    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.chat_history import verified_turn_account
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    requester = turn_requester()
    # MUTATION: answer for every requester and test_a_turns_tools_act's outsider reads the account's monitor.
    return verified_turn_account(store, session_id, SimpleNamespace(
        client_scope=requester.client_scope, _this_computer=requester is LOCAL_CONSOLE,
        _lens_monitor_id=run["lens"]["monitor_id"] if "lens" in run else None))


@contextmanager
def _author_scopes(turn_runner):
    """What the turn may do as whoever started it (:func:`_turn_requester`): its tools read the requester
    (``public_access`` holds a turn that is not yours), its shell carries the serve's token for them, and Eternia's
    app functions reach the connection that declared it answers them in this chat, by the turn's origin. The
    eternia-harness plugin's registration (``AuthorityAnswerers``, reached through its RPC handler) holds the last
    two; with the plugin off a persona turn is refused by the harness guard and a plain one has neither."""
    from agent_runtime.chat_turn import turn_authority_scope
    from agent_runtime.vocabulary import CALLER_UNKNOWN, LOCAL_CONSOLE

    owner = turn_runner._approval_owner
    requester = getattr(turn_runner, "made_ready_for", None) or _turn_requester(owner)
    sent = str((turn_runner._ctx.persist_user_display_metadata or {}).get("submission_id") or "")
    answerers = _answerers()
    if answerers is None:
        with turn_authority_scope(requester, "", sent):
            yield
        return
    # The Launcher's reach: anyone but the machine owner gets the narrower one.
    origin = "local" if requester is LOCAL_CONSOLE else "paired_device"
    chat = owner[1] if owner else turn_runner._ctx.session_id
    # A turn nobody with a standing here started gets a token too: it says which chat its shell is in, and no more.
    # MUTATION: lend it "paired_device" and the same test's outsider has a device's standing.
    stands_for = "nobody" if requester.kind == CALLER_UNKNOWN else origin
    with answerers.lent_turn_token(stands_for, chat) as token, turn_authority_scope(requester, token, sent), answerers.turn_link(chat, origin):
        yield


def _answerers():
    """The eternia-harness plugin's ``AuthorityAnswerers``; None with the plugin off."""
    from agent_runtime.app_functions import chat_answerers

    return chat_answerers()


@contextmanager
def _local_model(turn_runner, request, seen):
    """A turn on a saved local model holds it until it ends and runs on the server this machine's serve lends it. A
    model that is not loaded, or no serve, refuses the turn in words the chat shows; no other provider is tried. The
    server's address and key stay on the agent: the chat's row keeps the model it names."""
    from agent_runtime.turn_run.operator_turn_runtime import _local_engine_shipped

    if not _local_engine_shipped():
        yield
        return
    from agent_runtime.local_llm import (
        LocalLlamaError, local_llama_construction_kwargs, local_llama_turn_config, local_llama_turn_scope)
    from gateway.session_cli_turn import turn_selects_route

    with contextlib.ExitStack() as held:
        try:
            runtime = held.enter_context(local_llama_turn_scope(request, getattr(_answerers(), "lent_local_model", None)))
        except LocalLlamaError as exc:
            seen["notice"] = {"code": exc.reason, "title": str(exc), "text": str(exc)}
            raise
        if runtime is None or turn_selects_route(turn_runner):  # `/model --once`: this one turn runs its own pick
            yield
            return
        ctx, resolve_agent, sync = turn_runner._ctx, turn_runner._resolve_turn_agent, turn_runner._sync_session_after_run

        def on_the_lent_route(route, *args):
            built = local_llama_construction_kwargs(runtime)
            route.update(model=runtime["model"], service_tier=None, request_overrides=built["request_overrides"])
            route["runtime"].update({key: runtime[key] for key in LENT_ROUTE_KEYS},
                                    requested_provider=built["requested_provider"], max_tokens=built["max_tokens"],
                                    credential_pool=None, command=None, args=[])
            # Read for the agent's cache key: a model loaded again with another context gets a new agent.
            with _swapped(ctx, "user_config", local_llama_turn_config(copy.deepcopy(ctx.user_config or {}), runtime)):
                agent, reused = resolve_agent(route, *args)
            turn_runner._runner._apply_fallback_chain_to_agent(agent, None)
            agent._saved_local_model = (runtime["model"], runtime.get("display_name"), request.provider)
            return agent, reused

        def without_the_route(history):
            with _swapped(ctx.agent_holder[0], "model", ""):  # upstream records no route of an agent that names none
                return sync(history)

        with _swapped(turn_runner, "_resolve_turn_agent", on_the_lent_route), \
                _swapped(turn_runner, "_sync_session_after_run", without_the_route):
            yield


def _lends(turn_runner):
    """What Eternia lent the messages this turn answers (``SubmissionLends``, reached as the answerers are)."""
    from hermes_cli.plugin_rpc import plugin_rpc_handler

    lends = getattr(plugin_rpc_handler("plugin.eternia-harness.submission.lend"), "__self__", None)
    if lends is None:
        return contextlib.nullcontext(([], ""))
    owner, sent = turn_runner._approval_owner, turn_runner._ctx.persist_user_display_metadata or {}
    ids = sent.get("submission_ids") or [sent.get("submission_id")]
    return lends.turn(owner[1] if owner else turn_runner._ctx.session_id, [str(i) for i in ids if i])


def harness_guard_loaded() -> bool:
    """Whether the profile this runs in holds the eternia-harness plugin's tool guard."""

    from hermes_cli import plugins

    plugins.has_hook("pre_tool_call")  # discovers this home's plugins first
    return any(getattr(callback, "__name__", "") == "refuse_tool_call"
               and "eternia_harness" in str(getattr(callback, "__module__", ""))
               for callback in plugins.iter_hook_callbacks("pre_tool_call"))


def _refuse_without_the_harness_guard(refusal) -> None:
    """The eternia-harness plugin's ``refuse_tool_call`` must be a registered ``pre_tool_call`` callback of the
    profile this turn runs in: without it the tool block, the config-write, Lens, skill-write, generated-tree,
    build and spawn-pause guards would all be open."""

    if not harness_guard_loaded():
        raise refusal("The eternia-harness plugin's tool guard is not loaded in this profile, so its agent's "
                      "turn is refused. Turn the eternia-harness plugin back on.")


@contextmanager
def _swapped(owner, name, value):
    """``owner.name`` is ``value`` inside; the previous instance attribute (or none) after."""

    had, before = name in vars(owner), vars(owner).get(name)
    setattr(owner, name, value)
    try:
        yield
    finally:
        if had:
            setattr(owner, name, before)
        else:
            delattr(owner, name)


@contextmanager
def _run_folder(agent, session_key, workdir, chat_folder, *, lent):
    """The shell's folder in this chat: a lent run's own for the run, put back before it is saved. In any other turn
    the chat's starts where its agent works, and stays where the agent left it; one it never left moves with the
    agent, when its repo slot is assigned or changed later."""
    if workdir is None:
        yield
        return
    from gateway.session_policy import active_policy
    from tools.terminal_tool import clear_session_cwd, get_session_cwd, record_session_cwd

    before = get_session_cwd(session_key)
    if not lent:
        # The owner's, which nobody chose; the chat's own; the one its agent had the turn before.
        # MUTATION: leave out the last two and test_the_assigned_slot's chat stays in its own folder.
        if before in (None, getattr(active_policy(), "cwd", None), chat_folder,
                      getattr(agent, "_eternia_folder", None)):
            record_session_cwd(session_key, str(workdir))
        agent._eternia_folder = str(workdir)
        yield
        return
    record_session_cwd(session_key, str(workdir))
    try:
        yield
    finally:
        record_session_cwd(session_key, before) if before else clear_session_cwd(session_key)


def _slot_env(bindings, session_key):
    """The assigned repo slots' own environment and tool paths, for the commands of this turn."""
    from gateway.session_policy import active_policy
    from agent_runtime.workspaces import slot_env_scope
    from tools.terminal_tool import get_session_cwd

    # MUTATION: hand over no slots and test_the_assigned_slot_is_the_agents_folder's command misses the slot's variable.
    return slot_env_scope(bindings, get_session_cwd(session_key) or getattr(active_policy(), "cwd", None))


@contextmanager
def _slot_worktrees(ctx, workspace_id, request):
    """A worktree this turn cuts in a repo slot of its workspace is recorded there, with the turn (off this thread)."""
    from agent_runtime.vocabulary import safe_assignment_token
    from agent_runtime.workspaces import start_turn_observation

    sent = str((ctx.persist_user_display_metadata or {}).get("submission_id") or "")
    # MUTATION: observe no workspace and test_a_worktree_cut_in_a_turn has no row.
    seen = start_turn_observation(workspace_id, persona_instance_id=request.persona_instance_id,
                                  chat_id=request.root_chat_session_id, turn_id=safe_assignment_token(sent) or request.turn_id)
    try:
        yield
    finally:
        seen.finish()


def _policy_agent(turn, blocked, seen, guest=False, **kwargs):
    """The gateway's own agent arguments under the operator lane's construction policy."""
    from agent.auxiliary_unavailable import ProviderNotConfiguredError
    from agent_runtime.chat_tools import (
        OWN_TOOLS_REFUSED, AllToolsBut, brings_tools_of_its_own, hold_programs_with_own_tools)
    from agent_runtime.providers import unsent_reason
    from agent_runtime.turn_run.guest_turn import hold_to_a_guest
    from agent_runtime.turn_run.operator_agent_build import build_agent
    from agent_runtime.turn_run.operator_agent_build import refuse_an_unshipped_transport
    from agent_runtime.chat_turn import ProfileRunnerError

    if not kwargs.get("model"):  # a chat frozen with no model: never an empty id to the provider
        seen["notice"] = _MODEL_UNSET
        raise ProfileRunnerError(_MODEL_UNSET["text"])
    request = turn.request
    kwargs.update(skip_context_files=request.skip_context_files, skip_memory=request.skip_memory,
                  load_soul_identity=False, blocked_tool_names=blocked, max_iterations=request.max_iterations,
                  cache_scope_id=request.cache_scope_id)
    if isinstance(blocked, AllToolsBut):  # a guest's or a read-only turn: the look back after it writes memory and skills
        # One that may keep notes looks back for them alone: the turn's block holds the look back too.
        kwargs["skip_background_review"] = "memory" in blocked
    if turn.toolsets is not None:  # nothing between the seam and here may widen the scope
        kwargs["enabled_toolsets"] = [t for t in kwargs.get("enabled_toolsets") or () if t in turn.toolsets]
    if request.chat_lane_defer_tools:
        kwargs["chat_lane_defer_tools"] = list(request.chat_lane_defer_tools)
    try:
        agent = build_agent(turn.runner._agent_factory, **kwargs)
    except ProviderNotConfiguredError as lacking:  # OpenRouter's missing key shows here alone, its fallbacks tried
        # MUTATION: raise it as it is and test_a_provider_that_cannot_be_used's OpenRouter only says something went wrong.
        if (unsent := unsent_reason(lacking, kwargs.get("provider"))) is not None:
            _refuse(seen, *unsent)
        raise
    refuse_an_unshipped_transport(agent)
    # MUTATION: leave it out and test_a_read_only_chat_is_not_answered_by_a_program_with_its_own_tools says less.
    if isinstance(blocked, AllToolsBut):
        if brings_tools_of_its_own(agent):
            _refuse(seen, "model_has_own_tools", OWN_TOOLS_REFUSED)
        hold_programs_with_own_tools()  # a fallback model's, a side task's
    if guest:
        hold_to_a_guest(agent, request, ProfileRunnerError)
    agent._eternia_blocked, agent._eternia_skip_memory = frozenset(blocked), request.skip_memory
    return agent


def _heard(turn, agent):
    """The policy's callbacks (time check, live-turn registry, a patch's diff) beside the gateway's own on each event."""
    own = {}
    for name in ("tool_start_callback", "tool_complete_callback"):
        mine, theirs = turn.turn_state.get(name), getattr(agent, name, None)
        if mine is None:
            continue
        own[name] = theirs

        def both(*args, _mine=mine, _theirs=theirs, **kwargs):
            _mine(*args, **kwargs)
            return _theirs(*args, **kwargs) if callable(_theirs) else None

        setattr(agent, name, both)
    if turn.request.clarify_callback is not None:  # an unattended turn's non-blocking capture
        own["clarify_callback"], agent.clarify_callback = agent.clarify_callback, turn.request.clarify_callback
    return own


@contextmanager
def _door(turn, agent, ctx):
    """This turn's ``agent.run_conversation``: the policy's converse around the gateway's own call, then the
    post-run budgets."""
    from agent_runtime.turn_context import (
        carry_turn_note, drop_turn_note, notices_of_this_turn, refresh_changed_instructions)
    from agent_runtime.turn_run.authority_turn_facts import answered_with, own_words
    from agent_runtime.turn_run.operator_turn_agent import bind_turn_rules
    from agent_runtime.turn_run.operator_turn_agent import bind_chat_root
    from agent_runtime.turn_run.operator_turn_conversation import converse_under_wall, converse_unbounded
    from agent_runtime.turn_run.operator_turn_policy import prepare_persona_skill_prompt
    from agent_runtime.turn_run.profile_runner.budget import _enforce_result_budgets
    from agent_runtime.turn_run.profile_runner.mcp_lane import _steer_mcp_admission_notice
    from agent_runtime.turn_run.submission_lends import LendUnread
    from agent_runtime.chat_media import split_attached_block
    from agent_runtime.skills import walk_pointed_folders
    from agent_runtime.vocabulary import positive_float
    from gateway.session_bot_outcome import owner_stopped

    original, request = agent.run_conversation, turn.request
    gateway: dict = {}

    @functools.wraps(original)
    def run_conversation(user_message=None, **kwargs):
        if gateway.get("inside"):  # the policy's own call: the gateway's arguments plus the persona's system message
            return original(gateway["message"], **{**gateway["kwargs"], "system_message": request.system_message})
        # An attached file's text goes the same way as the tail below: a row would hand it to every search and reader.
        # MUTATION: keep it in the message and test_submission_lends' attached file is in the store.
        user_message, block = _without_attached_text(user_message, split_attached_block)
        if kwargs.get("persist_user_message") is not None:
            kwargs["persist_user_message"] = _without_attached_text(kwargs["persist_user_message"], split_attached_block)[0]
        words = own_words(ctx, user_message if kwargs.get("persist_user_message") is None else kwargs["persist_user_message"])
        if words is not None:  # MUTATION: store it bare and test_a_result_beside_the_persons_message shows them the notice.
            kwargs["persist_user_display_metadata"] = {**kwargs["persist_user_display_metadata"], "display_text": words}
        user_message, alone = carry_turn_note(agent, user_message, turn.note, kwargs)
        added = "\n\n".join(text for text in (block, turn.tail.strip(), alone) if text)
        gateway.update(message=user_message, kwargs=kwargs, inside=True)
        counted = getattr(agent, "session_total_tokens", 0) or 0
        callbacks = {}
        try:
            turn.agent = agent
            if turn.live is not None:  # its tools, its stop and its plan are found by the agent
                turn.live.agent = agent
            # The policy's per-turn tail (a schedule's skills, what Eternia lent): in the turn's requests, never stored.
            agent._turn_added_text, agent._turn_added_text_sent = added, False
            bind_turn_rules(turn, agent)
            bind_chat_root(turn)
            if request.scoped_skill_index:
                prepare_persona_skill_prompt(agent, system_message=request.system_message,
                                             conversation_history=kwargs.get("conversation_history"))
            refresh_changed_instructions(agent, request.system_message)
            # MUTATION: leave it out and test_a_chat_follows_its_agents_memory still sends its notes with memory off.
            # MUTATION: hand over None and test_a_running_chat_switched_to_talk's prompt still tells of skills.
            _renew_a_prompt_made_otherwise(agent, request.skip_memory, turn.guidance_off)
            # MUTATION: run them without it and test_a_notice_ends_with_its_turn's "hello" is two paid turns and more.
            with notices_of_this_turn(agent):
                _steer_mcp_admission_notice(agent, request, turn.admission_outcome)
                callbacks = _heard(turn, agent)
                wall = positive_float(request.max_wall_seconds)
                raw = (converse_unbounded(turn) if wall is None else converse_under_wall(turn, wall))
            turn.answered, turn.cut_off = answered_with(agent, raw), owner_stopped(raw)
            if added and raw.get("api_calls") and not agent._turn_added_text_sent:
                raise LendUnread("What was added to this message did not reach the model.")
            # A kept agent's count is the whole chat's; the limit is one turn's.
            # MUTATION: leave it whole and test_the_token_limit_is_one_turns_not_the_whole_chats fails its third turn.
            spent = {"total_tokens": raw["total_tokens"] - counted} if raw.get("total_tokens") else {}
            _enforce_result_budgets({**raw, **spent}, request, ledger=turn.ledger)
            return raw
        finally:
            for name, own in callbacks.items():
                setattr(agent, name, own)
            agent._turn_added_text = ""
            drop_turn_note(agent, turn.note)
            gateway["inside"] = False
            walk_pointed_folders()

    with _swapped(agent, "run_conversation", run_conversation):
        yield


def _without_attached_text(message, split):
    """``(message, the text upstream attached under it)``, for a string or a message with pictures (its first part)."""

    if isinstance(message, str):
        return split(message)
    if isinstance(message, list) and message and isinstance(message[0], dict) and isinstance(message[0].get("text"), str):
        kept, block = split(message[0]["text"])
        return [{**message[0], "text": kept}, *message[1:]], block
    return message, ""


def _run_record(submission_id, refusal):
    """What the sender (timing engine, Eternia) lent this ONE run, written before its submit, and its path.
    A lent run whose record is missing is refused: it would otherwise run in the wrong folder."""
    from agent_runtime.chat_turn import SUBMISSION_KINDS

    lent = tuple(prefix for prefix, kind in SUBMISSION_KINDS.items() if kind.lent)
    from agent_runtime.install_roots import path_here
    from agent_runtime.turn_requests import run_record_path

    path = run_record_path(str(submission_id or ""))
    if not path.is_file():
        if not str(submission_id or "").startswith(lent):
            return {}, None
        raise refusal(f"The run {submission_id} lent no record of its folder and limits, so it is refused.")
    record = json.loads(path.read_text(encoding="utf-8"))
    return {**record, "workdir": path_here(record["workdir"])} if record.get("workdir") else record, path


def _shown_origin(ctx, root, account):
    """Where what the turn makes in Eternia belongs: under the reply to this message, for the account its tools act
    for; None without one. The message is named by its submission id, which its viewers know it by."""
    from agent_runtime.agents import install_id
    from agent_runtime.chat_turn import operator_origin
    from agent_runtime.vocabulary import safe_assignment_token

    sent = str((ctx.persist_user_display_metadata or {}).get("submission_id") or "")
    # MUTATION: answer None and test_what_an_app_function_is_told's widget has no place under its reply.
    return operator_origin(install_id(), account[0], root, safe_assignment_token(sent), sent) if account else None


def _policy_from_persona(ctx, run, root, instance_id, account, given):
    """``(runner, request, invocation)`` for the persona whose profile this turn runs in, composed by its chat lane,
    with what a lent run lent it."""
    from hermes_constants import get_hermes_home, get_process_hermes_home

    from agent_runtime.providers import shared_homes
    from agent_runtime.turn_run.persona_runtime import profile_persona_request
    from agent_runtime.turn_run.authority_turn_facts import own_message
    from agent_runtime.runtime_config import load_agent_runtime_config

    sid, model = ctx.session_id, (ctx.user_config or {}).get("model")
    model = model if isinstance(model, dict) else {"default": model}
    if not model.get("default"):  # the install's default, as every chat lane falls to it
        shared = shared_homes(get_hermes_home())
        home = (shared.model or shared.homes[0].path) if shared else get_process_hermes_home()
        install = load_agent_runtime_config(home / "config.yaml")
        model = {"provider": install.default_provider, "default": install.default_model}
    runner, request, invocation = profile_persona_request(
        get_hermes_home(), ctx.message, default_provider=model.get("provider"), default_model=model.get("default"),
        session_id=sid, permission_session_id=root, root_chat_session_id=root, client_message_id=str(ctx.inbound_message_id or ""),
        turn_id=str(ctx.inbound_message_id or ""), persona_instance_id=instance_id, turn_account=account,
        by_a_person=own_message(ctx) is not None,
        operator_origin=_shown_origin(ctx, root, account),
        given=lambda persona, instance: given(
            persona, instance, max_seconds=run.get("max_wall_seconds") or persona.max_wall_seconds),
        max_wall_seconds=run.get("max_wall_seconds"), preloaded_skill_prompt=run.get("skill_prompt"))
    request.requested_by_session = run.get("lead")  # its approvals follow the chat that sent it (owner 2026-11-22)
    if not run.get("unattended"):
        request.clarify_callback = None  # the authority's own clarify round trip
    return runner, request, invocation
