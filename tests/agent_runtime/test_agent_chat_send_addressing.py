"""``agent_chat_send`` checks a local target BEFORE accepting the send (``agent_runtime/running_work/dispatch/agent_chat/addressing.py``).

RT-AGENT-CHAT-SEND-DISPLAY-NAME-ACCEPTED (found live 2026-11-06, Eternia w1106b-live-a): a display name
("QA Agent A") passed, dispatched, and only the background delivery refused ``unknown persona QA_Agent_A``.
"""

import pytest

from tests.agent_runtime.asking_agent import asker, recorded_owner, teammates  # noqa: F401  (fixtures)
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy

pytestmark = pytest.mark.usefixtures("teammates")

#: The placed instances in reach. Reading the roster no longer mints the hidden copies, and a bare
#: persona is no longer sent to one (RT-A-SEND-TO-AN-AGENT-WITH-NO-INSTANCE-IN-REACH-IS-PLACED-OR-REFUSED).
QA = "personainst_qa_agent_2"
DEV = "personainst_dev_agent_2"


def _went_to(asker):  # noqa: F811
    return [request["agent"] for request in asker.requests()]


def test_a_display_name_is_resolved_to_its_instance_handle(asker):  # noqa: F811
    """Killing mutation: ``local_target`` returns None without resolving -> the handler gets "QA Agent"."""

    data = asker.send("  qa   AGENT ")
    assert data["ok"] is True
    assert _went_to(asker) == [QA]


def test_an_unknown_name_is_refused_now_listing_the_addressable_handles(asker):  # noqa: F811
    """Killing mutation: drop the refusal (return ``persona_id, None``) -> it is sent."""

    data = asker.send("QA Agent A")
    # A bare name not found here is ``not_here`` (owner 2026-12-04): it never falls through to a paired machine.
    assert (data["ok"], data["error_kind"]) == (False, "not_here")
    handles = [row["handle"] for row in data["addressable"]]
    assert QA in handles and QA in data["error"]
    assert asker.sent_nothing()


def test_a_persona_id_and_an_instance_handle_pass_as_given(asker):  # noqa: F811
    assert asker.send("dev")["ok"] is True
    assert asker.send(DEV)["ok"] is True
    assert _went_to(asker) == [DEV, DEV]


def test_an_invented_profile_handle_is_refused_now_not_in_the_background(asker):  # noqa: F811
    """RT-AGENT-CHAT-SEND-ACCEPTS-AN-AGENT-WITH-NO-PROFILE (seen live 2026-11-15): Base's send to the
    invented ``personainst_profile_charsheet`` answered ``dispatched: true`` and failed later "Hermes
    profile 'charsheet' does not exist". Killing mutation: ``_unreachable_handle`` returns None -> the
    send goes out."""

    for target in ("personainst_profile_charsheet", "@personainst_profile_charsheet"):  # the second, seen live
        data = asker.send(target)
        assert (data["ok"], data["error_kind"]) == (False, "unsupported_persona"), target
        assert "'profile_charsheet' no longer exists" in data["error"]
        assert QA in [row["handle"] for row in data["addressable"]]
    assert asker.sent_nothing()


def test_a_stored_profile_backed_instance_whose_profile_is_gone_is_refused(asker, monkeypatch):  # noqa: F811
    """The roster's own rule (``roster_reach.unreachable_reason``), asked at admission."""
    from agent_runtime.agents import roster_reach
    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.agents import PersonaInstanceStore

    _ensure_hidden_copies(PersonaInstanceStore(), list(ensure_persisted_personas(load_agent_runtime_config())))
    monkeypatch.setattr(roster_reach, "unreachable_reason", lambda instance, profiles: "profile_missing")
    data = asker.send("personainst_dev")
    assert (data["ok"], data["error_kind"]) == (False, "unsupported_persona")
    assert "does not exist" in data["error"]
    assert asker.sent_nothing()


def test_a_profile_channel_whose_agent_is_gone_shows_as_missing_its_agent(asker):  # noqa: F811
    """A ``profile_ghost`` channel whose persona record is gone, though profile home ``ghost`` exists, is
    hidden from the roster, refused as a target ``persona_not_found`` and its send refused: its profile is
    its persona's, never read off its id. Killing mutation: ``unreachable_reason`` reads the profile from
    the persona id's prefix when the persona is absent -> the ghost is offered, resolved and sent to."""
    from agent_runtime.agents import ExactInstances, PersonaInstanceStore, offered_persona_instances
    from agent_runtime.install_roots import roots
    from agent_runtime.vocabulary import PersonaInstance
    from hermes_cli.profiles import get_profile_dir

    home = get_profile_dir("ghost")
    home.mkdir(parents=True, exist_ok=True)
    (home / "profile.yaml").write_text("{}\n", encoding="utf-8")
    ghost = "personainst_profile_ghost"
    PersonaInstanceStore().write(PersonaInstance(
        id=ghost, persona_id="profile_ghost", role="profile", display_name="Ghost",
        runtime_root=str(roots.store_root())))

    assert ghost not in [row.id for row in offered_persona_instances()]
    with pytest.raises(Exception) as refused:  # targets.TargetRefused
        ExactInstances().resolve(ghost)
    assert refused.value.reason == "persona_not_found"
    data = asker.send(ghost)
    assert (data["ok"], "'profile_ghost' no longer exists" in data["error"]) == (False, True)
    assert asker.sent_nothing()


def test_an_invented_handle_is_refused_when_the_sender_has_no_teammates(asker, monkeypatch):  # noqa: F811
    """Seen live 2026-11-15 (w1115e-h4): Base, alone on its roster, still had its send to
    ``personainst_profile_charsheet`` accepted — an empty roster deferred the handle to the handler.
    Killing mutation: defer a handle again when the roster is empty -> it is sent."""
    from agent_runtime.running_work import addressing

    real = addressing._addressable
    monkeypatch.setattr(addressing, "_addressable", lambda session: (*real(session)[:2], []))
    data = asker.send("personainst_profile_charsheet")
    assert (data["ok"], data["error_kind"]) == (False, "unsupported_persona")
    assert "none are addressable" in data["error"]
    assert asker.sent_nothing()


def test_an_at_handle_is_judged_and_sent_on_clean_by_addressing(asker):  # noqa: F811
    """Review w1118a.64 D9: addressing judges the "@…" handle and forwards the value it judged, with
    no strip of its own: Running now showed the raw handle of a request that named "@personainst_…" instead of
    the agent's name (MC-RUNNING-NOW-AN-AGENT-REQUEST-NAMES-ITS-TARGET-BY-A-RAW-HANDLE). Killing mutation: ``resolve_send_target`` returns ``persona_id`` for a reachable
    handle -> it answers "@personainst_dev_agent_2", red."""

    from agent_runtime.running_work import resolve_send_target

    assert resolve_send_target("@" + DEV) == (DEV, None)
    assert asker.send("@" + DEV)["ok"] is True
    assert _went_to(asker) == [DEV]


def test_an_at_handle_opens_that_agents_thread():
    """RT-FU-AN-AGENTS-THREAD-READ-OF-AN-AT-HANDLE-MISSES-THAT-AGENTS-THREAD (read in code 2026-11-20): the
    thread read judged "@personainst_…" a handle but forwarded the raw spelling as the instance id.
    Killing mutation: in ``threads.resolve_chat_lane_target`` forward ``target`` when it is a handle ->
    the lane's instance is "@personainst_dev", red."""

    from agent_runtime.running_work import resolve_chat_lane_target

    clean, refusal = resolve_chat_lane_target("personainst_dev")
    target, refusal_at = resolve_chat_lane_target("@personainst_dev")

    assert refusal is None and refusal_at is None
    assert target.instance_id == "personainst_dev"
    assert (target.handle, target.default_session) == (clean.handle, clean.default_session)


def test_a_send_to_the_sender_itself_is_refused_now(asker):  # noqa: F811
    """RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-GOES-BACK-TO-THE-SENDER-AND-A-REFUSED-SEND-SAYS-OK (seen live
    2026-11-21, dispatch-c58c34703868): Base's send to ``@personainst_base`` answered
    ``ok: true, dispatched: true`` and the background turn refused it ``relay_cycle``. Admission asks the
    turn's own resolver, so it is refused in the sending turn and never queued. Killing mutation:
    ``Send.local_target`` returns None instead of ``admit_send(...)`` -> the send goes on, red."""

    with asker.in_a_turn():
        data = asker.send("@" + asker.agent)
    assert (data["ok"], data["error_kind"]) == (False, "relay_cycle")
    assert asker.agent in data["error"] and data["relay_chain"] == [asker.agent]
    assert asker.sent_nothing()


def test_a_bare_persona_that_resolves_onto_the_sender_is_refused_now(asker):  # noqa: F811
    """The cycle the bare key hides: ``dev`` names no instance, the turn's resolver lands it on dev's
    one placement in reach, whose request the sender is answering. Admission runs the turn's instance resolution
    and ``bind_turn_instance``, not just the persona-keyed check. Killing mutation: drop the
    ``bind_turn`` step in ``chat_turn_target.admit_turn_target`` -> admitted, red."""

    with asker.in_a_turn(DEV):
        data = asker.send("dev")
    assert (data["ok"], data["error_kind"]) == (False, "relay_cycle")
    assert data["persona_instance_id"] == DEV
    assert asker.sent_nothing()


def test_admission_and_the_turn_refuse_with_the_same_words():
    """One resolver: the refusal admission returns is the turn handler's own payload, for the cycle
    only the instance resolution finds (a bare ``dev`` landing on the speaking ``DEV`` placement).
    Killing mutation: ``admit_turn_target`` rewords ``bind_turn``'s refusal (a second judge's words)
    -> the texts part, red."""

    from types import SimpleNamespace

    from agent_runtime.chat_turn import TurnRequest, run_mission_chat_turn, run_turn_target

    fields = dict(persona_id="dev", persona_instance_id=None, session_id=None,
                  clarify_token=None, requested_by_session=None, relay_chain=[DEV])
    admitted = run_turn_target(SimpleNamespace(**fields))
    turn_args = SimpleNamespace(
        **fields, message="hi", new_session=None, task_id=None, goal_id=None, title=None, provider=None,
        model=None, use_agent_default=False, surface_prompt="", intent_hint="chat",
        requested_by="agent-chat-relay", client_message_id="agent-relay-parity", stream=False,
        max_seconds=60.0, json=True, relay_deadline_epoch=None,
    )
    exit_code, turn = run_mission_chat_turn(turn_args, request=TurnRequest.unserved())
    assert exit_code == 2 and admitted["ok"] is False and turn["persona_instance_id"] == DEV
    assert (admitted["error_kind"], admitted["error"]) == (turn["error_kind"], turn["error"])


def _ensure_hidden_copies(store, personas, **_):
    from agent_runtime.agents import is_independent_agent_persona, is_runtime_persona

    for persona in personas:
        if is_runtime_persona(persona) and not is_independent_agent_persona(persona):
            mint_hidden_copy(persona, store=store)
    return store.list_all()
