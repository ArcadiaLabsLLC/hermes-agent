"""The words and small helpers every fork feature speaks: the door of the fork feature ``vocabulary`` (L0).

Upstream code, the serve's RPC methods and every other fork feature import only the names in ``__all__``;
the modules here import one another, never this door. Its modules, by part:

Words
- ``callers``: Who is calling: the caller words every RPC feature speaks.
- ``call_authority``: The serve's answer to "may this caller run this call" (``CallAuthorization``) and the
  ``AuthorizedCaller`` a guarded feature requires, which only the serve mints (``authority_refusal`` checks it).
- ``address``: The one typed address: every segment carries its kind, so no bare id names anything (row
  ``RT-NAMING-ADDRESS-VALUE``).
- ``errors``: The runtime's typed errors, each carrying the reason a reply names.
- ``skill_pointer``: Where one of an agent's skills lives: ``local/<skill>`` or ``realm/<realm>/<skill>`` (row
  ``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``).
- ``states``: The task, run, worker-session and lane states, as string enums.
- ``permission_modes``: The permission-mode vocabulary, as a dependency-free leaf.
- ``stage42_envelopes``: The stage-42 one-object and list envelopes every ``--json`` answer carries, and its ``--sort`` order.
- ``flag_binding``: The argparse -> store seam: an absent flag is not an empty one (``flag_given``,
  ``list_flag_or_absent``, ``list_flag_or_empty``).
- ``yaml_io``: The fork's one YAML door, on ``ruamel.yaml`` — never ``pyyaml``.
- ``serde``: Records to and from JSON by one typed dispatch, the house JSON text (block or line), the bounded readers
  of wire values, atomic writes, the canonical JSON content hashes.
- ``operation_result``: How a verb hands its result to the caller: one payload and its human line, given to the
  sink the caller set (the CLI prints it, a serve method answers with it).
- ``redaction``: What a display, log or transport line hides: secret values, local paths and secret-named fields, on
  top of upstream's agent.redact.
- ``operator_view``: What the operator's tool view may show: the one text rule for a tool event's command, output,
  input/result blocks and changed paths, its shapes, and the producer, boundary and read-side caps.
- ``model_choice``: Which model an agent runs on (``ModelChoice``, ``MODEL_SELECTION_KEYS``): the plain value one tier of the model cascade
  names (its profile, an instance override, the turn's folded answer).
- ``build_unknowns``: The typed-unknown index: what hermes could not classify, with redacted evidence, bounded and
  deduplicated, a record shape written on build rows, registry records, sources' sub-health and slot reports.
- ``persona_identity``: Derives persona and instance ids, the canonical chat-session ids and which instance owns a
  chat session, without reading any store.
- ``instance_kind``: What kind of seat an instance is (placed, a profile's own channel, the retired hidden copy), read
  from its id and its agent, and whether it is machine-local.
- ``persona_records``: The agent records: a persona, an instance of it (with its id shape, mode and model overrides) and
  an assignment.
- ``place_records``: The workspace and realm records, with a realm's skill tombstones, workspace lifts and publish
  modes.
- ``board_records``: A board's record: its columns and cards.
- ``office_records``: An office surface's record: its items and actors.
- ``run_records``: A run's record and an incident's.
- ``projection_accountant``: What one snapshot projection considered, included and dropped, and why: each drop
  reason declared by-design (a deliberate bound) or anomalous (lost data).
- ``sync_take``: Which side a sync conflict resolution takes.
- ``sync_text``: Text bytes canonicalized for a sync hash (line endings), so CRLF and LF copies agree.
- ``row_envelopes``: The two envelope grammars a composed operator row carries (runtime_context, skill_preload):
  extract, render, delivery, revision, the lossless split, and ``EnvelopeCodec``.
- ``sync_merge``: The one three-way pull classifier (local, remote, baseline) and the archived-ledger merges every
  synced family shares.

The event log's words
- ``event_contracts``: Which event types the log accepts and the summary fields each must carry, with the
  catalogue's hash.
- ``event_model``: One event's record and the one cap on its payload, with the ruler that measures it.
- ``event_record``: One event-log line's record shape.
- ``journal_cursor``: An event-log cursor as text: ``<journal id>:<logical offset>``, written and read back.
- ``message_markers``: The marker words a fork-written message row carries in its ``finish_reason``.

Process helpers
- ``clock``: Monotonic-clock helpers the fork shares: one owner each (program rule 15).
- ``peer_dialler``: the one dialler slot every call to a paired install dials through, filled by the process entry.
- ``peer_call``: one JSON-RPC call to a paired install, dialled and closed, and the words its answers and a peer
  turn cancel's outcomes use.
- ``file_locks``: Exclusive, non-blocking byte-0 file locks on an open handle (program rule 15).
- ``git_cmd``: One door for running ``git`` as a subprocess (program rule 15's ``git_cmd``).
- ``uv_retry``: Re-run a ``uv`` call that failed only on a Windows sharing violation (ledger row ``pm/environment.py``).
- ``lazy_doors``: A package door that serves its names lazily (PEP 562), shared by every door that must not import
  eagerly.
- ``host_tools``: Which tool on this host: the fork's ONE answer for git, node and the platform-default root
  (FH-ONE-HOST-TOOL-RESOLVER, task one-tool-resolver-per-host).
- ``process_env_defaults``: The harness's process-env defaults, applied where the fork composes a process.
- ``process_start``: When a process started, read without ``psutil``: the identity a turn reservation records.
- ``process_identity``: Whether a recorded process is still the same process: the one stale-owner verdict.
- ``file_memo``: The process-wide memo for hot, idempotent file loads (a YAML file, a file's hash), keyed by the
  file's stamp, with room for a cross-process tier under it.
- ``process_state``: Process-global state a fork module owns, declared beside the global with its reset.
- ``serve_scope``: One serve's scope: the owner objects its features keep, made on first use, bound around the
  serve's requests and threads, and closed when the serve stops.
- ``turn_binding``: The persona agent of the turn running in this context, bound around the turn and read by
  whatever runs inside it.
- ``windows_system_path``: Append-only Windows system-tooling PATH policy for local child environments.
- ``parent_watch``: Watch the process that owns this runtime; say when it is gone.
- ``client_requests``: Server→client requests on the serve wire, settled by id on the asking sink.
- ``workspace_feeds``: Per-workspace push feeds: connections subscribe to a workspace, a change is written to
  those watching it; the feature that writes a change owns its feed, the serve subscribes connections to it.

The surface is served lazily (PEP 562): nearly every fork module imports this door, most for one or two names,
and an eager load would pull every module here (yaml, git, redaction) into each of them; a name is imported on
first read.
"""

from agent_runtime.vocabulary.lazy_doors import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "call_peer_method": "agent_runtime.vocabulary.peer_call",
    "CAPABILITY_MISSING_REASON": "agent_runtime.vocabulary.peer_call",
    "PEER_READ_DIAL_TIMEOUT_SECONDS": "agent_runtime.vocabulary.peer_call",
    "PEER_READ_REPLY_TIMEOUT_SECONDS": "agent_runtime.vocabulary.peer_call",
    "PEER_UNREACHABLE_REASON": "agent_runtime.vocabulary.peer_call",
    "dial_installed_peer": "agent_runtime.vocabulary.peer_dialler",
    "install_peer_dialler": "agent_runtime.vocabulary.peer_dialler",
    "PeerDialler": "agent_runtime.vocabulary.peer_dialler",
    "PEER_CANCEL_ALREADY_FINISHED": "agent_runtime.vocabulary.peer_call",
    "PEER_CANCEL_NOT_RUNNING": "agent_runtime.vocabulary.peer_call",
    "PEER_CANCEL_OUTCOMES": "agent_runtime.vocabulary.peer_call",
    "PEER_CANCEL_STOPPING": "agent_runtime.vocabulary.peer_call",
    "__version__": "agent_runtime",
    "_coerce": "agent_runtime.vocabulary.serde",
    "_METHOD_NOT_FOUND": "agent_runtime.vocabulary.client_requests",
    "ACTIVE_ASSIGNMENT_STATES": "agent_runtime.vocabulary.states",
    "ACTIVE_LANE_STATES": "agent_runtime.vocabulary.states",
    "ActorArchived": "agent_runtime.vocabulary.errors",
    "ActorsUnreadable": "agent_runtime.vocabulary.errors",
    "Address": "agent_runtime.vocabulary.address",
    "address": "agent_runtime.vocabulary.address",
    "AddressError": "agent_runtime.vocabulary.address",
    "AgentPersona": "agent_runtime.vocabulary.persona_records",
    "AgentRun": "agent_runtime.vocabulary.run_records",
    "AgentRuntimeError": "agent_runtime.vocabulary.errors",
    "allowed_event_types": "agent_runtime.vocabulary.event_contracts",
    "AlreadyExists": "agent_runtime.vocabulary.errors",
    "apply_harness_process_env_defaults": "agent_runtime.vocabulary.process_env_defaults",
    "apply_instance_model_overrides": "agent_runtime.vocabulary.persona_records",
    "ArchiveUnreadable": "agent_runtime.vocabulary.errors",
    "augment_windows_system_path": "agent_runtime.vocabulary.windows_system_path",
    "AutonomyLevel": "agent_runtime.vocabulary.persona_records",
    "BEARER_TOKEN_RE": "agent_runtime.vocabulary.redaction",
    "PERSONA_CHAT_SCRATCH_SOURCE": "agent_runtime.vocabulary.turn_binding",
    "bind_persona_turn_agent": "agent_runtime.vocabulary.turn_binding",
    "Board": "agent_runtime.vocabulary.board_records",
    "board_records": "agent_runtime.vocabulary.board_records",
    "BoardCard": "agent_runtime.vocabulary.board_records",
    "BoardColumn": "agent_runtime.vocabulary.board_records",
    "bounded_text": "agent_runtime.vocabulary.serde",
    "cached_by_mtime": "agent_runtime.vocabulary.file_memo",
    "cached_file_sha256": "agent_runtime.vocabulary.file_memo",
    "cached_yaml_file": "agent_runtime.vocabulary.file_memo",
    "AUTHORITY_MODULE": "agent_runtime.vocabulary.call_authority",
    "AuthorizedCaller": "agent_runtime.vocabulary.call_authority",
    "authority_refusal": "agent_runtime.vocabulary.call_authority",
    "CallAuthorization": "agent_runtime.vocabulary.call_authority",
    "REASON_SCOPE_DENIED": "agent_runtime.vocabulary.call_authority",
    "REASON_UNKNOWN_TIER": "agent_runtime.vocabulary.call_authority",
    "CALLER_COMPUTER": "agent_runtime.vocabulary.callers",
    "CALLER_DEVICE": "agent_runtime.vocabulary.callers",
    "CALLER_LOCAL_CONSOLE": "agent_runtime.vocabulary.callers",
    "CALLER_PEER": "agent_runtime.vocabulary.callers",
    "PEER_REQUESTED_BY_PREFIX": "agent_runtime.vocabulary.callers",
    "CALLER_STDIO_OWNER": "agent_runtime.vocabulary.callers",
    "CALLER_UNKNOWN": "agent_runtime.vocabulary.callers",
    "callers": "agent_runtime.vocabulary.callers",
    "canonical_json_sha256": "agent_runtime.vocabulary.serde",
    "canonicalize_text_bytes": "agent_runtime.vocabulary.sync_text",
    "CardAmbiguous": "agent_runtime.vocabulary.errors",
    "CardsUnreadable": "agent_runtime.vocabulary.errors",
    "CHAT_HEAD_KIND_PER_PROFILE": "agent_runtime.vocabulary.persona_records",
    "CHAT_HEAD_KIND_PROCESS": "agent_runtime.vocabulary.persona_records",
    "CLARIFY_TICKET_RE": "agent_runtime.vocabulary.redaction",
    "classify_three_way_pull": "agent_runtime.vocabulary.sync_merge",
    "clear_file_memo": "agent_runtime.vocabulary.file_memo",
    "CLI_CONSOLE": "agent_runtime.vocabulary.callers",
    "CLIENT_REQUESTS": "agent_runtime.vocabulary.client_requests",
    "client_requests": "agent_runtime.vocabulary.client_requests",
    "ClientRequestFailed": "agent_runtime.vocabulary.client_requests",
    "clip_display_text": "agent_runtime.vocabulary.redaction",
    "clock": "agent_runtime.vocabulary.clock",
    "ComposedUserRow": "agent_runtime.vocabulary.row_envelopes",
    "COMPUTER_GRANT_ACCOUNT": "agent_runtime.vocabulary.callers",
    "COMPUTER_GRANTS": "agent_runtime.vocabulary.callers",
    "contract_hash": "agent_runtime.vocabulary.event_contracts",
    "contract_manifest": "agent_runtime.vocabulary.event_contracts",
    "CONTRACT_SCHEMA_VERSION": "agent_runtime.vocabulary.event_contracts",
    "create_exclusive": "agent_runtime.vocabulary.serde",
    "os_error_reason": "agent_runtime.vocabulary.serde",
    "read_raw_text": "agent_runtime.vocabulary.serde",
    "current_persona_turn_agent": "agent_runtime.vocabulary.turn_binding",
    "current_turn_origin": "agent_runtime.vocabulary.turn_binding",
    "declared_globals": "agent_runtime.vocabulary.process_state",
    "decode_event_record": "agent_runtime.vocabulary.event_record",
    "dedupe_tokens": "agent_runtime.vocabulary.serde",
    "DELIBERATE_PLACEMENT_SUFFIX": "agent_runtime.vocabulary.persona_records",
    "DEVICE_KIND_CHANNEL": "agent_runtime.vocabulary.callers",
    "DEVICE_KIND_DEVICE": "agent_runtime.vocabulary.callers",
    "DEVICE_KINDS": "agent_runtime.vocabulary.callers",
    "DropRecord": "agent_runtime.vocabulary.projection_accountant",
    "dump": "agent_runtime.vocabulary.yaml_io",
    "dump_to": "agent_runtime.vocabulary.yaml_io",
    "effective_permission_mode": "agent_runtime.vocabulary.permission_modes",
    "elapsed_ms": "agent_runtime.vocabulary.clock",
    "emit_json": "agent_runtime.vocabulary.serde",
    "emit_json_line": "agent_runtime.vocabulary.serde",
    "report_operation_result": "agent_runtime.vocabulary.operation_result",
    "ENV_SECRET_ASSIGNMENT_RE": "agent_runtime.vocabulary.redaction",
    "EnvelopeCodec": "agent_runtime.vocabulary.row_envelopes",
    "errors": "agent_runtime.vocabulary.errors",
    "Event": "agent_runtime.vocabulary.event_model",
    "event_catalog": "agent_runtime.vocabulary.event_contracts",
    "event_contracts": "agent_runtime.vocabulary.event_contracts",
    "event_model": "agent_runtime.vocabulary.event_model",
    "EVENT_PAYLOAD_LIMIT_BYTES": "agent_runtime.vocabulary.event_model",
    "event_record": "agent_runtime.vocabulary.event_record",
    "EventPayloadTooLarge": "agent_runtime.vocabulary.errors",
    "extract_runtime_context_envelope": "agent_runtime.vocabulary.row_envelopes",
    "extract_skill_preload_envelope": "agent_runtime.vocabulary.row_envelopes",
    "FALLBACK_DEFAULT_PERMISSION_MODE": "agent_runtime.vocabulary.permission_modes",
    "file_memo": "agent_runtime.vocabulary.file_memo",
    "file_locks": "agent_runtime.vocabulary.file_locks",
    "flag_given": "agent_runtime.vocabulary.flag_binding",
    "format_cursor": "agent_runtime.vocabulary.journal_cursor",
    "from_jsonable": "agent_runtime.vocabulary.serde",
    "generated_tree_path": "agent_runtime.vocabulary.redaction",
    "GENERATED_TREE_ROOTS": "agent_runtime.vocabulary.redaction",
    "git_cmd": "agent_runtime.vocabulary.git_cmd",
    "git_command": "agent_runtime.vocabulary.host_tools",
    "GIT_DOOR": "agent_runtime.vocabulary.host_tools",
    "git_starts": "agent_runtime.vocabulary.host_tools",
    "HARNESS_PROCESS_ENV_DEFAULTS": "agent_runtime.vocabulary.process_env_defaults",
    "HarnessLockReentered": "agent_runtime.vocabulary.file_locks",
    "HarnessLockUnavailable": "agent_runtime.vocabulary.file_locks",
    "has_secret_value": "agent_runtime.vocabulary.redaction",
    "has_text_secret_assignment": "agent_runtime.vocabulary.redaction",
    "HEX_DIGITS": "agent_runtime.vocabulary.serde",
    "history_event": "agent_runtime.vocabulary.event_record",
    "hold_file_lock": "agent_runtime.vocabulary.file_locks",
    "host_tools": "agent_runtime.vocabulary.host_tools",
    "IdempotencyKeyVerbMismatch": "agent_runtime.vocabulary.errors",
    "IdempotentReplayUnresolved": "agent_runtime.vocabulary.errors",
    "Incident": "agent_runtime.vocabulary.run_records",
    "is_hex": "agent_runtime.vocabulary.serde",
    "is_profile_subject": "agent_runtime.vocabulary.permission_modes",
    "is_response_frame": "agent_runtime.vocabulary.client_requests",
    "is_secret_field_name": "agent_runtime.vocabulary.redaction",
    "iso_stamp": "agent_runtime.vocabulary.clock",
    "iso_timestamp": "agent_runtime.vocabulary.clock",
    "journal_cursor": "agent_runtime.vocabulary.journal_cursor",
    "KANBAN_CLAIM_TTL_SECONDS": "agent_runtime.vocabulary.process_env_defaults",
    "Kind": "agent_runtime.vocabulary.address",
    "LENS_EPISODE_FINISH_REASON_PREFIX": "agent_runtime.vocabulary.message_markers",
    "lazy_door": "agent_runtime.vocabulary.lazy_doors",
    "list_flag_or_absent": "agent_runtime.vocabulary.flag_binding",
    "list_flag_or_empty": "agent_runtime.vocabulary.flag_binding",
    "list_envelope": "agent_runtime.vocabulary.stage42_envelopes",
    "load": "agent_runtime.vocabulary.yaml_io",
    "LOCAL_CONSOLE": "agent_runtime.vocabulary.callers",
    "locate_git": "agent_runtime.vocabulary.host_tools",
    "LockUnavailable": "agent_runtime.vocabulary.file_locks",
    "looks_like_deliberate_placement": "agent_runtime.vocabulary.persona_records",
    "looks_like_persona_instance_id": "agent_runtime.vocabulary.persona_records",
    "holds_chat": "agent_runtime.vocabulary.persona_records",
    "session_belongs_to_chat_lane": "agent_runtime.vocabulary.persona_records",
    "InstanceMode": "agent_runtime.vocabulary.persona_records",
    "is_profile_persona": "agent_runtime.vocabulary.persona_records",
    "PROFILE_PERSONA_PREFIX": "agent_runtime.vocabulary.persona_records",
    "mask_known_key_shapes": "agent_runtime.vocabulary.redaction",
    "mask_local_paths": "agent_runtime.vocabulary.redaction",
    "mask_secret_lines": "agent_runtime.vocabulary.redaction",
    "MEMO_MISS": "agent_runtime.vocabulary.file_memo",
    "MemoTier": "agent_runtime.vocabulary.file_memo",
    "ModelChoice": "agent_runtime.vocabulary.model_choice",
    "MODEL_SELECTION_KEYS": "agent_runtime.vocabulary.model_choice",
    "merge_archived_ledgers": "agent_runtime.vocabulary.sync_merge",
    "merge_archived_ledgers_by_origin": "agent_runtime.vocabulary.sync_merge",
    "node_executable": "agent_runtime.vocabulary.host_tools",
    "non_negative_int": "agent_runtime.vocabulary.serde",
    "normalize_permission_mode": "agent_runtime.vocabulary.permission_modes",
    "NotFound": "agent_runtime.vocabulary.errors",
    "now_iso": "agent_runtime.vocabulary.clock",
    "now_iso_micro": "agent_runtime.vocabulary.clock",
    "number_or_bounded_text": "agent_runtime.vocabulary.serde",
    "object_envelope": "agent_runtime.vocabulary.stage42_envelopes",
    "office_records": "agent_runtime.vocabulary.office_records",
    "OfficeActor": "agent_runtime.vocabulary.office_records",
    "OfficeItem": "agent_runtime.vocabulary.office_records",
    "OfficeSurface": "agent_runtime.vocabulary.office_records",
    "optional_str": "agent_runtime.vocabulary.serde",
    "optional_text": "agent_runtime.vocabulary.serde",
    "ORIGIN_PUSH_URL": "agent_runtime.vocabulary.git_cmd",
    "parent_watch": "agent_runtime.vocabulary.parent_watch",
    "parse": "agent_runtime.vocabulary.address",
    "parse_cursor": "agent_runtime.vocabulary.journal_cursor",
    "parse_iso": "agent_runtime.vocabulary.clock",
    "parse_iso_utc": "agent_runtime.vocabulary.clock",
    "parse_skill_pointer": "agent_runtime.vocabulary.skill_pointer",
    "payload_bytes": "agent_runtime.vocabulary.event_model",
    "PERMISSION_MODE_BOUNDED": "agent_runtime.vocabulary.permission_modes",
    "permission_mode_is_restriction": "agent_runtime.vocabulary.permission_modes",
    "permission_mode_is_unbounded": "agent_runtime.vocabulary.permission_modes",
    "PERMISSION_MODE_PROFILE_DEFAULT": "agent_runtime.vocabulary.permission_modes",
    "PERMISSION_MODE_READ_ONLY": "agent_runtime.vocabulary.permission_modes",
    "PERMISSION_MODE_UNBOUNDED": "agent_runtime.vocabulary.permission_modes",
    "PERMISSION_MODES": "agent_runtime.vocabulary.permission_modes",
    "permission_modes": "agent_runtime.vocabulary.permission_modes",
    "persona_id_aliases": "agent_runtime.vocabulary.persona_records",
    "stored_instance_body": "agent_runtime.vocabulary.persona_records",
    "PERSONA_INSTANCE_KEY_ALIASES": "agent_runtime.vocabulary.persona_records",
    "PERSONA_INSTANCE_ID_PREFIX": "agent_runtime.vocabulary.persona_records",
    "persona_records": "agent_runtime.vocabulary.persona_records",
    "PersonaInstance": "agent_runtime.vocabulary.persona_records",
    "PersonaInstancesUnreadable": "agent_runtime.vocabulary.errors",
    "place_records": "agent_runtime.vocabulary.place_records",
    "placement_id_not_discriminable_message": "agent_runtime.vocabulary.persona_records",
    "PLACEMENT_ID_NOT_DISCRIMINABLE_REASON": "agent_runtime.vocabulary.persona_records",
    "platform_default_root": "agent_runtime.vocabulary.host_tools",
    "positive_float": "agent_runtime.vocabulary.serde",
    "positive_int": "agent_runtime.vocabulary.serde",
    "ProbeIsolationViolation": "agent_runtime.vocabulary.errors",
    "process_alive": "agent_runtime.vocabulary.parent_watch",
    "process_env_defaults": "agent_runtime.vocabulary.process_env_defaults",
    "process_start": "agent_runtime.vocabulary.process_start",
    "process_start_ticks": "agent_runtime.vocabulary.process_start",
    "process_started": "agent_runtime.vocabulary.process_start",
    "process_state": "agent_runtime.vocabulary.process_state",
    "current_serve_scope": "agent_runtime.vocabulary.serve_scope",
    "owner_of": "agent_runtime.vocabulary.serve_scope",
    "ServeScope": "agent_runtime.vocabulary.serve_scope",
    "serve_scope_bound": "agent_runtime.vocabulary.serve_scope",
    "start_serve_thread": "agent_runtime.vocabulary.serve_scope",
    "ProcessGone": "agent_runtime.vocabulary.process_start",
    "ProcessIdentity": "agent_runtime.vocabulary.process_identity",
    "same_process": "agent_runtime.vocabulary.process_identity",
    "this_process": "agent_runtime.vocabulary.process_identity",
    "ProcessStateResetError": "agent_runtime.vocabulary.process_state",
    "profile_permission_subject": "agent_runtime.vocabulary.permission_modes",
    "PROFILE_ROLE_SENTINEL": "agent_runtime.vocabulary.persona_records",
    "profile_subject_name": "agent_runtime.vocabulary.permission_modes",
    "PROFILE_SUBJECT_PREFIX": "agent_runtime.vocabulary.permission_modes",
    "ProjectionAccountant": "agent_runtime.vocabulary.projection_accountant",
    "PullAction": "agent_runtime.vocabulary.sync_merge",
    "PullDecision": "agent_runtime.vocabulary.sync_merge",
    "read_json": "agent_runtime.vocabulary.serde",
    "read_json_dict": "agent_runtime.vocabulary.serde",
    "read_versioned_receipt": "agent_runtime.vocabulary.serde",
    "Realm": "agent_runtime.vocabulary.place_records",
    "REASON_ARCHIVE_VS_EDIT": "agent_runtime.vocabulary.sync_merge",
    "REASON_ARCHIVED_LOCAL": "agent_runtime.vocabulary.sync_merge",
    "REASON_CONVERGED": "agent_runtime.vocabulary.sync_merge",
    "recent_history": "agent_runtime.vocabulary.event_record",
    "redact_prompt_text": "agent_runtime.vocabulary.redaction",
    "redact_transport_text": "agent_runtime.vocabulary.redaction",
    "redact_url": "agent_runtime.vocabulary.redaction",
    "REDACTED_SECRET_LINE": "agent_runtime.vocabulary.redaction",
    "REDACTED_VALUE": "agent_runtime.vocabulary.redaction",
    "redaction": "agent_runtime.vocabulary.redaction",
    "operator_view": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_COMMAND_FULL_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_COMMAND_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_DISPATCH_ORDER_BOUNDARY_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_DISPATCH_ORDER_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_DISPATCH_ORDER_READ_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_DISPATCH_TARGET_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_OUTPUT_MAX_CHARS": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_OUTPUT_MAX_LINES": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_OUTPUT_READ_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_OUTPUT_TAIL_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_PATCH_ARTIFACT_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_PATHS_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TARGET_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TOOL_INPUT_BOUNDARY_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TOOL_INPUT_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TOOL_INPUT_READ_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TOOL_RESULT_BOUNDARY_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TOOL_RESULT_MAX": "agent_runtime.vocabulary.operator_view",
    "OPERATOR_TOOL_RESULT_READ_MAX": "agent_runtime.vocabulary.operator_view",
    "operator_block_head": "agent_runtime.vocabulary.operator_view",
    "operator_file_labels": "agent_runtime.vocabulary.operator_view",
    "operator_line": "agent_runtime.vocabulary.operator_view",
    "operator_observed_text": "agent_runtime.vocabulary.operator_view",
    "operator_output_tail": "agent_runtime.vocabulary.operator_view",
    "operator_relative_paths": "agent_runtime.vocabulary.operator_view",
    "operator_text": "agent_runtime.vocabulary.operator_view",
    "register_process_state": "agent_runtime.vocabulary.process_state",
    "registered_process_state": "agent_runtime.vocabulary.process_state",
    "render_runtime_context_envelope": "agent_runtime.vocabulary.row_envelopes",
    "render_skill_preload_envelope": "agent_runtime.vocabulary.row_envelopes",
    "reset_all_process_state": "agent_runtime.vocabulary.process_state",
    "resolve_response": "agent_runtime.vocabulary.client_requests",
    "RESTRICTION_PERMISSION_MODES": "agent_runtime.vocabulary.permission_modes",
    "ROUTE_MACHINE_KIND": "agent_runtime.vocabulary.callers",
    "ROUTE_MACHINE_NOT_PROVEN": "agent_runtime.vocabulary.callers",
    "ROUTE_MACHINE_OUTSIDE_SPEC": "agent_runtime.vocabulary.callers",
    "ROUTE_MACHINE_UNPROVEN": "agent_runtime.vocabulary.callers",
    "ROUTE_NAMESPACE_KIND": "agent_runtime.vocabulary.callers",
    "ROUTE_NAMESPACE_UNPROVEN": "agent_runtime.vocabulary.callers",
    "ROUTE_OWNER_STDIO": "agent_runtime.vocabulary.callers",
    "RpcCaller": "agent_runtime.vocabulary.callers",
    "retry_sync_on_sharing_violation": "agent_runtime.vocabulary.uv_retry",
    "run_git": "agent_runtime.vocabulary.git_cmd",
    "run_records": "agent_runtime.vocabulary.run_records",
    "RunState": "agent_runtime.vocabulary.states",
    "RUNTIME_CONTEXT_CODEC": "agent_runtime.vocabulary.row_envelopes",
    "runtime_context_delivery": "agent_runtime.vocabulary.row_envelopes",
    "RUNTIME_CONTEXT_DELIVERY_SNAPSHOT": "agent_runtime.vocabulary.row_envelopes",
    "RUNTIME_CONTEXT_DELIVERY_UNAVAILABLE": "agent_runtime.vocabulary.row_envelopes",
    "RUNTIME_CONTEXT_DELIVERY_UNCHANGED": "agent_runtime.vocabulary.row_envelopes",
    "safe_assignment_text": "agent_runtime.vocabulary.serde",
    "safe_assignment_token": "agent_runtime.vocabulary.serde",
    "safe_model_label": "agent_runtime.vocabulary.serde",
    "safe_block": "agent_runtime.vocabulary.serde",
    "safe_file_labels": "agent_runtime.vocabulary.redaction",
    "safe_id": "agent_runtime.vocabulary.serde",
    "safe_int": "agent_runtime.vocabulary.serde",
    "safe_optional_token": "agent_runtime.vocabulary.serde",
    "safe_text": "agent_runtime.vocabulary.serde",
    "script_shell": "agent_runtime.vocabulary.host_tools",
    "scrub_display_text": "agent_runtime.vocabulary.redaction",
    "scrub_secret_value_tree": "agent_runtime.vocabulary.redaction",
    "scrub_secret_values": "agent_runtime.vocabulary.redaction",
    "scrub_tree": "agent_runtime.vocabulary.redaction",
    "SECRET_ASSIGNMENT_RE": "agent_runtime.vocabulary.redaction",
    "SECRET_KEY_SEPARATOR": "agent_runtime.vocabulary.redaction",
    "section_rows": "agent_runtime.vocabulary.serde",
    "serde": "agent_runtime.vocabulary.serde",
    "SHIPPED_DEFAULT_PERMISSION_MODE": "agent_runtime.vocabulary.permission_modes",
    "skill_pointer": "agent_runtime.vocabulary.skill_pointer",
    "skill_pointer_row": "agent_runtime.vocabulary.skill_pointer",
    "SKILL_PRELOAD_CODEC": "agent_runtime.vocabulary.row_envelopes",
    "skill_preload_delivery": "agent_runtime.vocabulary.row_envelopes",
    "SKILL_PRELOAD_DELIVERY_SNAPSHOT": "agent_runtime.vocabulary.row_envelopes",
    "SKILL_PRELOAD_DELIVERY_UNCHANGED": "agent_runtime.vocabulary.row_envelopes",
    "skill_preload_revision": "agent_runtime.vocabulary.row_envelopes",
    "SkillPointer": "agent_runtime.vocabulary.skill_pointer",
    "SkillPointerError": "agent_runtime.vocabulary.skill_pointer",
    "sort_rows": "agent_runtime.vocabulary.stage42_envelopes",
    "split_composed_user_row": "agent_runtime.vocabulary.row_envelopes",
    "STAGE42_SCHEMA_VERSION": "agent_runtime.vocabulary.stage42_envelopes",
    "stage42_envelopes": "agent_runtime.vocabulary.stage42_envelopes",
    "StaleRevision": "agent_runtime.vocabulary.errors",
    "stamp_passed": "agent_runtime.vocabulary.clock",
    "states": "agent_runtime.vocabulary.states",
    "STDIO_OWNER": "agent_runtime.vocabulary.callers",
    "StoreCorrupt": "agent_runtime.vocabulary.errors",
    "strict_int": "agent_runtime.vocabulary.serde",
    "stripped_str": "agent_runtime.vocabulary.serde",
    "SUPPORTED_PERMISSION_MODES": "agent_runtime.vocabulary.permission_modes",
    "sync_content_hash": "agent_runtime.vocabulary.serde",
    "SYNC_HASH_EXCLUDE": "agent_runtime.vocabulary.serde",
    "sync_merge": "agent_runtime.vocabulary.sync_merge",
    "SyncConflict": "agent_runtime.vocabulary.errors",
    "SyncTake": "agent_runtime.vocabulary.sync_take",
    "TaskState": "agent_runtime.vocabulary.states",
    "TERMINAL_ASSIGNMENT_STATES": "agent_runtime.vocabulary.states",
    "TEXT_SECRET_ASSIGNMENT_RE": "agent_runtime.vocabulary.redaction",
    "TEXT_SECRET_KEYS": "agent_runtime.vocabulary.redaction",
    "TEXT_SECRET_VALUE_ASSIGNMENT_RE": "agent_runtime.vocabulary.redaction",
    "TIER_CONSOLE": "agent_runtime.vocabulary.callers",
    "TIER_READ": "agent_runtime.vocabulary.callers",
    "TIERS": "agent_runtime.vocabulary.callers",
    "to_jsonable": "agent_runtime.vocabulary.serde",
    "ToolResolution": "agent_runtime.vocabulary.host_tools",
    "TRANSPORT_GATEWAY": "agent_runtime.vocabulary.callers",
    "try_lock_exclusive": "agent_runtime.vocabulary.file_locks",
    "try_lock_fd": "agent_runtime.vocabulary.file_locks",
    "unique_texts": "agent_runtime.vocabulary.serde",
    "UNKNOWN_CALLER": "agent_runtime.vocabulary.callers",
    "unlock": "agent_runtime.vocabulary.file_locks",
    "unlock_fd": "agent_runtime.vocabulary.file_locks",
    "UnreadableEvent": "agent_runtime.vocabulary.event_record",
    "UNTRACKED_PATHS_Z": "agent_runtime.vocabulary.git_cmd",
    "validate_agent_publish_mode": "agent_runtime.vocabulary.place_records",
    "VERIFY_HEAD": "agent_runtime.vocabulary.git_cmd",
    "validate_event_payload": "agent_runtime.vocabulary.event_contracts",
    "WINDOWS_PATH_SEP": "agent_runtime.vocabulary.windows_system_path",
    "windows_system_path": "agent_runtime.vocabulary.windows_system_path",
    "windows_system_path_dirs": "agent_runtime.vocabulary.windows_system_path",
    "WorkerSessionState": "agent_runtime.vocabulary.states",
    "Workspace": "agent_runtime.vocabulary.place_records",
    "WorkspaceDeleteBlocked": "agent_runtime.vocabulary.errors",
    "WorkspaceLift": "agent_runtime.vocabulary.place_records",
    "WorkspaceSubscriptions": "agent_runtime.vocabulary.workspace_feeds",
    "WorkspaceUnresolved": "agent_runtime.vocabulary.errors",
    "write_json_atomic": "agent_runtime.vocabulary.serde",
    "write_text_atomic": "agent_runtime.vocabulary.serde",
    "yaml_io": "agent_runtime.vocabulary.yaml_io",
    "YAMLError": "agent_runtime.vocabulary.yaml_io",
    "InstanceKind": "agent_runtime.vocabulary.instance_kind",
    "_MISSING_TRAVEL_FIELD": "agent_runtime.vocabulary.persona_identity",
    "_PERSONA_CHAT_SESSION_PREFIX": "agent_runtime.vocabulary.persona_identity",
    "_coerce_travel_value": "agent_runtime.vocabulary.persona_identity",
    "_normalize_instance_source_persona": "agent_runtime.vocabulary.persona_identity",
    "_role_for_persona_or_template": "agent_runtime.vocabulary.persona_identity",
    "canonical_chat_instance_id": "agent_runtime.vocabulary.persona_identity",
    "canonical_persona_instance_id": "agent_runtime.vocabulary.persona_identity",
    "chat_session_is_foreign_to_instance": "agent_runtime.vocabulary.persona_identity",
    "chat_session_owner_instance_id": "agent_runtime.vocabulary.persona_identity",
    "display_name_for_profile": "agent_runtime.vocabulary.persona_identity",
    "is_machine_local_instance": "agent_runtime.vocabulary.instance_kind",
    "normalize_persona_id": "agent_runtime.vocabulary.persona_identity",
    "persona_chat_session_id_for": "agent_runtime.vocabulary.persona_identity",
    "persona_instance_id_for": "agent_runtime.vocabulary.persona_identity",
    "persona_instance_id_for_placement": "agent_runtime.vocabulary.persona_identity",
    "UNKNOWN_ARTIFACT_UNLOCATED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_CWD_UNREADABLE": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_ENV_UNOBSERVED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_PATH_UNOBSERVED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_PROCESS_UNIDENTIFIED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_SLOT_PROBE_UNKNOWN": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_SLOT_UNBOUND_HERE": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_SLOT_UNRESOLVED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_STAGE_LINE_UNRECOGNIZED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_STARTER_UNKNOWN": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_WRAPPER_UNOBSERVED": "agent_runtime.vocabulary.build_unknowns",
    "UNKNOWN_WRITER_UNIDENTIFIED": "agent_runtime.vocabulary.build_unknowns",
    "UnknownsIndex": "agent_runtime.vocabulary.build_unknowns",
    "redact_evidence": "agent_runtime.vocabulary.build_unknowns",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
