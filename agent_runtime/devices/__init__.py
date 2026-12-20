"""Your devices together: pairing them with this install, the installs they pair with, and their media.

The door of the fork feature ``devices``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Pairing and access
- ``gateway_pairing_codes``: the pairing-code discipline both gateway ceremonies share.
- ``serve_gateway_auth/``: per-device credentials for the gateway listener (pair, verify, revoke).
- ``gateway_identity``: this root's install identity, minted at boot and presented.
- ``gateway_report``: Builds the install and listener facts the gateway identity RPC and CLI both answer with.
- ``locations``: Names where this install's gateway record lives under a store root: ``gateway/install.json`` and its
  folder.
- ``gateway_tls``: the self-signed per-install certificate the listener wraps itself in.
- ``gateway_access``: the "Allow access" fact, read at call time.
- ``gateway_listen_setting``: the narrow writes of the listen pair and the "Allow access" flag.
- ``gateway_endpoints/``: where another install should dial this one (addresses, candidates, routes).
- ``hello_address``: which machine and namespace a hello comes from and a ``hello_ok`` answers from.

Paired installs
- ``gateway_peers/``: per-peer credentials and their cache (pair, join, verify, revoke); the dial is ``peer_calls``'.
- ``gateway_targets``: which paired install a ref names.
- ``gateway_announce``: telling paired installs what changed here.
- ``gateway_capabilities``: what this build can do on the peer lane.
- ``peer_directory``: what a paired install may look at here (the roster, one thread's tail).
- ``peer_chat_cancel``: stopping a turn a paired install asked this one to run.
- ``serve_gateway_peers_rpc``: the peer directory as the serve's own Eternia reads it, and each change as a notification.
- ``gateway_verbs/``: the gateway verbs both doors run (``introduce``, ``peers join``, ``peers revoke``, ``devices
  list``), each answering its envelope or raising ``GatewayVerbRefused``, and the refusal taxonomy they share.

Media across devices
- ``media_handles/``: chat media as content handles (grammar, declarations, mint, scope, remote rows, context-file save).
- ``media_proxy``: fetching one artifact's bytes from a paired install, verified.
- ``media_cache``: the proxy cache for cross-install media.

The surface is exported lazily (PEP 562, :func:`agent_runtime.vocabulary.lazy_door.lazy_door`): the serve, its socket and
the agent-chat tools import this door while device modules import them, so eager submodule imports here would close
an import cycle. A name is resolved from its module on every read, so a test that replaces a name on its own module
is what every caller of the door gets.
"""

from agent_runtime.vocabulary import (

#: The door itself holds only a name table; it imports nothing but the lazy-door helper (models).
    lazy_door,
)
__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "CREDENTIAL_TTL_SECONDS_INTRODUCED": "agent_runtime.devices.serve_gateway_auth",
    "ContextFileRefusal": "agent_runtime.devices.media_handles.save",
    "ContextFileSaved": "agent_runtime.devices.media_handles.save",
    "DIAL_LOCAL_POLICY": "agent_runtime.devices.gateway_endpoints",
    "DIAL_UNREACHABLE": "agent_runtime.devices.gateway_endpoints",
    "DeviceCredential": "agent_runtime.devices.serve_gateway_auth",
    "FILE_DECLARATION_PREFIX": "agent_runtime.devices.media_handles.grammar",
    "GATEWAY_CAPABILITIES": "agent_runtime.devices.gateway_capabilities",
    "gateway_dir": "agent_runtime.devices.locations",
    "GATEWAY_DIRNAME": "agent_runtime.devices.locations",
    "GatewayListenReason": "agent_runtime.devices.gateway_listen_setting",
    "endpoints_for_listener": "agent_runtime.devices.gateway_endpoints",
    "published_endpoint": "agent_runtime.devices.gateway_endpoints",
    "gateway_install_row": "agent_runtime.devices.gateway_report",
    "gateway_identity_error": "agent_runtime.devices.gateway_report",
    "GatewayListenRefused": "agent_runtime.devices.gateway_listen_setting",
    "HANDLE_RE": "agent_runtime.devices.media_handles.grammar",
    "HELLO_MACHINE_ID": "agent_runtime.devices.hello_address",
    "HELLO_MACHINE_MISMATCH": "agent_runtime.devices.hello_address",
    "HELLO_NAMESPACE": "agent_runtime.devices.hello_address",
    "HELLO_NAMESPACE_MISMATCH": "agent_runtime.devices.hello_address",
    "INSTALL_RECORD_FILENAME": "agent_runtime.devices.locations",
    "install_record_path": "agent_runtime.devices.locations",
    "LOCAL_POLICY_SENTENCE": "agent_runtime.devices.gateway_endpoints",
    "MAX_CANDIDATE_ENDPOINTS": "agent_runtime.devices.gateway_endpoints.addresses",
    "MAX_FETCH_BYTES": "agent_runtime.devices.media_handles.grammar",
    "MEDIA_TYPES": "agent_runtime.devices.media_handles.grammar",
    "MediaArtifact": "agent_runtime.devices.media_handles.artifacts",
    "MediaRefusal": "agent_runtime.devices.media_handles.artifacts",
    "OPERATOR_FILES_DIRNAME": "agent_runtime.devices.media_handles.grammar",
    "OPERATOR_FILE_EXTENSIONS": "agent_runtime.devices.media_handles.grammar",
    "PEER_CANCEL_OUTCOMES": "agent_runtime.devices.peer_chat_cancel",
    "PEER_DIRECTORY_CHANGED_METHOD": "agent_runtime.devices.serve_gateway_peers_rpc",
    "PEER_DIRECTORY_CONTRACT": "agent_runtime.devices.serve_gateway_peers_rpc",
    "PEER_REQUESTED_BY_PREFIX": "agent_runtime.devices.gateway_peers.models",
    "PEER_THREAD_CONTRACT": "agent_runtime.devices.peer_directory",
    "PeerCredential": "agent_runtime.devices.gateway_peers",
    "REASON_ACCESS_OFF": "agent_runtime.devices.gateway_access",
    "REASON_ARTIFACT_TOO_LARGE": "agent_runtime.devices.media_handles.grammar",
    "REASON_CONVERSATION_OWNER_CHANGED": "agent_runtime.devices.media_handles.grammar",
    "REASON_HANDLE_INVALID": "agent_runtime.devices.media_handles.grammar",
    "REASON_MACHINE_NOT_PAIRED": "agent_runtime.devices.gateway_targets",
    "REASON_UNKNOWN_HANDLE": "agent_runtime.devices.media_handles.grammar",
    "REASON_UNKNOWN_INSTALL": "agent_runtime.devices.gateway_targets",
    "RemoteMediaArtifact": "agent_runtime.devices.media_handles.artifacts",
    "SOURCE_CONFIG": "agent_runtime.devices.gateway_endpoints",
    "SOURCE_LIVE": "agent_runtime.devices.gateway_endpoints",
    "SOURCE_NOT_LISTENING": "agent_runtime.devices.gateway_endpoints",
    "SOURCE_UNKNOWN": "agent_runtime.devices.gateway_endpoints",
    "StoreRefusal": "agent_runtime.devices.serve_gateway_auth",
    "TargetRefusal": "agent_runtime.devices.gateway_targets",
    "WILDCARD_HOSTS": "agent_runtime.devices.gateway_endpoints.addresses",
    "add_peer_event_listener": "agent_runtime.devices.gateway_peers.events",
    "announce_in_background": "agent_runtime.devices.gateway_announce",
    "announce_roster_changed": "agent_runtime.devices.gateway_announce",
    "announce_to_peers": "agent_runtime.devices.gateway_announce",
    "answer_address_refusal": "agent_runtime.devices.hello_address",
    "apply_peer_announce": "agent_runtime.devices.gateway_peers",
    "build_media_scope": "agent_runtime.devices.media_handles.scope",
    "cache_peer_hello": "agent_runtime.devices.gateway_peers",
    "cache_peer_roster": "agent_runtime.devices.gateway_peers",
    "call_lane_proof": "agent_runtime.devices.serve_gateway_auth.proof",
    "call_lane_proof_from_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "cancel_peer_turn": "agent_runtime.devices.peer_chat_cancel",
    "candidate_endpoints": "agent_runtime.devices.gateway_endpoints",
    "classify_dial_error": "agent_runtime.devices.gateway_endpoints",
    "clean_display_name": "agent_runtime.devices.gateway_identity",
    "clean_machine_id": "agent_runtime.devices.hello_address",
    "decode_device": "agent_runtime.devices.serve_gateway_auth.store",
    "device_proof": "agent_runtime.devices.serve_gateway_auth",
    "device_store_path": "agent_runtime.devices.serve_gateway_auth",
    "decode_client_scope": "agent_runtime.devices.serve_gateway_auth.store",
    "phone_account": "agent_runtime.devices.serve_gateway_auth.store",
    "device_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "dial_host": "agent_runtime.devices.gateway_endpoints",
    "drop_session_remote_callers": "agent_runtime.devices.gateway_access",
    "ensure_certificate": "agent_runtime.devices.gateway_tls",
    "ensure_install_identity": "agent_runtime.devices.gateway_identity",
    "fetch_remote_artifact": "agent_runtime.devices.media_proxy",
    "gateway_access_allowed": "agent_runtime.devices.gateway_access",
    "gateway_listen_config": "agent_runtime.devices.gateway_endpoints.candidates",
    "grant_dial_proof": "agent_runtime.devices.serve_gateway_auth.proof",
    "grant_dial_proof_from_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "handle_for_bytes": "agent_runtime.devices.media_handles.grammar",
    "hello_address_refusal": "agent_runtime.devices.hello_address",
    "hello_fields": "agent_runtime.devices.hello_address",
    "install_address": "agent_runtime.devices.hello_address",
    "installs_hud_block": "agent_runtime.devices.peer_directory",
    "is_remote_user": "agent_runtime.devices.gateway_access",
    "list_devices": "agent_runtime.devices.serve_gateway_auth",
    "list_peers": "agent_runtime.devices.gateway_peers",
    "listener_endpoint": "agent_runtime.devices.gateway_endpoints",
    "lookup_device": "agent_runtime.devices.serve_gateway_auth",
    "lookup_peer": "agent_runtime.devices.gateway_peers",
    "mint_pairing_code": "agent_runtime.devices.serve_gateway_auth",
    "mint_peer_code": "agent_runtime.devices.gateway_peers",
    "mint_reply_media": "agent_runtime.devices.media_handles.mint",
    "note_device_seen": "agent_runtime.devices.serve_gateway_auth",
    "note_dial_result": "agent_runtime.devices.gateway_peers",
    "note_peer_seen": "agent_runtime.devices.gateway_peers",
    "note_peer_store_read": "agent_runtime.devices.gateway_peers",
    "own_namespace": "agent_runtime.devices.hello_address",
    "pairing_store_path": "agent_runtime.devices.serve_gateway_auth",
    "parse_media_declaration": "agent_runtime.devices.media_handles.declarations",
    "peer_directory_change": "agent_runtime.devices.serve_gateway_peers_rpc",
    "peer_directory_rows": "agent_runtime.devices.serve_gateway_peers_rpc",
    "peer_proof": "agent_runtime.devices.gateway_peers",
    "peer_roster": "agent_runtime.devices.peer_directory",
    "peer_roster_projection": "agent_runtime.devices.peer_directory",
    "peer_store_path": "agent_runtime.devices.gateway_peers",
    "peer_store_revision": "agent_runtime.devices.gateway_peers",
    "peer_store_root": "agent_runtime.devices.gateway_targets",
    "prune_revoked_devices": "agent_runtime.devices.serve_gateway_auth",
    "read_artifact_bytes": "agent_runtime.devices.media_handles.scope",
    "read_certificate": "agent_runtime.devices.gateway_tls",
    "read_chat_lane_tail": "agent_runtime.devices.peer_directory",
    "read_devices": "agent_runtime.devices.serve_gateway_auth.store",
    "read_install_identity": "agent_runtime.devices.gateway_identity",
    "read_peer_cache": "agent_runtime.devices.gateway_peers",
    "read_peer_directory": "agent_runtime.devices.serve_gateway_peers_rpc",
    "read_peer_media": "agent_runtime.devices.media_handles.scope",
    "receive_peer_announce": "agent_runtime.devices.gateway_announce",
    "record_peer": "agent_runtime.devices.gateway_peers",
    "redeem_pairing_code": "agent_runtime.devices.serve_gateway_auth",
    "redeem_peer_code": "agent_runtime.devices.gateway_peers",
    "resolve_far_target_scope": "agent_runtime.devices.peer_directory",
    "resolve_handle": "agent_runtime.devices.media_handles.scope",
    "resolve_install_ref": "agent_runtime.devices.gateway_targets",
    "resolve_media_handle": "agent_runtime.devices.media_handles.scope",
    "reverse_lane_proof": "agent_runtime.devices.serve_gateway_auth.proof",
    "reverse_proof_from_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "revoke_device": "agent_runtime.devices.serve_gateway_auth",
    "revoke_peer": "agent_runtime.devices.gateway_peers",
    "save_context_file": "agent_runtime.devices.media_handles.save",
    "verified_gateway_tls": "agent_runtime.devices.gateway_tls",
    "server_ssl_context": "agent_runtime.devices.gateway_tls",
    "set_display_name": "agent_runtime.devices.gateway_identity",
    "read_gateway_boot_setting": "agent_runtime.devices.gateway_listen_setting",
    "set_gateway_access": "agent_runtime.devices.gateway_listen_setting",
    "set_gateway_listen": "agent_runtime.devices.gateway_listen_setting",
    "stdlib_ssl_context": "agent_runtime.devices.gateway_tls",
    "stored_peer_verifier": "agent_runtime.devices.gateway_peers",
    "unusable_reason": "agent_runtime.devices.gateway_peers",
    "usable_peers": "agent_runtime.devices.gateway_peers",
    "verify_device_proof": "agent_runtime.devices.serve_gateway_auth",
    "verify_peer_proof": "agent_runtime.devices.gateway_peers",
    "with_capabilities": "agent_runtime.devices.gateway_capabilities",
    "GatewayVerbRefused": "agent_runtime.devices.gateway_verbs.refusals",
    "GRANT_PAYLOAD_KEYS": "agent_runtime.devices.gateway_verbs.refusals",
    "GRANT_PAYLOAD_MAX_BYTES": "agent_runtime.devices.gateway_verbs.refusals",
    "JoinPinMismatch": "agent_runtime.devices.gateway_verbs.refusals",
    "LISTENER_OFF_SENTENCE": "agent_runtime.devices.gateway_verbs.refusals",
    "NO_DIAL_HOST_SENTENCE": "agent_runtime.devices.gateway_verbs.refusals",
    "REFUSAL_CODES": "agent_runtime.devices.gateway_verbs.refusals",
    "STORE_WRITE_REASONS": "agent_runtime.devices.gateway_verbs.refusals",
    "gateway_devices_list": "agent_runtime.devices.gateway_verbs.devices_list",
    "gateway_dial_target": "agent_runtime.devices.gateway_verbs.refusals",
    "gateway_install_and_certificate": "agent_runtime.devices.gateway_verbs.refusals",
    "gateway_introduce": "agent_runtime.devices.gateway_verbs.introduce",
    "gateway_peers_join": "agent_runtime.devices.gateway_verbs.join",
    "gateway_peers_revoke": "agent_runtime.devices.gateway_verbs.peers_revoke",
    "store_refusal": "agent_runtime.devices.gateway_verbs.refusals",
}

__all__ = sorted(_LAZY_EXPORTS)

__layer__ = "models"

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
