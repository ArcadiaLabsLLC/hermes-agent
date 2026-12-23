"""The turn itself: accepts a message, runs the turn once, queues sends while a chat is busy, steers, stops and
budgets it, and pushes when it settles. Its modules:

- ``authority_client``: The fork's one client of upstream's session authority for a sender that is not a person
  (Work, schedules, Lens): submit, receipt, resolve an unknown turn; in-process or upstream's own client.
- ``admission_sender``: who an admission on the session owner proves sent it.
- ``chat_goal``: The goal door — upstream's ``GoalManager`` on a persona chat root (dispatcher plan §5, stage B3).
- ``chat_text``: Redacts a reply's full text before it is spoken or saved as a persona chat message.
- ``chat_turn_redo``: Redo a delivered reply on another model, once, without moving the chat's model (RT-CHAT-TURN-
  MODEL-AND-REDO).
- ``relay_policy``: The relay policy for agent-to-agent chat orchestration: depth, cycle and budget, and the markers a
  relayed or delivered row carries.
- ``clarify_waiting``: Whether a chat's open question still waits for the operator (MC-A-QUESTION-THE-CHAT-MOVED-PAST-
  STILL-WAITS-FOR-YOUR-ANSWER).
- ``live_turns``: Live chat turns in THIS process: who is executing, what tool call is in flight, and the turn's
  interrupt seam.
- ``mission_chat_outcome``: the words a refused chat request answers with (``execution_state``, ``error_kind``).
- ``mission_chat_workdir``: Repo grounding for a mission-chat turn — which directory the turn runs in.
- ``mission_chat_workdir_words``: The words a mission-chat workdir receipt speaks: its rungs, its refusal reasons, its
  issue code.
- ``operator_message``: Admission for operator-authored text, shared by RPC, CLI and steer.
- ``run_errors``: a run's failures: profile admission, native execution and a spent run budget.
- ``run_context``: The run's context-local process facts: what a turn used to publish through ``os.environ``.
- ``standing_answers``: What a person's answer to an approval covers beyond the one call: their own chat, until its mode is set again.
- ``turn_attendance``: Whether a person is reading the Mission Control chat turn that is running (RT-MC-TURN-READS-
  UNATTENDED).
- ``turn_budget``: Wall-clock turn budget — one authority for a mission-chat turn's time window.
- ``turn_pipeline/``: The turn's admit, run and settle pipeline: one mission-chat message from its front door to its
  settled reply (moved from the harness CLI).
- ``voice_call_rules``: Hermes's voice-call rules for a client that owns its own microphone (RT-FU-ETERNIAS-AGENT-
  CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES).

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
