"""The bundle closure walk's name tables: imports made by name from a table the AST walk cannot read.

Split out of ``scripts/bundle_profile_closure.py`` (W0-G1 size ceiling, lane w1219at-hmreds 2026-12-19); the
walk there reads them, and ``tests/scripts/test_bundle_profile_closure.py`` holds them to the tables themselves.
"""

from __future__ import annotations

#: Imports a registry makes BY NAME, from a table the AST walk cannot read: importer -> targets.
#: The plugin context's ``register_<kind>_provider`` methods import their registry and base class
#: (``hermes_cli.plugins._SCOPED_PROVIDER_REGISTRARS``); the secret-source registry imports its
#: bundled sources (``agent.secret_sources.registry._BUILTIN_SOURCES``); the transport registry imports
#: each provider dialect's transport by name (``agent.transports._TRANSPORT_MODULES``) — left out, a
#: phone shipped no ``agent.transports.anthropic`` and every Claude turn died on ``None.build_kwargs``
#: (RT-FU-A-PHONE-BUNDLE-SHIPS-EVERY-PROVIDER-TRANSPORT). A kept importer keeps its
#: targets — lazy edges, so a switched-off target is recorded like any lazy import into one.
#: ``tests/scripts/test_bundle_profile_closure.py`` holds this to the tables themselves, read at
#: run time.
DYNAMIC_IMPORTS: dict[str, tuple[str, ...]] = {
    "hermes_cli.plugins": (
        "agent.image_gen_registry", "agent.image_gen_provider",
        "agent.video_gen_registry", "agent.video_gen_provider",
        "agent.web_search_registry", "agent.web_search_provider",
        "agent.browser_registry", "agent.browser_provider",
        "agent.terminal_env_registry", "agent.terminal_env_provider",
        "agent.secret_sources.registry", "agent.secret_sources.base",
        "agent.tts_registry", "agent.tts_provider",
        "agent.transcription_registry", "agent.transcription_provider",
        "agent.delegation_registry", "agent.delegation_provider",
        "agent.vault_backend_registry", "agent.vault_backends.base",
        "agent.browser_page_registry", "agent.browser_page_backend",
    ),
    "agent.secret_sources.registry": (
        "agent.secret_sources.bitwarden", "agent.secret_sources.onepassword", "agent.secret_sources.command",
    ),
    "agent.transports": (
        "agent.transports.anthropic", "agent.transports.codex", "agent.transports.chat_completions",
        "agent.transports.bedrock",
    ),
}


#: Every first-party PEP 562 facade with a hand-written ``__getattr__`` that imports a module named in a
#: table -> the attribute holding that table (``name -> module``). A ``lazy_door`` facade is not listed: the
#: walk finds each one and reads its table off its ``__getattr__`` (:func:`lazy_door_tables`), since ten
#: doors left out of a hand list shipped a phone with no ``agent_runtime.runtime_config.schema``. A table
#: value is an absolute module, a relative one (``.config``), a bare submodule of the facade (``binaries``)
#: or ``<module>:<attr>``. ``tests/scripts/test_bundle_profile_closure.py`` holds that every module defining
#: such a ``__getattr__`` is read. Only ``pm`` was read before
#: RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS, so ``tools.connectors.dispatch``, which
#: every tool call imports through its facade (upstream ``model_tools._execute_tool``), never shipped
#: on the phone and every tool call there failed.
FACADE_TABLES = {
    "pm": "_HOME",
    "tools.connectors": "_LAZY_EXPORTS",
    "gateway": "_EXPORTS",
    "hermes_cli.local_runtime": "_SOURCE",
    "hermes_cli.fork_install": "_EXPORTS",
    "hermes_cli.fork_postinstall": "_EXPORTS",
    "hermes_cli.fork_update": "_EXPORTS",
    "agent_runtime.upstream_doors": "_LAZY_EXPORTS",
    "hermes_cli.cloud_agents": "_SURFACE",
    "tools.builtin.files": "_LAZY_EXPORTS",
    "tools.mcp": "_EXPORTS",
    "tools.mcp.auth": "_EXPORTS",
}


#: Facades the walk does not read, and why.
FACADES_NOT_READ = {
    "hermes_cli.main": "the old updaters' frozen surface: only an installed updater reads it, from outside "
                       "the bundle, and importing hermes_cli.main to read the table loads the whole CLI",
}

#: PEP 562 facades with no name table: the first access to a public name imports every PUBLIC module under
#: the package (no dotted part below it starts with ``_``), found by a directory scan on disk. The walk
#: follows the same scan over its index (:func:`scanned_modules`) as lazy edges: the scan runs on the first
#: name access, never at import. Upstream v0.23.6's ``persistence.sqlite`` registers each repository
#: (``conversation.sessions``, …) only in that scan; a wheel staged from the static closure left them out
#: and every phone turn failed on ``'SQLiteStore' object has no attribute 'sessions'``. A profile switches
#: off only private ``persistence.sqlite`` modules (bundled-phone: ``admin._lost_and_found``), which the
#: scan skips.
SCANNED_FACADES = frozenset({"persistence.sqlite"})
