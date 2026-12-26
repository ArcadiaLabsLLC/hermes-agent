"""Your devices together: pairing them with this install, and the installs they pair with.

The door of the fork feature ``devices``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Pairing and access
- ``gateway_pairing_codes``: the pairing-code discipline both gateway ceremonies share.
- ``serve_gateway_auth/``: per-device credentials for the gateway listener (pair, verify, revoke).
- ``standing``: whether a paired caller's row still stands, read on every call after its hello.
- ``removal``: removing a paired device takes its rows and its lines together.
- ``device_goals``: a goal a device set on a chat stops with the device.
- ``left_waiting``: what a removed device left waiting on the session owner stays waiting until a person says so.
- ``locations``: where the devices and peers stores live under a store root (``gateway/``).
- ``gateway_report``: Builds the install and listener facts the gateway identity RPC and CLI both answer with, and
  the greetings' ``install`` block (the install identity record itself is ``install_roots``').
- ``gateway_tls``: the self-signed per-install certificate the listener wraps itself in.
- ``gateway_access``: the "Allow access" fact, read at call time.
- ``gateway_listen_setting``: the narrow writes of the listen pair and the "Allow access" flag.
- ``gateway_endpoints/``: where another install should dial this one (addresses, candidates, routes).
- ``hello_address``: which machine and namespace a hello comes from and a ``hello_ok`` answers from.
- ``own_account``: which account this namespace belongs to, and whether a caller is proven to be on it.
- ``device_copies``: the copies this computer keeps of the agents and chats on its owner's phones.

Paired installs
- ``gateway_peers/``: per-peer credentials and their cache (pair, join, verify, revoke); the dial is ``peer_calls``'.
- ``gateway_targets``: which paired install a ref names.
- ``gateway_announce``: telling paired installs what changed here.
- ``gateway_capabilities``: what this build can do on the peer lane.
- ``peer_directory``: what a paired install may look at here (the roster, one thread's tail).
- ``serve_gateway_peers_rpc``: the peer directory as the serve's own Eternia reads it, and each change as a notification.
- ``gateway_verbs/``: the gateway verbs both doors run (``introduce``, ``peers join``, ``peers revoke``, ``devices
  list``, ``devices remove``), each answering its envelope or raising ``GatewayVerbRefused``, and the refusal taxonomy they share.

The surface is exported lazily (PEP 562, :func:`agent_runtime.vocabulary.lazy_doors.lazy_door`): the serve, its socket and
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
    "DIAL_LOCAL_POLICY": "agent_runtime.devices.gateway_endpoints",
    "DIAL_UNREACHABLE": "agent_runtime.devices.gateway_endpoints",
    "DeviceCredential": "agent_runtime.devices.serve_gateway_auth",
    "GATEWAY_CAPABILITIES": "agent_runtime.devices.gateway_capabilities",
    "GatewayListenReason": "agent_runtime.devices.gateway_listen_setting",
    "endpoints_for_listener": "agent_runtime.devices.gateway_endpoints",
    "published_endpoint": "agent_runtime.devices.gateway_endpoints",
    "gateway_install_row": "agent_runtime.devices.gateway_report",
    "install_frame_block": "agent_runtime.devices.gateway_report",
    "gateway_dir": "agent_runtime.devices.locations",
    "gateway_identity_error": "agent_runtime.devices.gateway_report",
    "GatewayListenRefused": "agent_runtime.devices.gateway_listen_setting",
    "HELLO_MACHINE_ID": "agent_runtime.devices.hello_address",
    "HELLO_MACHINE_MISMATCH": "agent_runtime.devices.hello_address",
    "HELLO_NAMESPACE": "agent_runtime.devices.hello_address",
    "HELLO_NAMESPACE_MISMATCH": "agent_runtime.devices.hello_address",
    "LOCAL_POLICY_SENTENCE": "agent_runtime.devices.gateway_endpoints",
    "MAX_CANDIDATE_ENDPOINTS": "agent_runtime.devices.gateway_endpoints.addresses",
    "PEER_DIRECTORY_CHANGED_METHOD": "agent_runtime.devices.serve_gateway_peers_rpc",
    "PEER_DIRECTORY_CONTRACT": "agent_runtime.devices.serve_gateway_peers_rpc",
    "PEER_THREAD_CONTRACT": "agent_runtime.devices.peer_directory",
    "PeerCredential": "agent_runtime.devices.gateway_peers",
    "REASON_ACCESS_OFF": "agent_runtime.devices.gateway_access",
    "REASON_MACHINE_NOT_PAIRED": "agent_runtime.devices.gateway_targets",
    "REASON_UNKNOWN_INSTALL": "agent_runtime.devices.gateway_targets",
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
    "roster_moved": "agent_runtime.devices.gateway_announce",
    "announce_to_peers": "agent_runtime.devices.gateway_announce",
    "answer_address_refusal": "agent_runtime.devices.hello_address",
    "apply_peer_announce": "agent_runtime.devices.gateway_peers",
    "cache_peer_hello": "agent_runtime.devices.gateway_peers",
    "cache_peer_roster": "agent_runtime.devices.gateway_peers",
    "call_lane_proof": "agent_runtime.devices.serve_gateway_auth.proof",
    "call_lane_proof_from_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "check_proof": "agent_runtime.devices.serve_gateway_auth",
    "classify_dial_error": "agent_runtime.devices.gateway_endpoints",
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
    "gateway_access_allowed": "agent_runtime.devices.gateway_access",
    "gateway_listen_config": "agent_runtime.devices.gateway_endpoints.candidates",
    "grant_dial_proof": "agent_runtime.devices.serve_gateway_auth.proof",
    "grant_dial_proof_from_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "hello_address_refusal": "agent_runtime.devices.hello_address",
    "hello_fields": "agent_runtime.devices.hello_address",
    "install_address": "agent_runtime.devices.hello_address",
    "installs_hud_block": "agent_runtime.devices.peer_directory",
    "account_signed_in_here": "agent_runtime.devices.own_account",
    "every_device_is_on_own_account": "agent_runtime.devices.own_account",
    "is_namespace_account": "agent_runtime.devices.own_account",
    "own_account_scope": "agent_runtime.devices.own_account",
    "turn_is_on_own_account": "agent_runtime.devices.own_account",
    "is_remote_user": "agent_runtime.devices.gateway_access",
    "list_devices": "agent_runtime.devices.serve_gateway_auth",
    "list_peers": "agent_runtime.devices.gateway_peers",
    "listener_endpoint": "agent_runtime.devices.gateway_endpoints",
    "lookup_device": "agent_runtime.devices.serve_gateway_auth",
    "lookup_peer": "agent_runtime.devices.gateway_peers",
    "mint_pairing_code": "agent_runtime.devices.serve_gateway_auth",
    "mint_peer_code": "agent_runtime.devices.gateway_peers",
    "note_device_seen": "agent_runtime.devices.serve_gateway_auth",
    "note_dial_result": "agent_runtime.devices.gateway_peers",
    "note_peer_seen": "agent_runtime.devices.gateway_peers",
    "note_peer_store_read": "agent_runtime.devices.gateway_peers",
    "on_own_account": "agent_runtime.devices.own_account",
    "COPY_PIECE_BYTES": "agent_runtime.devices.device_copies",
    "DeviceCopyRefused": "agent_runtime.devices.device_copies",
    "delete_copy": "agent_runtime.devices.device_copies",
    "finish_copy": "agent_runtime.devices.device_copies",
    "list_copies": "agent_runtime.devices.device_copies",
    "put_piece": "agent_runtime.devices.device_copies",
    "read_piece": "agent_runtime.devices.device_copies",
    "OWN_PACK": "agent_runtime.devices.device_copies",
    "clear_pack": "agent_runtime.devices.device_copies",
    "pack_items": "agent_runtime.devices.device_copies",
    "pack_note": "agent_runtime.devices.device_copies",
    "write_pack_note": "agent_runtime.devices.device_copies",
    "put_file": "agent_runtime.devices.device_copies",
    "put_sources": "agent_runtime.devices.device_copies",
    "MAX_COPY_BYTES": "agent_runtime.devices.device_copies",
    "MAX_FILE_BYTES": "agent_runtime.devices.device_copies",
    "PACK_SPARE_BYTES": "agent_runtime.devices.device_copies",
    "read_pack_piece": "agent_runtime.devices.device_copies",
    "own_namespace": "agent_runtime.devices.hello_address",
    "pairing_store_path": "agent_runtime.devices.serve_gateway_auth",
    "peer_directory_change": "agent_runtime.devices.serve_gateway_peers_rpc",
    "peer_directory_rows": "agent_runtime.devices.serve_gateway_peers_rpc",
    "peer_proof": "agent_runtime.devices.gateway_peers",
    "peer_roster": "agent_runtime.devices.peer_directory",
    "peer_roster_projection": "agent_runtime.devices.peer_directory",
    "peer_store_path": "agent_runtime.devices.gateway_peers",
    "peer_store_revision": "agent_runtime.devices.gateway_peers",
    "peer_store_root": "agent_runtime.devices.gateway_targets",
    "read_certificate": "agent_runtime.devices.gateway_tls",
    "read_chat_lane_tail": "agent_runtime.devices.peer_directory",
    "read_devices": "agent_runtime.devices.serve_gateway_auth.store",
    "read_peer_cache": "agent_runtime.devices.gateway_peers",
    "read_peer_directory": "agent_runtime.devices.serve_gateway_peers_rpc",
    "receive_peer_announce": "agent_runtime.devices.gateway_announce",
    "record_peer": "agent_runtime.devices.gateway_peers",
    "redeem_pairing_code": "agent_runtime.devices.serve_gateway_auth",
    "redeem_peer_code": "agent_runtime.devices.gateway_peers",
    "resolve_far_target_scope": "agent_runtime.devices.peer_directory",
    "resolve_install_ref": "agent_runtime.devices.gateway_targets",
    "reverse_lane_proof": "agent_runtime.devices.serve_gateway_auth.proof",
    "reverse_proof_from_verifier": "agent_runtime.devices.serve_gateway_auth.proof",
    "revoke_device": "agent_runtime.devices.serve_gateway_auth",
    "revoke_peer": "agent_runtime.devices.gateway_peers",
    "verified_gateway_tls": "agent_runtime.devices.gateway_tls",
    "server_ssl_context": "agent_runtime.devices.gateway_tls",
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
    "gateway_devices_remove": "agent_runtime.devices.gateway_verbs.devices_remove",
    "GoneLines": "agent_runtime.devices.removal",
    "add_line_closer": "agent_runtime.devices.removal",
    "computer_label": "agent_runtime.devices.left_waiting",
    "device_label": "agent_runtime.devices.left_waiting",
    "labelled_device": "agent_runtime.devices.left_waiting",
    "note_a_devices_goal": "agent_runtime.devices.device_goals",
    "pause_goals_of_removed_devices": "agent_runtime.devices.device_goals",
    "keep_what_a_removed_device_left_waiting": "agent_runtime.devices.left_waiting",
    "credential_stands": "agent_runtime.devices.standing",
    "current_device": "agent_runtime.devices.standing",
    "device_note": "agent_runtime.devices.standing",
    "noted_device_is_gone": "agent_runtime.devices.standing",
    "remove_device": "agent_runtime.devices.removal",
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
