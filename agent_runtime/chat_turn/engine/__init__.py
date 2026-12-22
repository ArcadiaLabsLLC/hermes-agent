"""The turn itself: accepts a message, runs the turn once, queues sends while a chat is busy, steers, stops and
budgets it, and pushes when it settles. Its modules:

- ``chat_actor_construction_spans``: The construction ledger: this process's chat-actor construction spans, read
  against a turn's window.
- ``first_turn_warmup``: Pay a chat actor's first-turn-only costs on the prewarm thread.
- ``idle_turn_keeper``: h-idle-turn: the first turn after an idle pause reads warm memos and rides a warm socket
  (2026-10-07).
- ``owner_calls``: One tool call of a turn the session owner runs, asked by the serve: what it shows, its Stop and
  "Send to background".
- ``persona_prewarm_hook``: The persona prewarm a send asks for, installed by the serve at start-up so the engine
  never imports the warmup.
- ``prewarmed_system_prompt``: The system prompt a chat-actor prewarm builds, and the first turn that adopts it.
- ``agent_commit_attribution``: Name the agent and turn on every commit a persona turn makes (RT-AGENT-COMMIT-
  ATTRIBUTION).
- ``authority_client``: The fork's one client of upstream's session authority for a sender that is not a person
  (Work, schedules, Lens): submit, receipt, resolve an unknown turn; in-process or upstream's own client.
- ``authority_given``: What an agent is given beside the message on upstream's session authority: its instructions,
  folder, skills and Runtime Situation, composed by the one turn-context builder.
- ``authority_policy``: The fork's turn policy around a persona's turn on upstream's session authority, entered by
  the one seam in ``TurnRunner.run_sync``; refuses whatever it cannot govern.
- ``authority_text``: A chat message on the session authority is words for the model, never a gateway command.
- ``side_runs``: Refuses a run upstream starts beside an agent's chat, which none of the agent's rules would hold.
- ``admission_sender``: who an admission on the session owner proves sent it.
- ``authority_turn_facts``: The one facts line a turn on the session authority leaves (run budget, checkpoint,
  sender, notices), sent live as ``turn.facts`` and read back by the ``turn_facts`` RPC.
- ``owner_suggestions``: Holds the session owner's own next-message suggestion after a turn to Eternia's setting, and
  answers one a person asks for.
- ``left_in_background``: What a chat said later about work a turn left in the background, for a sender that waits
  outside the chat.
- ``background_completion``: Background-process completion policy the eternia-harness plugin applies at spawn.
- ``chat_frame_emitter``: Writes the protocol-v2 frames a chat turn streams: the one frame writer, turn start and
  end, the pre-trace ack and the progress dispatch, composed from the three parts below.
- ``chat_frame_side_frames``: A chat turn's presentation-only side frames: reasoning summaries, context compaction and
  provider retry waits.
- ``chat_frame_text``: A chat turn's reply text: the segment start, delta and end frames and the spoken sentences.
- ``chat_frame_tools``: A chat turn's tool elements: the started and finished tool frames and the pairing of a finish
  with its start.
- ``chat_goal``: The goal door — upstream's ``GoalManager`` on a persona chat root (dispatcher plan §5, stage B3).
- ``chat_observation_policy``: Hermes-owned guidance for observing admitted work and retrying a busy root.
- ``chat_root_send_queue``: Operator sends accepted while their chat root was busy, run in arrival order.
- ``chat_root_send_runner``: The serve's queued-send runner: run each idle root's waiting send, record its settle.
- ``send_runner_wake``: The queued-send runner's wake, rung when a send is queued or a root is freed.
- ``queue_turn``: One agent turn queued on its chat root: the one start of a row, a scheduled prompt and a messaging
  inbound.
- ``chat_sends``: The three chat sends (message, steer, peer chat) as checked, typed values the turn takes instead of
  raw params.
- ``chat_text``: Redacts a reply's full text before it is spoken or saved as a persona chat message.
- ``chat_verb_names``: The chat-turn verbs' method names and the refusal a chat-turn request raises, spelled once.
- ``chat_turn``: The chat-turn SERVICE behind ``runtime.chat.message`` / ``runtime.chat.steer``.
- ``chat_turn_presence``: A chat turn publishes its own START and END on the stream lane.
- ``chat_turn_redo``: Redo a delivered reply on another model, once, without moving the chat's model (RT-CHAT-TURN-
  MODEL-AND-REDO).
- ``chat_turn_reservations``: ACCEPT-side exactly-once for the REMOTE chat-turn methods (gateway Stage 3).
- ``chat_turn_settles``: A turn's outcome, read from its terminal payload: refusal class, ``fix_hint``, summary and row ids.
- ``chat_turn_target``: Which persona and instance a send reaches, and whether its relay chain, its target and a
  retired placement let it: asked before any send is accepted, on either engine.
- ``clarify_waiting``: Whether a chat's open question still waits for the operator (MC-A-QUESTION-THE-CHAT-MOVED-PAST-
  STILL-WAITS-FOR-YOUR-ANSWER).
- ``first_send_start``: The first send's start: ``runtime.chat.message`` with ``start`` reuses or places ONE
  instance, once.
- ``gateway/``: The turn engine's native-gateway modules, out of upstream's ``tui_gateway/``.
- ``local_compression``: Compressing a chat on a saved local model outside its turn (the gateway's pass before a turn,
  ``/compress``), on the model borrowed from the serve.
- ``chat_busy``: Whether a chat may have a turn in it: what a change to the chat asks first.
- ``lost_automation``: An automated message lost with its chat's owner ends without asking a person, wherever an owner
  starts.
- ``live_turns``: Live chat turns in THIS process: who is executing, what tool call is in flight, and the turn's
  interrupt seam.
- ``message_admission``: Check a named chat for an earlier send before accepting a message without a receipt.
- ``mission_chat_actor_reuse_key``: The resident actor's reuse key: one turn's identity inputs composed once, then
  folded into one digest.
- ``mission_chat_clarify``: Non-blocking ``clarify`` bridge for the Mission Control operator/relay lane.
- ``mission_chat_door``: The runtime's door onto the CLI's mission-chat turn (program ruling Q10).
- ``mission_chat_slots``: The handlers the CLI binds onto the mission-chat door (the instance-create verb, the turn's
  context resolvers), one table per process.
- ``mission_chat_finalization``: A mission-chat turn's bookkeeping after its reply: deferred past the chat-root
  lease, and warned on, never silent.
- ``mission_chat_outcome``: Mission-chat turn OUTCOME vocabulary — ``execution_state`` / ``error_kind``.
- ``peer_turn_cancel``: stopping a turn a paired install asked this one to run, by the turn request id the serve
  derives from its dispatch id.
- ``mission_chat_persona``: Which persona a mission-chat target names — the runtime's own resolver.
- ``mission_chat_phase_hooks``: The phase marks' process-wide hooks: the ``request_sent`` listeners and the trace
  payloads that carry a mark.
- ``mission_chat_phase_vocabulary``: The ``phases`` block's closed vocabulary: its keys, their bounds and the read-side
  sanitizer.
- ``mission_chat_phases``: Per-turn phase spans for one Mission Control chat turn (turn record v3).
- ``mission_chat_prompts``: The Mission Control chat lane's system-prompt text.
- ``mission_chat_skill_preload``: The turn's skill preload: consume the queued skills, load the required and queued
  ones, wrap them in their envelope.
- ``mission_chat_steer``: Steering an active mission-chat turn: the steer handle, its inbox watch and the steer submit
  (no module docstring).
- ``mission_chat_tail_roster``: The volatile tail's roster: the facts that must be true THIS turn, each with its own
  byte budget.
- ``mission_chat_turn_context``: Everything one mission-chat turn must KNOW, assembled in one testable place.
- ``mission_chat_turn_plan``: Everything a mission-chat turn resolved before it started writing: the plan/commit
  boundary.
- ``mission_chat_turn_resolvers``: The impure seams one mission-chat turn's context is assembled through, each bound
  to its ONE authority.
- ``mission_chat_turn_timing``: The turn's own timing split on the wire: the ``timing`` block a chat turn's terminal
  payload carries (RO-7).
- ``mission_chat_turns/``: The chat-turn journal — one file per chat session (the package map, rule 16).
- ``mission_chat_workdir``: Repo grounding for a mission-chat turn — which directory the turn runs in.
- ``mission_chat_workdir_words``: The words a mission-chat workdir receipt speaks: its rungs, its refusal reasons, its
  issue code.
- ``mission_chat_workspace_context``: The turn's workspace facts: the slots or ``--agents-file`` alias, the categories,
  the receipt and the workdir.
- ``operator_agent_build``: The one builder of an operator chat's agent: upstream's ``AIAgent`` under the operator
  lane's construction policy.
- ``operator_execution``: Execution-scoped control through the existing operator admission receipt.
- ``operator_files``: Reviewed files on the operator chat send: staged on disk, named to the agent by a path line.
- ``operator_gateway_door``: The fork seams the gateway calls on an operator chat: building its agent, pinning its
  model, the turn door.
- ``operator_gateway_goal``: The operator chat's goal on the turn engine: the gateway judges each turn, the operator
  lane settles it first.
- ``operator_gateway_records``: The records an operator chat's gateway turn shares: a build, a turn, one store's
  gateway transport, one lock.
- ``operator_gateway_session``: An operator chat's gateway session: the store's in-process gateway, the session actor
  on it, its frames.
- ``operator_gateway_turn``: The operator chat's turn, run on the serve's in-process gateway engine (one turn engine).
- ``operator_harness_notice``: Keep harness notices out of an operator chat's turns, and stop one delivery repeating
  into a chat.
- ``operator_images``: Pasted images on the operator chat send: bounded PNG/JPEG parts in, image parts to a vision
  model.
- ``operator_message``: Admission for operator-authored text, shared by RPC, CLI and steer.
- ``operator_turn_actor``: The operator chat's actor (its gateway session): opened on a writer of its own, reused
  from the resident registry, or adopted by a turn the engine runs on it.
- ``operator_turn_agent``: The operator turn's agent: its callbacks, its one construction, the chat's speed and the
  chat-root binding with its compaction threshold.
- ``operator_turn_bounds``: The operator turn's declared bounds before its agent exists: the wall checkpoint and the
  MCP admission.
- ``operator_turn_conversation``: The operator turn's conversation, unbounded or under the wall (timers, person-wait
  credit, budget interrupt).
- ``operator_turn_policy``: The operator chat's turn policy, run by the serve's one turn engine (``tui_gateway``).
- ``operator_turn_runtime``: The operator chat's turn runtime on the gateway engine: what the turn policy
  (``agent_runtime.chat_turn.engine.operator_turn_policy``) reads around one turn of a Mission Control chat.
- ``operator_turn_scopes``: The operator turn's whole-run scope stack, the chat root's lock first and the run's MCP
  scope last.
- ``persona_chat_events``: Publishes a turn's chat-list, metadata and send-refused events to the event log and hands
  the turn's final payload to its caller.
- ``persona_turn_binding``: The bound persona turn's wire-tool receipt: what its first dispatched request carried.
- ``preparation_reads``: An explicit request-preparation snapshot of the persona instances; authority always uses
  fresh readers.
- ``profile_runner/``: The profile runner — one agent run under a profile's runtime (the package map, rule 16).
- ``prompt_guidance``: Stable downstream tool guidance, independent of upstream prompt layout.
- ``qa_turn_overrides``: QA-only per-turn limit overrides (RT-QA-TURN-LIMIT-OVERRIDES).
- ``reply_cut_off``: Whether a reply stopped short, and why: the one typed cut-off fact a chat turn carries.
- ``repo_context``: Repo labels and the repo workdir alias a turn's repo context uses.
- ``resident_chat_agent``: Reset a resident persona chat agent's turn-local state between turns, keeping its
  conversation.
- ``run_budget``: ONE per-run budget authority — "what bounded this turn?", answered once.
- ``run_context``: The run's context-local process facts: what a turn used to publish through ``os.environ``.
- ``run_record``: What a sender lends one run on the session authority (folder, skills, wall): written before its
  submit, taken back when the run will not read it.
- ``surface_prompt_note``: A changed surface prompt reaches the model on its own turn (RT-SURFACE-INSTRUCTIONS-FROZEN-
  AT-A-CHATS-FIRST-TURN).
- ``thinking_echo``: The reply echo: a thinking summary that only repeats the reply it came with is not reasoning.
- ``title_upgrade_defer``: h-title-defer: a turn's title upgrade starts at its ``request_sent``, never before
  (2026-10-06).
- ``tool_call_outcome``: How a finished tool call ended, carried from one record of it to the next.
- ``tool_heartbeat``: Sends a periodic tool-progress frame while a tool runs, so a long silent command shows as
  running, not hung.
- ``submission_lends``: What Eternia lends one message's turn on the session authority, in memory only: the
  composer's skills, an app surface's added text and the course grant.
- ``turn_activity``: Is a chat turn ADMITTED right now?
- ``turn_attendance``: Whether a person is reading the Mission Control chat turn that is running (RT-MC-TURN-READS-
  UNATTENDED).
- ``turn_budget``: Wall-clock turn budget — one authority for a mission-chat turn's time window.
- ``turn_failure_classification``: Name a failed mission-chat turn: the wall budget, then the provider's verdict,
  then the failure table.
- ``turn_interruption_note``: A message that cut off the agent's spoken reply tells the model so, on that turn only
  (RT-FU-ETERNIAS-AGENT-CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES).
- ``turn_request``: Who asked for one chat turn: the serve request it runs under and the send's origin, carried by
  the turn.
- ``turn_lock_wait``: The ``turn_root_lock_wait`` receipt: how long a chat turn waited for its chat's run lock, and on
  what.
- ``turn_pipeline/``: The turn's admit, run and settle pipeline: one mission-chat message from its front door to its
  settled reply (moved from the harness CLI).
- ``turn_reasoning``: The reasoning effort a chat turn's agent sends, and the receipt saying where it came from.
- ``turn_secrets``: Turn-scoped secrets held in the serve process, never in argv (RT-COURSE-TURN-SECRETS).
- ``turn_listeners``: Who hears a chat turn's accept and its end, from features above the turn pipeline.
- ``turn_stop``: Stop on a running reply, ONE function for every door and every starter (``RT-STOP-REACHES-EVERY-
  RUNNING-REPLY-THROUGH-ONE-SEAM``).
- ``user_row_marker``: Stage a turn's user message so the row the runtime writes for it carries the turn's marker.
- ``voice_call_rules``: Hermes's voice-call rules for a client that owns its own microphone (RT-FU-ETERNIAS-AGENT-
  CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES).

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
