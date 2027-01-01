"""Hermes on a phone: stand-ins for desktop-only modules, the phone's file tools, TLS trust and native libraries.

The door of the fork feature ``phone``: upstream code, the serve's RPC methods, the gate scripts and every other
fork feature import only the names in ``__all__``; the modules here import one another, never this door. The
phone's embedded entry calls them in this order before anything else imports. Its modules:

- ``authority_stand_ins``: what upstream's session authority imports and a phone does not ship, and its listener
  that binds no port.
- ``file_tools``: a phone agent's file tools: read, search and edit files in the phone's project folders, with no
  process.
- ``native_libs``: the phone's native image libraries, loaded by path before Pillow, on Android only.
- ``tls_trust``: the phone's TLS trust anchors: certifi's bundle, named once, before any HTTPS client exists.
- ``provider_sdk_shim``: the phone's ``openai`` package: the SDK-free client family bound under the SDK's own names.
- ``psutil_stand_in``: the phone's ``psutil``: a process table that is always empty, under psutil's own names.
- ``spawn_stand_ins``: stand-ins for the upstream functions that start a process, in modules the phone needs.
- ``terminal_ui_stand_in``: the phone's ``rich`` and ``prompt_toolkit``: the terminal-UI names upstream imports,
  none of them drawable.

The surface is exported lazily (PEP 562): the modules install import hooks and stand-ins and import upstream code, so
this door loads nothing until a name is read, and the phone entry calls them in order before anything else imports.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "drop_phone_methods": "agent_runtime.phone.spawn_stand_ins",
    "ensure_phone_file_tools": "agent_runtime.phone.file_tools",
    "ensure_phone_tls_trust": "agent_runtime.phone.tls_trust",
    "ensure_provider_sdk_shim": "agent_runtime.phone.provider_sdk_shim",
    "ensure_psutil_stand_in": "agent_runtime.phone.psutil_stand_in",
    "ensure_spawn_stand_ins": "agent_runtime.phone.spawn_stand_ins",
    "ensure_terminal_ui_stand_in": "agent_runtime.phone.terminal_ui_stand_in",
    "file_tools": "agent_runtime.phone.file_tools",
    "fit_the_phone": "agent_runtime.phone.authority_stand_ins",
    "install_authority_stand_ins": "agent_runtime.phone.authority_stand_ins",
    "install_spawn_stand_ins": "agent_runtime.phone.spawn_stand_ins",
    "is_shim": "agent_runtime.phone.provider_sdk_shim",
    "is_spawn_stand_in": "agent_runtime.phone.spawn_stand_ins",
    "listen_in_memory": "agent_runtime.phone.authority_stand_ins",
    "load_phone_native_libs": "agent_runtime.phone.native_libs",
    "native_libs": "agent_runtime.phone.native_libs",
    "PHONE_DROPPED_METHODS": "agent_runtime.phone.spawn_stand_ins",
    "provider_sdk_shim": "agent_runtime.phone.provider_sdk_shim",
    "psutil_stand_in": "agent_runtime.phone.psutil_stand_in",
    "spawn_stand_in_of": "agent_runtime.phone.spawn_stand_ins",
    "SPAWN_STAND_INS": "agent_runtime.phone.spawn_stand_ins",
    "spawn_stand_ins": "agent_runtime.phone.spawn_stand_ins",
    "SpawnNotAvailable": "agent_runtime.phone.spawn_stand_ins",
    "SpawnSeamStale": "agent_runtime.phone.spawn_stand_ins",
    "StandIn": "agent_runtime.phone.spawn_stand_ins",
    "terminal_ui_stand_in": "agent_runtime.phone.terminal_ui_stand_in",
    "tls_trust": "agent_runtime.phone.tls_trust",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
