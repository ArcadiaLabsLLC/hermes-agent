"""The serve: the long-running Hermes process Eternia talks to (fork feature ``serve``): its socket, its named calls and pushes, who may call what, which serves are running and its stream to subscribers.

The door of the fork feature ``serve``: upstream code and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Its part folders:

- ``registry/``: which serves run on this root, who started them, their secret and boot timeline.
- ``socket/``: one durable socket per runtime root (``serve_socket/``), its subscriptions, request control and pushes: ``list_changes`` (``runtime.lists.changed``: tells a subscribed Eternia which list moved, so it re-reads only that list) and ``instance_push`` (``runtime.persona.instance.changed``: pushes an agent's working state to the connections watching its workspace); the whole-frame stream (``serve_stream_hub``, ``stream/``, ``stream_resume``) still sits beside the feature, flat.
- ``lifecycle/``: reconciles one local runtime root and reports the authenticated boot or replaces it on request (``serve_lifecycle/``).

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_disable_nagle": "agent_runtime.serve.socket.serve_socket.admit",
    "_LineReader": "agent_runtime.serve.socket.serve_socket.wire",
    "_LineTooLong": "agent_runtime.serve.socket.serve_socket.wire",
    "_owner_pid_alive": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "another_serve_is_live": "agent_runtime.serve.registry.serve_registry",
    "AuthenticatedRequestReader": "agent_runtime.serve.socket.serve_socket.chat_frames",
    "boot_starter_pid": "agent_runtime.serve.registry.serve_starter",
    "boot_timeline": "agent_runtime.serve.registry.boot_timeline",
    "BootTimeline": "agent_runtime.serve.registry.boot_timeline",
    "CALL_DOOR_FILENAME": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "call_door_path": "agent_runtime.serve.socket.serve_socket.server",
    "CLASSIFICATION_LIVE": "agent_runtime.serve.registry.serve_registry",
    "CLASSIFICATION_STALE_DEAD_PID": "agent_runtime.serve.registry.serve_registry",
    "CLASSIFICATION_STALE_RECYCLED_PID": "agent_runtime.serve.registry.serve_registry",
    "CLASSIFICATION_UNKNOWN": "agent_runtime.serve.registry.serve_registry",
    "classify_serve_instance": "agent_runtime.serve.registry.serve_registry",
    "ConnectionAdmitter": "agent_runtime.serve.socket.serve_socket.admit",
    "default_process_probe": "agent_runtime.serve.registry.serve_registry",
    "DISCUSSION_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "DISCUSSION_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "ensure_token": "agent_runtime.serve.registry.serve_auth",
    "FallbackPolicy": "agent_runtime.serve.socket.serve_socket.cli_route",
    "HELLO_CONTRACT_VERSION": "agent_runtime.serve.socket.serve_socket.hello",
    "hello_proof": "agent_runtime.serve.socket.serve_socket.hello",
    "HelloAuthOutcome": "agent_runtime.serve.socket.serve_socket.hello",
    "HelloRateLimiter": "agent_runtime.serve.socket.serve_socket.hello",
    "LENS_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "list_serve_ended": "agent_runtime.serve.registry.serve_registry",
    "list_serve_instances": "agent_runtime.serve.registry.serve_registry",
    "list_serve_stderr_logs": "agent_runtime.serve.registry.serve_registry",
    "ListKind": "agent_runtime.serve.socket.list_changes",
    "LISTS_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "LOCK_OUTCOME_HELD": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "MAX_LINE_BYTES": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "MAX_SERVE_FRAME_BYTES": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "NO_PUSH_LANE": "agent_runtime.serve.socket.serve_office_subscriptions",
    "NONCE_BYTES": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "normalize_office_fold_entities": "agent_runtime.serve.socket.serve_office_subscriptions",
    "normalize_office_subscribe_reason": "agent_runtime.serve.socket.serve_office_subscriptions",
    "OFFICE_FOLD_ENTITIES": "agent_runtime.serve.socket.serve_office_subscriptions",
    "OFFICE_PATCH_METHOD": "agent_runtime.serve.socket.serve_office_subscriptions",
    "office_patch_sink": "agent_runtime.serve.socket.serve_office_subscriptions",
    "OFFICE_RESYNC_METHOD": "agent_runtime.serve.socket.serve_office_subscriptions",
    "OFFICE_SUBSCRIBE_METHOD": "agent_runtime.serve.socket.serve_office_subscriptions",
    "office_subscription_key": "agent_runtime.serve.socket.serve_office_subscriptions",
    "OFFICE_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_office_subscriptions",
    "open_serve_stderr_log": "agent_runtime.serve.registry.serve_registry",
    "parse_request_line": "agent_runtime.serve.socket.serve_socket.wire",
    "PEER_DIRECTORY_SUBSCRIPTIONS": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "PERSONA_INSTANCE_CHANGED_METHOD": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "ProcessProbe": "agent_runtime.serve.registry.serve_registry",
    "prune_serve_ended": "agent_runtime.serve.registry.serve_registry",
    "prune_stale_serve_instances": "agent_runtime.serve.registry.serve_registry",
    "publish_instance_change": "agent_runtime.serve.socket.instance_push",
    "publish_list_change": "agent_runtime.serve.socket.list_changes",
    "PUSH_LANE_DRAINING": "agent_runtime.serve.socket.serve_office_subscriptions",
    "raise_if_request_cancelled": "agent_runtime.serve.socket.request_control",
    "read_loop": "agent_runtime.serve.socket.serve_socket.handshake",
    "read_serve_ended": "agent_runtime.serve.registry.serve_registry",
    "read_socket_owner": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "read_token": "agent_runtime.serve.registry.serve_auth",
    "recover_serve": "agent_runtime.serve.lifecycle.serve_lifecycle.recovery",
    "refuse_door_line": "agent_runtime.serve.socket.serve_socket.server",
    "register_serve_instance": "agent_runtime.serve.registry.serve_registry",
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
    "RelayKind": "agent_runtime.serve.socket.serve_socket.cli_route",
    "release_all": "agent_runtime.serve.socket.serve_workspace_subscriptions",
    "release_peer_directory": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "request_cancel_scope": "agent_runtime.serve.socket.request_control",
    "request_cancelled": "agent_runtime.serve.socket.request_control",
    "RequestCancelled": "agent_runtime.serve.socket.request_control",
    "resolve_socket_target": "agent_runtime.serve.socket.serve_socket.target",
    "serve_auth": "agent_runtime.serve.registry.serve_auth",
    "serve_auth_token_path": "agent_runtime.serve.registry.serve_auth",
    "serve_ended_path": "agent_runtime.serve.registry.serve_registry",
    "SERVE_ENDED_RETENTION": "agent_runtime.serve.registry.serve_registry",
    "SERVE_ENDED_SUFFIX": "agent_runtime.serve.registry.serve_registry",
    "serve_instance_path": "agent_runtime.serve.registry.serve_registry",
    "serve_instances_dir": "agent_runtime.serve.registry.serve_registry",
    "serve_office_subscriptions": "agent_runtime.serve.socket.serve_office_subscriptions",
    "serve_peer_directory_subscriptions": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "serve_registry": "agent_runtime.serve.registry.serve_registry",
    "SERVE_REGISTRY_PRUNED_EVENT": "agent_runtime.serve.registry.serve_registry",
    "serve_socket": "agent_runtime.serve.socket.serve_socket",
    "serve_starter": "agent_runtime.serve.registry.serve_starter",
    "SERVE_STDERR_HEADER_PREFIX": "agent_runtime.serve.registry.serve_registry",
    "serve_stderr_log_path": "agent_runtime.serve.registry.serve_registry",
    "SERVE_STDERR_SUFFIX": "agent_runtime.serve.registry.serve_registry",
    "ServeCertificatePinMismatch": "agent_runtime.serve.socket.serve_socket.hello",
    "ServeHelloProtocolError": "agent_runtime.serve.socket.serve_socket.hello",
    "ServeSocketClient": "agent_runtime.serve.socket.serve_socket.client",
    "ServeSocketServer": "agent_runtime.serve.socket.serve_socket.server",
    "SOCKET_HOST": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_LOCK_DRAIN_POLL_SECONDS": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_LOCK_DRAIN_WAIT_SECONDS": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_LOCK_FILENAME": "agent_runtime.install_roots.paths",
    "socket_lock_path": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "SOCKET_OWNER_FILENAME": "agent_runtime.install_roots.paths",
    "socket_owner_path": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "SOCKET_OWNER_SPAWN_TOKEN_ENV": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SOCKET_OWNER_SPAWN_TOKEN_KEY": "agent_runtime.serve.socket.serve_socket.vocabulary",
    "SocketOwnerLock": "agent_runtime.serve.socket.serve_socket.owner_lock",
    "subscribe_peer_directory": "agent_runtime.serve.socket.serve_peer_directory_subscriptions",
    "SUBSCRIBE_REASON_MAX_CHARS": "agent_runtime.serve.socket.serve_office_subscriptions",
    "SubscribeOutcome": "agent_runtime.serve.socket.serve_office_subscriptions",
    "unregister_serve_instance": "agent_runtime.serve.registry.serve_registry",
    "verify": "agent_runtime.serve.registry.serve_auth",
    "verify_hello_proof": "agent_runtime.serve.socket.serve_socket.hello",
    "write_serve_ended": "agent_runtime.serve.registry.serve_registry",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
