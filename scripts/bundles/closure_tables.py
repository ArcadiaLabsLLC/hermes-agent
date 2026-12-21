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


#: Every first-party PEP 562 facade whose ``__getattr__`` imports a module named in a table -> the
#: attribute holding that table (``name -> module``). Each facade module is light and lazy by design,
#: so importing it to read its table costs nothing. A table value is an absolute module, a relative
#: one (``.config``), a bare submodule of the facade (``binaries``) or ``<module>:<attr>`` (a plugin
#: door's rename). ``tests/scripts/test_bundle_profile_closure.py`` holds that every module defining
#: such a ``__getattr__`` is named here or in :data:`FACADES_NOT_READ`. Only ``pm`` was read before
#: RT-PHONE-A-PHONE-CALL-REACHES-ONLY-MODULES-ITS-BUNDLE-SHIPS, so ``tools.connectors.dispatch``, which
#: every tool call imports through its facade (upstream ``model_tools._execute_tool``), never shipped
#: on the phone and every tool call there failed.
FACADE_TABLES = {
    "pm": "_HOME",
    "agent_runtime.chat_tools": "_LAZY_EXPORTS",
    "tools.connectors": "_LAZY_EXPORTS",
    "gateway": "_EXPORTS",
    "hermes_cli.local_runtime": "_SOURCE",
    "agent_runtime.serve.socket.serve_socket": "_EXPORTS",
    "agent_runtime.serve": "_LAZY_EXPORTS",
    "agent_runtime.serve.lifecycle.serve_lifecycle": "_LAZY_EXPORTS",
    "agent_runtime.plugin_doors.harness": "DOOR",
    "hermes_cli.fork_install": "_EXPORTS",
    "agent_runtime.devices": "_LAZY_EXPORTS",
    "agent_runtime.peer_calls": "_LAZY_EXPORTS",
    "agent_runtime.chat_tools": "_LAZY_EXPORTS",
    "agent_runtime.providers": "_LAZY_EXPORTS",
    "agent_runtime.local_llm": "_LAZY_EXPORTS",
    "agent_runtime.local_inference": "_LAZY_EXPORTS",
    "agent_runtime.install_roots": "_LAZY_EXPORTS",
    "agent_runtime.upstream_doors": "_LAZY_EXPORTS",
    "agent_runtime.vocabulary": "_LAZY_EXPORTS",
    "agent_runtime.store": "_LAZY_EXPORTS",
    "agent_runtime.observability": "_LAZY_EXPORTS",
    "agent_runtime.skills": "_LAZY_EXPORTS",
    "agent_runtime.skill_review": "_LAZY_EXPORTS",
    "agent_runtime.office": "_LAZY_EXPORTS",
    "agent_runtime.agents": "_LAZY_EXPORTS",
    "agent_runtime.chats": "_LAZY_EXPORTS",
    "agent_runtime.realms": "_LAZY_EXPORTS",
    "agent_runtime.realm_rekey": "_LAZY_EXPORTS",
    "agent_runtime.realm_revert": "_LAZY_EXPORTS",
    "agent_runtime.realm_kit": "_LAZY_EXPORTS",
    "agent_runtime.realm_families": "_LAZY_EXPORTS",
    "agent_runtime.realm_sync": "_LAZY_EXPORTS",
    "agent_runtime.chat_media": "_LAZY_EXPORTS",
    "agent_runtime.public_access": "_LAZY_EXPORTS",
    "agent_runtime.agents.identity.harness_query": "_LAZY_EXPORTS",
    "agent_runtime.discussions": "_LAZY_EXPORTS",
    "agent_runtime.lens": "_LAZY_EXPORTS",
    "agent_runtime.mcp": "_LAZY_EXPORTS",
    "agent_runtime.workspaces": "_LAZY_EXPORTS",
    "agent_runtime.workspace_admin": "_LAZY_EXPORTS",
    "agent_runtime.project_files": "_LAZY_EXPORTS",
    "agent_runtime.flow_charts": "_LAZY_EXPORTS",
    "agent_runtime.console": "_LAZY_EXPORTS",
    "agent_runtime.launcher_supervision": "_LAZY_EXPORTS",
    "agent_runtime.speech": "_LAZY_EXPORTS",
    "agent_runtime.phone": "_LAZY_EXPORTS",
    "agent_runtime.chat_turn": "_LAZY_EXPORTS",
    "agent_runtime.running_work": "_LAZY_EXPORTS",
    "agent_runtime.shared_chats": "_LAZY_EXPORTS",
    "agent_runtime.course": "_LAZY_EXPORTS",
    "agent_runtime.work_schedules": "_LAZY_EXPORTS",
    "agent_runtime.work": "_LAZY_EXPORTS",
    "agent_runtime.messaging": "_LAZY_EXPORTS",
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
