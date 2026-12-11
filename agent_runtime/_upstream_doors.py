"""agent_runtime's doors onto upstream internals — every ``_private`` upstream name the fork reads.

Owner ruling 2026-12-11 ("Yes, both"): a private upstream name is reached only
through this file, on a shrink-only list (W0-G6 ``private_upstream_imports``,
``tests/fixtures/import_layers_grandfathered.json``: its rows for this file may
only shrink), so an upstream release that renames one breaks one door instead
of N call sites. Every entry has a hook-PR row; delete the entry when upstream
ships the hook. The rows are the ``FH-UP-*`` rows under
``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``; each door added from the ruling on
names its row, and the doors older than the ruling owe theirs. The
single-reader reaches still in their own files are the rest of that arm; the
lane that opens such a file moves its reach here.

Each door imports its upstream name at CALL time, as every call site it
replaces did: a stub on the upstream module (``gateway.status._pid_exists``,
``hermes_cli.profiles._get_profiles_root``) still reaches the call.

Layer: ``models`` — the lowest, so every layer may use a door without an
upward import (W0-G6).
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Optional

__layer__ = "models"
__all__ = [
    "agent_session_store",
    "anthropic_account_usage",
    "anthropic_env",
    "anthropic_oauth_file",
    "anthropic_pool_account_token",
    "anthropic_prefer_refreshable_token",
    "anthropic_resolve_claude_code_token",
    "anthropic_token_unless_benched",
    "approval_verdict_reasoning",
    "auth_persist_provider_state",
    "auth_store_paths",
    "classify_exhausted_status",
    "codex_account_claims",
    "codex_account_usage",
    "codex_bounded_prompt_cache_key",
    "codex_browser_login",
    "codex_cache_scope_from_session_id",
    "codex_content_cache_key",
    "codex_device_code_login",
    "codex_profile_declared_efforts",
    "codex_save_tokens",
    "compression_threshold_for_model",
    "config_credential_env_refs",
    "config_env_ref_pattern",
    "config_env_ref_var_name",
    "config_last_expanded",
    "configured_model_label",
    "cron_pools_present",
    "default_hermes_home",
    "delegation_knobs",
    "delegation_managed_keys",
    "dispatch_streams",
    "display_source",
    "doctor_section",
    "effective_provider_label",
    "ensure_terminal_env_bridged",
    "exhausted_until",
    "file_tool_path_for_task",
    "first_env_value",
    "format_exhausted_status",
    "gateway_agent_pending_sentinel",
    "gguf_file_header",
    "is_session_store",
    "iter_named_profile_dirs",
    "load_auth_store",
    "load_openai_cls",
    "looks_like_help_or_version_command",
    "main_model_and_provider",
    "mcp_key_name",
    "mcp_register_server_tools",
    "mcp_resolve_server_key",
    "mcp_sdk_available_flag",
    "mcp_server_map",
    "mcp_wait_for_session",
    "minimax_oauth_login",
    "non_continuation_child_filter",
    "nous_device_code_login",
    "nous_sync_pool_from_auth_store",
    "openrouter_account_usage",
    "pid_exists",
    "plugin_config_write_lock",
    "pool_source_is_manual",
    "profiles_root",
    "reasoning_caps_disk_load",
    "reasoning_caps_disk_save",
    "reasoning_caps_disk_ttl",
    "sanitize_surrogates",
    "secret_profile_alias_target",
    "secret_profile_name",
    "session_active_transcript_counts",
    "session_async_delivery_unset",
    "session_async_delivery_var",
    "session_chain_search_where",
    "session_check_transcript_write_guards",
    "session_clone_message_rows",
    "session_db_active_clause",
    "session_db_display_messages",
    "session_db_execute_write",
    "session_db_list_row",
    "session_db_read_all",
    "session_db_resume_lineage_ids",
    "session_dedupe_display_generations",
    "session_fetch_conversation_rows",
    "session_list_columns_sql",
    "session_rows_to_conversation",
    "session_store",
    "session_store_holder",
    "session_store_path",
    "session_turn_lease_key",
    "skill_manage_target",
    "skills_sync_primitives",
    "skills_tool_inspection_doors",
    "skills_walker",
    "status_api_keys",
    "strip_quotes",
    "subagent_compute_supervisor",
    "subagent_registry",
    "subagent_session_authority",
    "subagent_transport_matches",
    "subagent_uses_compute",
    "subagent_visible_records",
    "terminal_foreground_timeouts",
    "terminate_host_pid",
    "tool_search_bm25_score",
    "tool_search_corpus_stats",
    "whisper_confident_text",
    "xai_device_code_login",
]


def approval_verdict_reasoning() -> dict | None:
    """The smart-approval guardian's reasoning setting for its one-word verdict (thinking off unless the
    operator set ``auxiliary.approval`` reasoning) — read so Lens's fork-owned guardian call
    (``agent_runtime/lens/guardian.py``) sends exactly what the shell guardian sends."""

    from approval.smart import _verdict_reasoning

    return _verdict_reasoning()


def main_model_and_provider() -> tuple[str, str]:
    """``agent.auxiliary_client._read_main_model`` / ``_read_main_provider`` — the active main model and
    provider (the runtime override first, then config.yaml), as upstream's V4A rule
    (``tools.file_tools._is_openai_family_main``) reads them; the phone's file tools
    (``agent_runtime/phone_file_tools.py``) apply the same rule where ``tools.file_tools`` is not shipped."""

    from agent.auxiliary_client import _read_main_model, _read_main_provider

    return _read_main_model() or "", _read_main_provider() or ""


def session_chain_search_where(where_sql: str, id_needle: str, search_needle: str) -> tuple[str, list]:
    """``persistence.sqlite.conversation._store.sessions._chain_search_where`` — upstream's stored session.list
    search rule (own id, forward compression chain, titles, punctuation-stripped), so the persona chat list
    (``agent_runtime/instance_history.py``) finds a chat exactly as upstream's list does."""

    from persistence.sqlite.conversation._store.sessions import _chain_search_where

    return _chain_search_where(where_sql, id_needle, search_needle)


def file_tool_path_for_task(filepath: str, task_id: str = "default"):
    """``terminal_backends.workspace_paths._resolve_path_for_task`` — the path a file tool's ``path`` argument
    names for *task_id*, resolved as the file tools resolve it (a ``Path`` on the host, a
    ``PurePosixPath`` for a container or remote task). Lens's undo (``agent_runtime/lens/undo.py``)
    snapshots exactly the file the tool is about to write."""

    from terminal_backends.workspace_paths import _resolve_path_for_task

    return _resolve_path_for_task(filepath, task_id)


def pid_exists(pid: int) -> bool:
    """``gateway.status._pid_exists`` — serve_registry, the dispatch store's
    boot sweep (``dispatch_store.delivery``) and ``running_work.ownership``'s
    PID identity read it here.

    A launch without the dependency environment (a worktree's launcher under a borrowed
    ``HERMES_HOME`` boots the bare store Python) cannot import ``gateway.status`` at all:
    ``utils`` pulls in ``ruamel``. Upstream's own fallback, the stdlib probe, answers then —
    an import failure is not "liveness unreadable", and reading it as that kept a dead
    serve's registry row counted busy (RT-NAMESPACE-BUSY-ON-AN-ENDED-SERVE-UNDER-A-WORKTREE-LAUNCHER)."""
    try:
        from gateway.status import _pid_exists
    except ImportError:
        from hermes_cli._subprocess_compat import pid_exists_stdlib as _pid_exists

    return _pid_exists(pid)


def profiles_root() -> Path:
    """``hermes_cli.profiles._get_profiles_root`` — read by core_cache and snapshot."""
    from hermes_cli.profiles import _get_profiles_root

    return _get_profiles_root()


def default_hermes_home() -> Path:
    """``hermes_cli.profiles._get_default_hermes_home`` — read beside ``profiles_root`` by core_cache."""
    from hermes_cli.profiles import _get_default_hermes_home

    return _get_default_hermes_home()


def compression_threshold_for_model(model: str, provider: str | None, *, allow_codex_gpt55_autoraise: bool) -> object:
    """``agent.auxiliary_client._compression_threshold_for_model`` — read by
    ``prompt_observability.context_budget``. Held widening row (ruling Q7,
    ``upstream-footprint-ledger.md``): expose it publicly."""
    from agent.auxiliary_client import _compression_threshold_for_model

    return _compression_threshold_for_model(
        model, provider, allow_codex_gpt55_autoraise=allow_codex_gpt55_autoraise
    )


def skill_manage_target(name: str) -> Path | None:
    """The package directory ``skill_manage`` would write for ``name`` — upstream's own
    ``tools.skill_manager_tool._find_skill``, so the review's shared-skill gate
    (``agent_runtime.review_skill_gate``) and the write it gates resolve one way. None when
    nothing resolves (a create, or an unknown name)."""
    from tools.skill_manager_tool import _find_skill

    found = _find_skill(name)
    return found["path"] if found else None


def skills_walker():
    """``tools.skills_tool.find_all_skills`` ITSELF, not a wrapper — read by
    ``prompt_observability.skills_resolver``, whose installed-catalog memo keys
    on the walker's identity so a patched or reloaded walker invalidates it.
    Upstream published the name (the ruling-Q7 widening), so this reads a public door."""
    from tools.skills_tool import find_all_skills

    return find_all_skills


def skills_tool_inspection_doors():
    """``tools.skills_tool``'s ``find_all_skills``, ``sort_skills``,
    ``skill_lookup_path_error``, ``skill_search_dirs`` and ``locate_skill`` ITSELF, in that
    order — read by ``skill_inspection.skill_inspection_reader`` (lane PF-3 moved the reader out
    of ``skills_tool.py``; it binds human inspection to the tool's own discovery and
    collision/trust gates, so a copy would be a second resolver). Held widening row: publish a
    read-only inspection port (catalog rows + locate) on upstream's skills tool. The disabled
    set is not here: the reader takes upstream's public ``agent.skill_utils.
    get_disabled_skill_names``, which ``tools.skills_tool._get_disabled_skill_names`` only
    delegates to (w3-turn, 2026-10-01)."""
    from tools.skills_tool import (
        find_all_skills, locate_skill, skill_lookup_path_error, skill_search_dirs, sort_skills,
    )

    return (find_all_skills, sort_skills, skill_lookup_path_error, skill_search_dirs,
            locate_skill)


def sanitize_surrogates(text: str) -> str:
    """``agent.message_sanitization._sanitize_surrogates`` — read by
    ``operator_turn_policy._sanitized_user_message_text``. Held widening
    row (ruling Q7, ``upstream-footprint-ledger.md``): publish
    ``sanitize_surrogates``. Raises what the upstream helper raises, and
    ImportError if it relocates — the caller keeps its own fallback."""
    from agent.message_sanitization import _sanitize_surrogates

    return _sanitize_surrogates(text)


def terminate_host_pid(pid: int, expected_start: int | None) -> None:
    """``terminal_backends.process_registry.ProcessRegistry._terminate_host_pid`` — the
    identity-verified tree-kill, read by the build sweep and build control
    (``agent_runtime/builds``). Held widening row
    (ruling Q7, ``upstream-footprint-ledger.md``): publish
    ``ProcessRegistry.terminate_host_pid``. Raises what the upstream helper
    raises; the caller is best-effort by contract."""
    from terminal_backends.process_registry import ProcessRegistry

    ProcessRegistry._terminate_host_pid(int(pid), expected_start)


def terminal_foreground_timeouts(terminal: object) -> tuple[int, int]:
    """``(default, cap)`` seconds of a FOREGROUND ``terminal`` call: the
    resolved ``tools.terminal_tool._get_env_config()["timeout"]`` and the public
    ``FOREGROUND_MAX_TIMEOUT`` — the two numbers ``_plan_execution`` decides a
    call's deadline from. Read by ``getattr`` on the module the caller already
    holds (never imported here). Raises when either is missing; the caller
    degrades to "no timeout known".
    Widening candidate: publish ``terminal_tool.effective_foreground_timeout()``."""
    config = terminal._get_env_config()
    return int(config["timeout"]), int(terminal.FOREGROUND_MAX_TIMEOUT)


def cron_pools_present(scheduler: object) -> bool:
    """``cron.scheduler._parallel_pools`` non-empty — the per-home dispatch pools
    the ticker creates lazily on a home's first parallel tick and keeps until the
    home departs (``discard_parallel_pools``), read by
    ``running_work.lanes_process._cron_owned_here`` as durable proof the
    scheduler runs in THIS process. A private ATTRIBUTE read by ``getattr`` on
    the module the caller already holds (never imported here), so W0-G6's
    private-import arm cannot see the reach. Until 2026-10-01 this read
    ``_parallel_pool`` / ``_sequential_pool``, names the scheduler no longer has,
    and so answered False for every process. Held widening row (ruling Q7,
    ``upstream-footprint-ledger.md``): publish ``scheduler.owns_running_jobs()``."""
    return bool(getattr(scheduler, "_parallel_pools", None))


# ── tools.mcp_* — the MCP admission's warm-transport reads (lane B4) ────────
#
# ``agent_runtime.mcp_admission.transport`` reads seven private names across
# four upstream modules; each is read here, at CALL time, so a stub on the
# upstream module (``tools.mcp.client._servers``, ``tools.mcp.loop.
# _wait_for_server_session_ready``, …) still reaches it and a missing seam raises at the call
# the caller already guards (fail CLOSED). One held widening row per name
# (ruling Q7, ``upstream-footprint-ledger.md``).


def tool_search_corpus_stats(catalog: list) -> tuple[list[int], float, dict[str, int], int]:
    """``tools.tool_search_catalog._corpus_stats`` — the BM25 statistics tool search ranks a
    catalog with (doc lengths, average length, document frequency, count). Hook-PR row
    ``FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER``: publish ``corpus_stats``."""
    from tools.tool_search_catalog import _corpus_stats

    return _corpus_stats(catalog)


def tool_search_bm25_score(query_tokens: list[str], doc_tokens: list[str], doc_lengths: list[int],
                           avg_dl: float, doc_freq: dict[str, int], n_docs: int) -> float:
    """``tools.tool_search_catalog._bm25_score`` — one document's BM25 score, upstream's
    constants. Hook-PR row ``FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER``: publish
    ``bm25_score``."""
    from tools.tool_search_catalog import _bm25_score

    return _bm25_score(query_tokens, doc_tokens, doc_lengths, avg_dl, doc_freq, n_docs)


def mcp_sdk_available_flag() -> bool:
    """``tools.mcp.client._MCP_AVAILABLE`` — is the optional ``mcp`` client importable.
    Held widening row: publish ``mcp_sdk_available()``."""
    from tools.mcp.client import _MCP_AVAILABLE

    return bool(_MCP_AVAILABLE)


def mcp_server_map() -> tuple[dict, object]:
    """``tools.mcp.client._servers`` and ``._lock`` — the process's server cache and
    the lock it is read under, as a PAIR: they are only ever read together. Held
    widening rows: publish ``current_servers()``."""
    from tools.mcp.client import _lock, _servers

    return _servers, _lock


def mcp_key_name(key: object) -> str:
    """``tools.mcp.scope._key_name`` — a cache key's server name. Held
    widening row: publish ``key_name``."""
    from tools.mcp.scope import _key_name

    return _key_name(key)


def mcp_resolve_server_key(name: str) -> object:
    """``tools.mcp.scope._resolve_server_key`` — the current profile's cache
    key for a server name. Held widening row: publish ``resolve_server_key``."""
    from tools.mcp.scope import _resolve_server_key

    return _resolve_server_key(name)


def mcp_wait_for_session(server: object, timeout: float) -> object:
    """``tools.mcp.loop._wait_for_server_session_ready`` — wait a bounded
    moment for a nudged server's session. Held widening row: publish
    ``wait_for_server_session_ready``."""
    from tools.mcp.loop import _wait_for_server_session_ready

    return _wait_for_server_session_ready(server, timeout=timeout)


def mcp_register_server_tools(name: str, server: object, config: dict) -> object:
    """``tools.mcp.registration._register_server_tools`` — re-register a
    connected server's tools under a run's filter (the ``tools/list_changed``
    nuke-and-repave). Held widening row: publish ``register_server_tools``."""
    from tools.mcp.registration import _register_server_tools

    return _register_server_tools(name, server, config)
# ── lane W3-B: the single-reader reaches, moved in (each a held widening row in
# ``upstream-footprint-ledger.md``, "Stock files a fork module reads by private
# name"; each imported at CALL time like the call site it replaces) ──────────


def codex_bounded_prompt_cache_key(key):
    """``agent.transports.codex._bounded_prompt_cache_key`` — read by ``cache_routing``."""
    from agent.transports.codex import _bounded_prompt_cache_key

    return _bounded_prompt_cache_key(key)


def codex_cache_scope_from_session_id(session_id):
    """``agent.transports.codex._cache_scope_from_session_id`` — read by ``cache_routing``."""
    from agent.transports.codex import _cache_scope_from_session_id

    return _cache_scope_from_session_id(session_id)


def codex_content_cache_key(instructions, tools, scope):
    """``agent.transports.codex._content_cache_key`` — read by ``cache_routing``."""
    from agent.transports.codex import _content_cache_key

    return _content_cache_key(instructions, tools, scope)


def dispatch_streams(agent) -> bool:
    """``agent.turn_api_call._should_stream`` — read by ``conversation_observability``."""
    from agent.turn_api_call import _should_stream

    return bool(_should_stream(agent))


def session_async_delivery_var():
    """``gateway.session_context._SESSION_ASYNC_DELIVERY`` (the ContextVar itself) —
    read by ``delivery_capability``."""
    from gateway.session_context import _SESSION_ASYNC_DELIVERY

    return _SESSION_ASYNC_DELIVERY


def session_async_delivery_unset():
    """``gateway.session_context._UNSET`` (the sentinel) — read by ``delivery_capability``."""
    from gateway.session_context import _UNSET

    return _UNSET


def doctor_section(title: str) -> None:
    """``hermes_cli.doctor_report._section`` — read by ``doctor_extensions``."""
    from hermes_cli.doctor_report import _section

    _section(title)


def gateway_agent_pending_sentinel():
    """``gateway.run._AGENT_PENDING_SENTINEL`` — read by ``gateway_queue_status``."""
    from gateway.run import _AGENT_PENDING_SENTINEL

    return _AGENT_PENDING_SENTINEL


def iter_named_profile_dirs():
    """``hermes_cli.profiles._iter_named_profile_dirs()`` — read by ``profile_home``."""
    from hermes_cli.profiles import _iter_named_profile_dirs

    return _iter_named_profile_dirs()


@contextmanager
def plugin_config_write_lock(config_path: Path):
    """``hermes_cli.plugins_state._locked_plugin_state(config_path)`` with ``hermes_cli.config._CONFIG_LOCK``
    held inside it: upstream's cross-process plugin-state writer lock plus its in-process config lock, in
    upstream's own order (``save_plugin_setting``) — read by ``console_suggestions.settings``. Hook rows
    ``FH-UP-PLUGIN-STATE-SHARES-ITS-WRITE-LOCK`` and ``FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ``."""
    from hermes_cli.config import _CONFIG_LOCK
    from hermes_cli.plugins_state import _locked_plugin_state

    with _locked_plugin_state(config_path), _CONFIG_LOCK:
        yield


def config_last_expanded(config_path: Path | str):
    """``hermes_cli.config._LAST_EXPANDED_CONFIG_BY_PATH[str(config_path)]`` read under ``_CONFIG_LOCK``, or
    None: the last config that parsed for that path, which upstream's writers publish under that lock —
    read by ``mcp_environment.last_good_credential_sources``. Hook row
    ``FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ``."""
    from hermes_cli.config import _CONFIG_LOCK, _LAST_EXPANDED_CONFIG_BY_PATH

    with _CONFIG_LOCK:
        return _LAST_EXPANDED_CONFIG_BY_PATH.get(str(config_path))


def config_env_ref_pattern():
    """``hermes_cli.config._ENV_REF_RE`` ITSELF: the ``${...}`` reference grammar the config loader expands —
    read by ``fork_install.config_read_scope``. Hook row ``FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES``."""
    from hermes_cli.config import _ENV_REF_RE

    return _ENV_REF_RE


def config_env_ref_var_name(ref: str) -> str | None:
    """``hermes_cli.config._env_ref_var_name(ref)``: the env name a ``${...}`` body reads, None for a non-env
    source — read by ``fork_install.config_read_scope``. Hook row
    ``FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES``."""
    from hermes_cli.config import _env_ref_var_name

    return _env_ref_var_name(ref)


def config_credential_env_refs(references) -> set:
    """``terminal_backends.local_env_policy._config_credential_env_refs(references)``: every env name a
    credential field of the RAW config references — read by ``fork_install.config_read_scope``. Importing it
    initializes the terminal policy's registries, so call it only when the names are wanted. Hook row
    ``FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES``."""
    from terminal_backends.local_env_policy import _config_credential_env_refs

    return _config_credential_env_refs(references)


def secret_profile_name(hermes_home: Path | None) -> str:
    """``agent.secret_sources.registry._active_profile_name(hermes_home)``: the active profile's name, "" for
    the default — read by ``mcp_environment.last_good_credential_sources``. Hook row
    ``FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE``."""
    from agent.secret_sources.registry import _active_profile_name

    return _active_profile_name(hermes_home)


def secret_profile_alias_target(var: str, profile: str) -> str | None:
    """``agent.secret_sources.registry._profile_alias_target(var, profile)``: ``FOO`` for ``FOO_<PROFILE>``
    when the secret sources alias it, else None — read by ``mcp_environment.last_good_credential_sources``.
    Hook row ``FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE``."""
    from agent.secret_sources.registry import _profile_alias_target

    return _profile_alias_target(var, profile)


def skills_sync_primitives():
    """``(tools.skills_sync.dir_hash, tools.skill_usage.read_skill_name)`` ITSELF (upstream's
    published names since v0.22.3) — read by ``skill_publishability._sync_primitives``, which
    fails closed on any import error. Raises what the import raises."""
    from tools.skill_usage import read_skill_name
    from tools.skills_sync import dir_hash

    return dir_hash, read_skill_name


def looks_like_help_or_version_command(command: str) -> bool:
    """``tools.terminal_tool_guards._looks_like_help_or_version_command`` — read by ``terminal_policy``."""
    from tools.terminal_tool_guards import _looks_like_help_or_version_command

    return _looks_like_help_or_version_command(command)


def strip_quotes(text: str) -> str:
    """``tools.terminal_tool_guards._strip_quotes`` — read by ``terminal_policy``."""
    from tools.terminal_tool_guards import _strip_quotes

    return _strip_quotes(text)


def session_store(store: object):
    """The storage interface handle behind *store*: ``persistence_assembly.open_persistence``'s
    ``Persistence`` or its bound ``SQLiteStore`` as given, or the handle a ``hermes_state.SessionDB``
    stand-in keeps as ``_store``. Its repositories (``sessions``, ``messages``, ``lineage``,
    ``maintenance``, ``usage``, ...) carry the verbs the stand-in's retired methods did; the fork calls
    them here instead of on the stand-in, which keeps only the plugin guide's methods."""
    from persistence.sqlite._backend import SQLiteStore
    from persistence_assembly import Persistence

    if not isinstance(store, (SQLiteStore, Persistence)):
        store = getattr(store, "_store", None)
        if not isinstance(store, (SQLiteStore, Persistence)):
            raise RuntimeError("this needs an open session store handle")
    return store


def agent_session_store(agent: object):
    """The store handle an upstream ``AIAgent`` writes through: its ``persistence`` (upstream's storage
    interface handle), else the one behind its ``_session_db`` (a caller-supplied ``Persistence``, or a
    ``hermes_state.SessionDB`` stand-in); ``None`` when it has neither."""
    for candidate in (getattr(agent, "persistence", None), getattr(agent, "_session_db", None)):
        if is_session_store(candidate):
            return session_store(candidate)
    return None


def session_store_path(store: object) -> Path | None:
    """The file holding the store behind *store* (``persistence_assembly.store_location`` of its
    scope), the ``db_path`` the old ``SessionDB`` carried; ``None`` when no store handle is behind it
    (a fake, ``None``) or the provider keeps no file."""
    try:
        handle = session_store(store)
    except RuntimeError:
        return None
    from persistence_assembly import store_location

    return store_location(handle.scope)


def session_store_holder(store: object):
    """``persistence.sqlite._backend.SQLiteStore.holder`` — the SQLite holder behind a store handle
    (:func:`session_store`), for the fork reads and writes upstream's storage interface has no verb
    for. Read by ``history_controls.py`` and the session doors below."""
    from persistence_assembly import Persistence

    store = session_store(store)
    if isinstance(store, Persistence):
        store = store._bound_store()
    return store.holder()


def is_session_store(store: object) -> bool:
    """Whether :func:`session_store_holder` reaches a holder behind *store* (a fake or absent store does not)."""
    from persistence.sqlite._backend import SQLiteStore
    from persistence_assembly import Persistence

    if not isinstance(store, (SQLiteStore, Persistence)):
        store = getattr(store, "_store", None)
    return isinstance(store, (SQLiteStore, Persistence))


def session_db_read_all(session_db: object, sql: str, params: object = ()) -> list:
    """``StoreHolder._read_all`` — upstream's pooled read connection, for a fork read
    upstream has no public door for. Read by
    ``persona_chat_history/history_rows.py::_session_rows_by_id`` and
    ``persona_chat_history/deliveries.py::chat_dispatch_deliveries``."""
    return session_store_holder(session_db)._read_all(sql, params)


def session_db_execute_write(session_db: object, fn, **kwargs: object):
    """``StoreHolder._execute_write`` — upstream's one writer transaction (``BEGIN IMMEDIATE``, its
    retry and commit), for a fork write upstream's storage interface has no verb for; *fn* gets the
    connection and its return value is returned."""
    return session_store_holder(session_db)._execute_write(fn, **kwargs)


def session_db_active_clause(include_inactive: bool, include_compacted: bool) -> str:
    """``persistence.sqlite.conversation._store.messages._active_clause`` — the ``AND active ...``
    predicate the store's transcript reads use for a view; read by ``session_lineage_stamp``."""
    from persistence.sqlite.conversation._store.messages import _active_clause

    return _active_clause(include_inactive, include_compacted)


def session_db_display_messages(session_db: object, rows: list, *, warn_context: str) -> list[dict]:
    """``_store.messages._dedupe_display_generations`` then ``_row_to_message_dict`` (summary flag
    on) — the display read's dedupe and decode of raw ``messages`` rows; read by
    ``session_lineage_stamp.lineage_tool_rows``."""
    from persistence.sqlite.conversation._store.messages import _row_to_message_dict

    holder = session_store_holder(session_db)
    return [_row_to_message_dict(holder, row, warn_context=warn_context, summary_flag=True)
            for row in session_dedupe_display_generations(holder, rows)]


def session_dedupe_display_generations(holder: object, rows: list, **kwargs: object) -> list:
    """``persistence.sqlite.conversation._store.messages._dedupe_display_generations`` — the display
    dedupe every display projection applies; read by :func:`session_db_display_messages` and
    ``history_controls.py`` (bounded display history, branch prefix)."""
    from persistence.sqlite.conversation._store.messages import _dedupe_display_generations

    return _dedupe_display_generations(holder, rows, **kwargs)


def session_fetch_conversation_rows(holder: object, session_ids: list, active_clause: str, **kwargs: object) -> list:
    """``persistence.sqlite.conversation._store.messages._fetch_conversation_rows`` — the raw rows of a
    lineage's sessions; read by ``history_controls.py::display_history_through`` (its row bound must
    apply before the dedupe, which upstream's ``display_generations`` verb cannot take)."""
    from persistence.sqlite.conversation._store.messages import _fetch_conversation_rows

    return _fetch_conversation_rows(holder, session_ids, active_clause, **kwargs)


def session_rows_to_conversation(holder: object, rows: list, **kwargs: object) -> list[dict]:
    """``persistence.sqlite.conversation._store.messages._rows_to_conversation`` — decode deduped rows
    into replay messages; read by ``history_controls.py::display_history_through``."""
    from persistence.sqlite.conversation._store.messages import _rows_to_conversation

    return _rows_to_conversation(holder, rows, **kwargs)


def session_check_transcript_write_guards(holder: object, conn: object, session_id: str,
                                          compression_lock_holder: str | None, **kwargs: object) -> None:
    """``persistence.sqlite.conversation._store.messages._check_transcript_write_guards`` — upstream's
    turn-lease and compression-lock refusals, inside the caller's write transaction; read by
    ``history_controls.py`` (rewind redo, branch)."""
    from persistence.sqlite.conversation._store.messages import _check_transcript_write_guards

    _check_transcript_write_guards(holder, conn, session_id, compression_lock_holder, **kwargs)


def session_clone_message_rows(holder: object, conn: object, tail_ids: list[int], **kwargs: object) -> None:
    """``persistence.sqlite.conversation._store.messages._clone_message_rows`` — clone message rows
    inside the caller's write transaction; read by ``history_controls.py::branch_before_message``."""
    from persistence.sqlite.conversation._store.messages import _clone_message_rows

    _clone_message_rows(holder, conn, tail_ids, **kwargs)


def session_active_transcript_counts(conn: object, session_id: str) -> tuple[int, int]:
    """``persistence.sqlite.conversation._store.messages._active_transcript_counts`` — active message
    and tool-call counts on the caller's connection; read by ``history_controls.py`` (redo, branch)."""
    from persistence.sqlite.conversation._store.messages import _active_transcript_counts

    return _active_transcript_counts(conn, session_id)


def session_turn_lease_key(session_db: object, conn: object, session_id: str) -> str:
    """``persistence.sqlite.conversation._store.compression._session_turn_lease_key_on_conn`` — the
    ``session_turn_leases`` key of a session's conversation, read on *conn*; read by
    ``persona_chat_history/suggestion_context.py`` (the coordination repository reads one named
    holder's lease only)."""
    from persistence.sqlite.conversation._store.compression import _session_turn_lease_key_on_conn

    return _session_turn_lease_key_on_conn(session_store_holder(session_db), conn, session_id)


def session_db_list_row(row: object) -> dict:
    """``hermes_state.SessionDB._list_row`` (a classmethod on ``SessionSessionsMixin``
    that reads the composed class's row shaper) — the shaping ``list_sessions_rich``
    applies; read by ``history_rows.py::_session_rows_by_id``."""
    from persistence.sqlite.conversation._store.sessions import _list_row

    return _list_row(row)


def session_db_resume_lineage_ids(session_db: object, session_id: str) -> list[str]:
    """The verified compression lineage a display resume loads, through upstream's public lineage
    verb (``SQLiteLineageRepository.resume_lineage_ids``); read by
    ``deliveries.py::chat_dispatch_deliveries`` and ``history_controls.py``."""
    return list(session_store(session_db).lineage.resume_lineage_ids(session_id))


def session_list_columns_sql(alias: str = "s") -> str:
    """``list_sessions_rich``'s preview and ``last_active`` columns for a
    ``sessions {alias}`` row (``persistence.sqlite.conversation._store.sql_common._sql_preview_raw`` /
    ``_sql_session_last_active``); read by ``history_rows.py::_session_rows_by_id``."""
    from persistence.sqlite.conversation._store.sql_common import _sql_preview_raw, _sql_session_last_active

    return f"{_sql_preview_raw(f'{alias}.id')}, {_sql_session_last_active(alias)} AS last_active"


def non_continuation_child_filter(alias: str = "") -> str:
    """``persistence.sqlite.conversation._store.sessions._NON_CONTINUATION_CHILD_FILTER_SQL``
    for column prefix *alias* (``""``, ``"c."``) — upstream's one owner of "this
    child is NOT a compression continuation" (branch / delegate / reset forks,
    tool sessions; markers bound to the parent id). Every ``?`` in the clause
    binds the parent id. Read by
    ``agent_runtime/session_extensions.py::delete_compression_lineage``; upstream
    2759f0fe97 keeps the constant, built by ``_non_continuation_child_sql``."""
    from persistence.sqlite.conversation._store.sessions import _NON_CONTINUATION_CHILD_FILTER_SQL

    return _NON_CONTINUATION_CHILD_FILTER_SQL.format(alias=alias)


def whisper_confident_text(segments, local_cfg: dict) -> str:
    """``speech.transcription.local._join_confident_segments`` — upstream's silence-hallucination
    gate over faster-whisper segments. Read by ``speech_service`` over the ONNX Whisper
    engine's segments (``speech_stt_engines.WhisperSegment``, the same three fields)."""
    from speech.transcription.local import _join_confident_segments

    return _join_confident_segments(segments, local_cfg)


def gguf_file_header(path: Path):
    """``hermes_cli.local_runtime.gguf._read_part`` — ONE file's own GGUF header.

    Since v0.21.6 the public ``read_gguf_header`` reads a MODEL: a split member
    answers with the first part's metadata and the parts' summed tensors, so it
    cannot say what a given shard file holds. The local llama adapter's shard check
    needs each file's own ``split.*`` keys. Door wanted: publish ``_read_part``."""
    from hermes_cli.local_runtime.gguf import _read_part

    return _read_part(Path(path))


def codex_account_claims(token, identity: str) -> dict:
    """Existing JWT decoder, only for the credential whose usage was reported.

    Two named private-import exceptions (owner ruling 2026-10-15). Door wanted:
    the "Public Codex credential claims door" request in the upstream footprint
    ledger."""
    from agent.account_usage import _codex_snapshot_identity
    from hermes_cli.auth_constants import _decode_jwt_claims

    if not isinstance(token, str) or _codex_snapshot_identity(token) != identity:
        return {}
    return _decode_jwt_claims(token)


# Owned-child inspection: Q7 held widening seams, individually recorded in the
# upstream footprint ledger. These expose existing authorities, never copies.
def subagent_registry():
    from agent.subagents.registry import _active_subagents, _active_subagents_lock

    return _active_subagents, _active_subagents_lock


def subagent_transport_matches(record, transport):
    from agent.subagents.registry import _subagent_transport_matches

    return _subagent_transport_matches(record, transport)


def subagent_session_authority(session_id):
    from tui_gateway.server import _current_session_steer_authority

    return _current_session_steer_authority(session_id)


def subagent_visible_records(session_id, transport, session):
    from tui_gateway.methods_subagents import _visible_subagent_records

    return _visible_subagent_records(session_id, transport, session)


def subagent_uses_compute(session):
    from tui_gateway.server import _session_uses_compute_host

    return _session_uses_compute_host(session)


def subagent_compute_supervisor():
    from tui_gateway import server

    return server.existing_compute_host_supervisor()


# Step 6 (RT-AGENT-CONSOLE-STEP-6): the delegation defaults the Agent Console shows are the
# values the next child actually gets, so they are read through upstream's own knob getters
# (each parses, floors and falls back exactly as delegate_task does). Held widening rows in
# ``upstream-footprint-ledger.md``; retired by a public ``delegation_settings()`` reader.
def delegation_knobs() -> dict:
    """``delegation.<key>`` -> zero-argument getter of the effective value under the current home."""
    from agent.subagents import spawn as delegate_tool
    from agent.subagents import config as knobs

    return {
        "max_concurrent_children": knobs._get_max_concurrent_children,
        "max_spawn_depth": knobs._get_max_spawn_depth,
        "orchestrator_enabled": knobs._get_orchestrator_enabled,
        "child_timeout_seconds": knobs._get_child_timeout,
        "worktree_isolation": knobs._get_worktree_isolation,
        "independent_completions": knobs._get_independent_completions,
        "oneshot_max_children": knobs._get_oneshot_max_children,
        "inherit_mcp_toolsets": knobs._get_inherit_mcp_toolsets,
        "compression_threshold_tokens": lambda: delegate_tool._child_compression_cap_tokens(
            knobs._cfg().get("compression_threshold_tokens")),
    }


def delegation_managed_keys() -> frozenset:
    """``delegation.<key>`` leaves the administrator's managed scope pins (read-only to a profile)."""
    from hermes_cli.managed_scope import managed_config_keys

    return frozenset(key.split(".", 1)[1] for key in managed_config_keys() if key.startswith("delegation."))


# ── lane pb-r (footprint audit 2026-10-15, row R): the reasoning control catalog left the
# upstream ``hermes_cli/models_reasoning_caps.py`` for ``agent_runtime/providers/reasoning_control_catalog.py``
# and shares upstream's disk cache; the Codex declared-effort read left
# ``agent/transports/codex.py`` for ``agent_runtime/providers/reasoning.py``. Each name is a
# held door row in ``upstream-footprint-ledger.md`` ("Stock files a fork module reads by
# private name"); each is read at CALL time so a test stub on the upstream module still lands. ──


def reasoning_caps_disk_load(key: str):
    """``hermes_cli.models_reasoning_caps._load_reasoning_caps_disk`` — ``(caps | None, age_seconds)``."""
    from hermes_cli import models_reasoning_caps

    return models_reasoning_caps._load_reasoning_caps_disk(key)


def reasoning_caps_disk_save(key: str, caps) -> None:
    """``hermes_cli.models_reasoning_caps._save_reasoning_caps_disk`` — the atomic, home-guarded write."""
    from hermes_cli import models_reasoning_caps

    models_reasoning_caps._save_reasoning_caps_disk(key, caps)


def reasoning_caps_disk_ttl() -> float:
    """``hermes_cli.models_reasoning_caps._REASONING_CAPS_DISK_TTL_SECONDS``."""
    from hermes_cli import models_reasoning_caps

    return models_reasoning_caps._REASONING_CAPS_DISK_TTL_SECONDS


def codex_profile_declared_efforts(provider, model, base_url=None, *, allow_warm: bool = True):
    """``agent.transports.codex._profile_declared_efforts`` — endpoint-first profile declaration."""
    from agent.transports.codex import _profile_declared_efforts

    return _profile_declared_efforts(provider, model, base_url, allow_warm=allow_warm)


# Anthropic credential source (RT-ANTHROPIC-CREDENTIAL-SOURCE-CHOICE): the rungs of upstream's own
# ``resolve_anthropic_token`` ladder, read by ``provider_credential_source`` (the choice),
# ``provider_usage_source`` (the plan half of the API-key lane) and ``provider_source_card``
# (the dashboard card). Nothing here decides; each door is the upstream function, at call time.
def anthropic_env(*names: str) -> str:
    """First non-blank profile-scoped env value among *names* (``_first_env``)."""
    from agent.anthropic_credentials import _first_env

    return _first_env(*names)


def anthropic_token_unless_benched(token, model):
    """*token* unless the pool benched it for *model* (``_available_anthropic_token``)."""
    from agent.anthropic_credentials import _available_anthropic_token

    return _available_anthropic_token(token, model)


def anthropic_prefer_refreshable_token(env_token: str, creds):
    """A refreshable Claude Code token over a static env one (``_prefer_refreshable_claude_code_token``)."""
    from agent.anthropic_credentials import _prefer_refreshable_claude_code_token

    return _prefer_refreshable_claude_code_token(env_token, creds)


def anthropic_pool_account_token():
    """The pool's first Hermes-owned OAuth grant, read-only (``_resolve_anthropic_pool_token``)."""
    from agent.anthropic_credentials import _resolve_anthropic_pool_token

    return _resolve_anthropic_pool_token(skip_borrowed=True)


def anthropic_resolve_claude_code_token(creds):
    """The borrowed Claude Code login's token (``_resolve_claude_code_token_from_credentials``)."""
    from agent.anthropic_credentials import _resolve_claude_code_token_from_credentials

    return _resolve_claude_code_token_from_credentials(creds)


def anthropic_oauth_file() -> Path:
    """The Hermes PKCE grant file (``_get_hermes_oauth_file``)."""
    from agent.anthropic_credentials import _get_hermes_oauth_file

    return _get_hermes_oauth_file()


def anthropic_account_usage(api_key: Optional[str] = None):
    """The Account's ``/api/oauth/usage`` read (``_fetch_anthropic_account_usage``), with *api_key* or the
    resolved credential, called DIRECTLY: ``fetch_account_usage`` writes the picker's cache (the plan half
    of an API-key lane must not become the picker's Anthropic gauge) and its blanket ``except`` erases the
    failure class the usage lanes report (``harness_parts/usage/lanes._fetch_usage_lane``)."""
    from agent.account_usage import _fetch_anthropic_account_usage

    return _fetch_anthropic_account_usage(api_key=api_key)


def codex_account_usage():
    """``agent.account_usage._fetch_codex_account_usage``, called directly (as :func:`anthropic_account_usage`)."""
    from agent.account_usage import _fetch_codex_account_usage

    return _fetch_codex_account_usage()


def openrouter_account_usage(base_url: Optional[str], api_key: Optional[str]):
    """``agent.account_usage._fetch_openrouter_account_usage``, called directly (as :func:`anthropic_account_usage`)."""
    from agent.account_usage import _fetch_openrouter_account_usage

    return _fetch_openrouter_account_usage(base_url, api_key)


def load_openai_cls() -> type:
    """``agent.process_bootstrap._load_openai_cls``: import and cache ``openai.OpenAI`` (the serve's prewarm)."""
    from agent.process_bootstrap import _load_openai_cls

    return _load_openai_cls()


def load_auth_store(auth_file: Any) -> dict:
    """``hermes_cli.auth._load_auth_store``: the parsed ``auth.json`` at ``auth_file`` (``{}`` when absent), read by
    ``persona_seed_defaults`` for the credential pool a new persona may seed from."""
    from hermes_cli.auth import _load_auth_store

    return _load_auth_store(auth_file)


def ensure_terminal_env_bridged() -> None:
    """``tools.terminal_tool._ensure_terminal_env_bridged``: copy the terminal config into ``TERMINAL_*`` env once,
    called by ``profile_runner.workdir`` (only where the terminal tool runs) before it snapshots that scope."""
    from tools.terminal_tool import _ensure_terminal_env_bridged

    _ensure_terminal_env_bridged()


def pool_source_is_manual(source: str) -> bool:
    """A ``manual`` / ``manual:*`` pool row (``credential_pool._is_manual_source``)."""
    from agent.credential_pool import _is_manual_source

    return _is_manual_source(source)


# ── provider sign-in flows (FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC) ──────────
# Each upstream OAuth flow below already takes ``open_browser`` / ``on_verification`` /
# ``on_expiry``; only its name is private. ``agent_runtime.providers.browser_login`` drives them.


def auth_store_paths() -> tuple[Path, ...]:
    """The auth stores provider resolution reads: the profile's ``auth.json`` (``_auth_file_path``),
    then the shared root's (``_global_auth_file_path``) when there is one."""
    from hermes_cli.auth import _auth_file_path, _global_auth_file_path

    shared = _global_auth_file_path()
    return (_auth_file_path(),) if shared is None else (_auth_file_path(), shared)


def auth_persist_provider_state(provider_id: str, state: dict, *, set_active: bool) -> None:
    """Save a fresh login to the selected auth store (``_persist_provider_state_to_store`` at
    ``_auth_file_path()``), choosing the inference provider only when *set_active*."""
    from hermes_cli.auth import _auth_file_path, _persist_provider_state_to_store

    _persist_provider_state_to_store(provider_id, state, _auth_file_path(), set_active=set_active)


def codex_device_code_login(**kwargs) -> dict:
    """``hermes_cli.auth_codex._codex_device_code_login``."""
    from hermes_cli.auth_codex import _codex_device_code_login

    return _codex_device_code_login(**kwargs)


def codex_browser_login(**kwargs) -> dict:
    """``hermes_cli.auth_codex_browser._codex_browser_login``."""
    from hermes_cli.auth_codex_browser import _codex_browser_login

    return _codex_browser_login(**kwargs)


def codex_save_tokens(tokens, **kwargs) -> None:
    """``hermes_cli.auth_codex._save_codex_tokens``."""
    from hermes_cli.auth_codex import _save_codex_tokens

    _save_codex_tokens(tokens, **kwargs)


def xai_device_code_login(**kwargs) -> dict:
    """``hermes_cli.auth_xai._xai_oauth_device_code_login``."""
    from hermes_cli.auth_xai import _xai_oauth_device_code_login

    return _xai_oauth_device_code_login(**kwargs)


def minimax_oauth_login(**kwargs) -> dict:
    """``hermes_cli.auth_minimax._minimax_oauth_login``."""
    from hermes_cli.auth_minimax import _minimax_oauth_login

    return _minimax_oauth_login(**kwargs)


def nous_device_code_login(**kwargs) -> dict:
    """``hermes_cli.auth_nous._nous_device_code_login``."""
    from hermes_cli.auth_nous import _nous_device_code_login

    return _nous_device_code_login(**kwargs)


def nous_sync_pool_from_auth_store() -> None:
    """``hermes_cli.auth_nous._sync_nous_pool_from_auth_store``: the Nous pool row follows a new grant."""
    from hermes_cli.auth_nous import _sync_nous_pool_from_auth_store

    _sync_nous_pool_from_auth_store()


# ── credential health and the status box (FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC) ──
# ``agent_runtime.providers.visibility`` reads `hermes auth list`'s own classification and
# `hermes status`'s labels; ``auth_extensions`` reads the pool's retry window.


def exhausted_until(entry: Any, *, sole_credential: bool = False) -> Optional[float]:
    """``agent.credential_pool._exhausted_until``: when an exhausted credential retries.

    ``sole_credential`` is the pool's own sole-row TTL switch; ``agent_runtime.providers.auth_extensions``
    passes it so its Codex pool-row refusal reads the selection rule through this door too.
    """
    from agent.credential_pool import _exhausted_until

    return _exhausted_until(entry, sole_credential=sole_credential)


def classify_exhausted_status(entry: Any) -> tuple[str, bool]:
    """``hermes_cli.auth_commands._classify_exhausted_status``: ``(label, retryable)``."""
    from hermes_cli.auth_commands import _classify_exhausted_status

    return _classify_exhausted_status(entry)


def format_exhausted_status(entry: Any) -> str:
    """``hermes_cli.auth_commands._format_exhausted_status``: the human status suffix."""
    from hermes_cli.auth_commands import _format_exhausted_status

    return _format_exhausted_status(entry)


def display_source(source: str) -> str:
    """``hermes_cli.auth_commands._display_source``: a credential source as `auth list` shows it."""
    from hermes_cli.auth_commands import _display_source

    return _display_source(source)


def configured_model_label(config: dict) -> str:
    """``hermes_cli.status._configured_model_label``."""
    from hermes_cli.status import _configured_model_label

    return _configured_model_label(config)


def effective_provider_label() -> str:
    """``hermes_cli.status._effective_provider_label``."""
    from hermes_cli.status import _effective_provider_label

    return _effective_provider_label()


def first_env_value(names: Any) -> str:
    """``hermes_cli.status._first_env_value``: the first set env var of ``names``."""
    from hermes_cli.status import _first_env_value

    return _first_env_value(names)


def status_api_keys() -> dict:
    """``hermes_cli.status_auth._API_KEYS``: the status box's API-key registry, in its order."""
    from hermes_cli.status_auth import _API_KEYS

    return _API_KEYS
