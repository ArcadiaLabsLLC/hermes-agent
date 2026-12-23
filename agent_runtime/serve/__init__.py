"""The serve: the long-running Hermes process Eternia talks to (fork feature ``serve``): its socket and pushes, and which serves are running.

The door of the fork feature ``serve``: upstream code and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Its part folders:

- ``registry/``: which serves run on this root, who started them, their secret and boot timeline.
- ``socket/``: one durable socket per runtime root (``serve_socket/``), its subscriptions, request control and pushes: ``list_changes`` (``runtime.lists.changed``: tells a subscribed Eternia which list moved, so it re-reads only that list) and ``instance_push`` (``runtime.persona.instance.changed``: pushes an agent's working state to the connections watching its workspace).
- ``lifecycle/``: reconciles one local runtime root and reports the authenticated boot or replaces it on request (``serve_lifecycle/``); decides whether the serve is busy or idle: the ``busy`` and ``request_progress`` frames (``serve_busy``) and what holds an idle or restart drain (``serve_idle``).

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "LENS_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "LENS_WATCH_KEY": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "list_changes": "agent_runtime.serve.socket.list_changes",
    "LIST_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "LIST_WATCH_KEY": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "PERSONA_INSTANCE_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "publish_lens_change": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "watch_as_account": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "_disable_nagle": "agent_runtime.serve.socket.serve_socket.admit",
    "_LineReader": "agent_runtime.serve.socket.serve_socket.wire",
    "_LineTooLong": "agent_runtime.serve.socket.serve_socket.wire",
    "_owner_pid_alive": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "AuthenticatedRequestReader": "agent_runtime.serve.socket.serve_socket.chat_frames",
    "boot_starter_pid": "agent_runtime.serve.registry.serve_starter",
    "boot_timeline": "agent_runtime.serve.registry.boot_timeline",
    "BootTimeline": "agent_runtime.serve.registry.boot_timeline",
    "CALL_DOOR_FILENAME": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "call_door_path": "agent_runtime.serve.socket.serve_socket.server",
    "ConnectionAdmitter": "agent_runtime.serve.socket.serve_socket.admit",
    "DISCUSSION_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "DISCUSSION_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "ensure_token": "agent_runtime.serve.registry.serve_auth",
    "FallbackPolicy": "agent_runtime.serve.socket.serve_socket.cli_route",
    "HELLO_CONTRACT_VERSION": "agent_runtime.serve.socket.serve_socket.hello",
    "hello_proof": "agent_runtime.serve.socket.serve_socket.hello",
    "HelloAuthOutcome": "agent_runtime.serve.socket.serve_socket.hello",
    "HelloRateLimiter": "agent_runtime.serve.socket.serve_socket.hello",
    "LENS_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "list_serve_ended": "agent_runtime.serve.registry.end_records",
    "list_serve_stderr_logs": "agent_runtime.serve.registry.end_records",
    "ListKind": "agent_runtime.serve.socket.list_changes",
    "LISTS_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "LOCK_OUTCOME_HELD": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "MAX_LINE_BYTES": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "MAX_SERVE_FRAME_BYTES": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "NONCE_BYTES": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "OFFICE_PATCH_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "OFFICE_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "open_serve_stderr_log": "agent_runtime.serve.registry.end_records",
    "parse_request_line": "agent_runtime.serve.socket.serve_socket.wire",
    "peer_join_hello": "agent_runtime.serve.socket.serve_socket.join_hello",
    "PEER_DIRECTORY_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "PERSONA_INSTANCE_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "prune_serve_ended": "agent_runtime.serve.registry.end_records",
    "prune_stale_serve_instances": "agent_runtime.serve.registry.prune",
    "publish_instance_change": "agent_runtime.serve.socket.instance_push",
    "publish_list_change": "agent_runtime.serve.socket.list_changes",
    "publish_office_change": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "read_loop": "agent_runtime.serve.socket.serve_socket.handshake",
    "read_serve_ended": "agent_runtime.serve.registry.end_records",
    "read_socket_owner": "agent_runtime.serve.registry.serve_discovery",
    "read_token": "agent_runtime.serve.registry.serve_auth",
    "GatewayListener": "agent_runtime.serve.lifecycle.gateway_listener",
    "busy_frame": "agent_runtime.serve.lifecycle.serve_busy",
    "pump_sends": "agent_runtime.serve.lifecycle.serve_busy",
    "quiet_request_frames": "agent_runtime.serve.lifecycle.serve_busy",
    "REQUEST_SILENCE_SECONDS": "agent_runtime.serve.lifecycle.serve_busy",
    "claim_idle_drain": "agent_runtime.serve.lifecycle.serve_idle",
    "idle_hold": "agent_runtime.serve.lifecycle.serve_idle",
    "claim_restart_drain": "agent_runtime.serve.lifecycle.serve_idle",
    "OwnerHold": "agent_runtime.serve.lifecycle.serve_idle",
    "read_owner_hold": "agent_runtime.serve.lifecycle.serve_idle",
    "IdleDrainHold": "agent_runtime.serve.lifecycle.serve_idle",
    "recover_serve": "agent_runtime.serve.lifecycle.serve_lifecycle.recovery",
    "quicken_owner_start": "agent_runtime.serve.lifecycle.owner_start",
    "attach_session_owner": "agent_runtime.serve.lifecycle.gateway_attach",
    "dial_session_owner": "agent_runtime.serve.lifecycle.gateway_attach",
    "stop_session_owner": "agent_runtime.serve.lifecycle.owner_change",
    "no_new_owner": "agent_runtime.serve.lifecycle.owner_change",
    "owners_away": "agent_runtime.serve.lifecycle.owner_away",
    "owners_busy": "agent_runtime.serve.lifecycle.owner_away",
    "SessionOwnerUnavailable": "agent_runtime.serve.lifecycle.gateway_attach",
    "start_session_owner": "agent_runtime.serve.lifecycle.gateway_attach",
    "refuse_door_line": "agent_runtime.serve.socket.serve_socket.server",
    "register_serve_instance": "agent_runtime.serve.registry.instance_row",
    "reject": "agent_runtime.serve.socket.serve_socket.handshake",
    "REJECT_BAD_PROOF": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_DEVICE_ACCOUNT_UNBOUND": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_DRAINING": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_EXTERNAL_ACCESS_OFF": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_HANDSHAKE_THROTTLED": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_HELLO_MALFORMED": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_HELLO_REQUIRED": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_HELLO_TIMEOUT": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_HELLO_TOO_LONG": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_RATE_LIMITED": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_REVERSE_LANE_ABSENT": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_REVERSE_LANE_REFUSED": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_TOO_MANY_CONNECTIONS": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "REJECT_TOO_MANY_PENDING": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "relay_argv": "agent_runtime.serve.socket.serve_socket.cli_route",
    "lent_local_model": "agent_runtime.serve.socket.serve_socket.cli_route",
    "lent_turn_token": "agent_runtime.serve.socket.serve_socket.cli_route",
    "RelayKind": "agent_runtime.serve.socket.serve_socket.cli_route",
    "release_all": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "release_peer_directory": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "resolve_socket_target": "agent_runtime.serve.socket.serve_socket.target",
    "serve_auth": "agent_runtime.serve.registry.serve_auth",
    "SERVE_AUTH_TOKEN_FILENAME": "agent_runtime.serve.registry.serve_files",
    "serve_auth_token_path": "agent_runtime.serve.registry.serve_auth",
    "serve_ended_path": "agent_runtime.serve.registry.end_records",
    "SERVE_ENDED_RETENTION": "agent_runtime.serve.registry.end_records",
    "another_serve_is_live": "agent_runtime.serve.registry.serve_listing",
    "list_serve_instances": "agent_runtime.serve.registry.serve_listing",
    "serve_instances_dir": "agent_runtime.serve.registry.serve_listing",
    "serve_instance_path": "agent_runtime.serve.registry.instance_row",
    "serve_peer_directory_subscriptions": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "SERVE_REGISTRY_PRUNED_EVENT": "agent_runtime.serve.registry.prune",
    "serve_socket": "agent_runtime.serve.socket.serve_socket",
    "serve_starter": "agent_runtime.serve.registry.serve_starter",
    "SERVE_STDERR_HEADER_PREFIX": "agent_runtime.serve.registry.end_records",
    "serve_stderr_log_path": "agent_runtime.serve.registry.end_records",
    "ServeCertificatePinMismatch": "agent_runtime.serve.socket.serve_socket.hello",
    "ServeHelloProtocolError": "agent_runtime.serve.socket.serve_socket.hello",
    "ServeSocketClient": "agent_runtime.serve.socket.serve_socket.client",
    "ServeSocketServer": "agent_runtime.serve.socket.serve_socket.server",
    "SOCKET_HOST": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_LOCK_DRAIN_POLL_SECONDS": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_LOCK_DRAIN_WAIT_SECONDS": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "socket_lock_path": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "socket_owner_path": "agent_runtime.serve.registry.serve_discovery",
    "SOCKET_OWNER_SPAWN_TOKEN_ENV": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_OWNER_SPAWN_TOKEN_KEY": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SocketOwnerLock": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "subscribe_peer_directory": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "unregister_serve_instance": "agent_runtime.serve.registry.instance_row",
    "verify_hello_proof": "agent_runtime.serve.socket.serve_socket.hello",
    "write_serve_ended": "agent_runtime.serve.registry.end_records",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
