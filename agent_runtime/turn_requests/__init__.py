"""Asks the session owner for a turn and says how it stands, for whoever is not the person at the chat.

The door of the fork feature ``turn-requests``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``authority_client``: The fork's one client of upstream's session authority for a sender that is not a person
  (Work, schedules, Lens): submit, receipt, resolve an unknown turn; in-process or upstream's own client.
- ``chat_busy``: Whether a chat may have a turn in it: what a change to the chat asks first.
- ``chat_verb_names``: The chat-turn verbs' method names and the refusal a chat-turn request raises, spelled once.
- ``clarify_waiting``: Whether a chat's open question still waits for the operator (MC-A-QUESTION-THE-CHAT-MOVED-PAST-
  STILL-WAITS-FOR-YOUR-ANSWER).
- ``left_in_background``: What a chat said later about work a turn left in the background, for a sender that waits
  outside the chat.
- ``owner_calls``: One tool call of a turn the session owner runs, asked by the serve: what it shows, its Stop and
  "Send to background".
- ``run_record``: What a sender lends one run on the session authority (folder, skills, wall): written before its
  submit, taken back when the run will not read it.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "background_answers": "agent_runtime.turn_requests.left_in_background",
    "background_call_rpc": "agent_runtime.turn_requests.owner_calls",
    "chat_may_be_busy": "agent_runtime.turn_requests.chat_busy",
    "ChatTurnInvalid": "agent_runtime.turn_requests.chat_verb_names",
    "CLARIFY_TOKEN_FOREIGN": "agent_runtime.turn_requests.chat_verb_names",
    "drop_run": "agent_runtime.turn_requests.run_record",
    "lead_of": "agent_runtime.turn_requests.run_record",
    "lent_runs": "agent_runtime.turn_requests.run_record",
    "lent_skills_prompt": "agent_runtime.turn_requests.run_record",
    "LentRun": "agent_runtime.turn_requests.run_record",
    "MAX_CLARIFY_TOKEN_LENGTH": "agent_runtime.turn_requests.chat_verb_names",
    "MAX_TURN_REQUEST_ID_LENGTH": "agent_runtime.turn_requests.chat_verb_names",
    "messaging_sends": "agent_runtime.turn_requests.run_record",
    "note_run": "agent_runtime.turn_requests.run_record",
    "ORIGIN_ARG": "agent_runtime.turn_requests.chat_verb_names",
    "PEER_CHAT_CANCEL_METHOD": "agent_runtime.turn_requests.chat_verb_names",
    "PEER_CHAT_EXECUTE_METHOD": "agent_runtime.turn_requests.chat_verb_names",
    "promises_an_answer": "agent_runtime.turn_requests.left_in_background",
    "relay_chain_of": "agent_runtime.turn_requests.run_record",
    "reply_text": "agent_runtime.turn_requests.left_in_background",
    "rows_of_the_turn": "agent_runtime.turn_requests.left_in_background",
    "run_arrived": "agent_runtime.turn_requests.run_record",
    "run_record_path": "agent_runtime.turn_requests.run_record",
    "running_turns_rpc": "agent_runtime.turn_requests.owner_calls",
    "SCHEDULE_ORIGIN_KEY": "agent_runtime.turn_requests.chat_verb_names",
    "scheduled_sends": "agent_runtime.turn_requests.run_record",
    "sent_runs": "agent_runtime.turn_requests.run_record",
    "settle_lent_runs": "agent_runtime.turn_requests.run_record",
    "started_in_background": "agent_runtime.turn_requests.left_in_background",
    "STATE_QUEUED": "agent_runtime.turn_requests.chat_verb_names",
    "STATE_RUNNING": "agent_runtime.turn_requests.chat_verb_names",
    "stop_call_rpc": "agent_runtime.turn_requests.owner_calls",
    "stop_run": "agent_runtime.turn_requests.run_record",
    "submit_lent_run": "agent_runtime.turn_requests.run_record",
    "take_spent": "agent_runtime.turn_requests.run_record",
    "AuthorityClient": "agent_runtime.turn_requests.authority_client",
    "open_clarify_tickets": "agent_runtime.turn_requests.clarify_waiting",
    "submit_alone": "agent_runtime.turn_requests.authority_client",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
