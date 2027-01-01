"""Exact per-operation dependencies shared by W0-G6 and the release-merge test.

These small adapters resolve one named import inside the call. Only a verified
operation leaves the ordinary census. Reading the very same name elsewhere in
its file is still a new site. The source updater has a separate contract for
its indirect main hooks in god_file_update_door.
"""

from __future__ import annotations

import ast
from copy import copy
from typing import NamedTuple

HOME = "agent_runtime/upstream_doors/"


class Operation(NamedTuple):
    area: str
    target: str
    name: str
    receiver: str = ""

    @property
    def path(self) -> str:
        return f"{HOME}{self.area}.py"

    @property
    def reach(self) -> tuple[str, str, str]:
        owner = f"{self.target}.{self.receiver}" if self.receiver else self.target
        return self.path, owner, self.name


OPERATIONS = {
    "checkout_revision_fingerprint": Operation("install_and_update", "hermes_cli.main", "_read_git_revision_fingerprint"),
    "has_configured_provider": Operation("install_and_update", "hermes_cli.main", "_has_any_provider_configured"),
    "is_serve_unit": Operation("install_and_update", "hermes_cli.update_cmd_fleet_verify", "_is_serve_unit"),
    "kept_launcher_interpreter": Operation("install_and_update", "hermes_cli._launchers", "_launcher_python"),
    "launcher_bootstrap_script": Operation("install_and_update", "hermes_cli._launchers", "_launcher_script"),
    "disabled_plugins": Operation("plugins", "hermes_cli.plugins", "_get_disabled_plugins"),
    "enabled_plugins": Operation("plugins", "hermes_cli.plugins", "_get_enabled_plugins"),
    "evict_plugin_modules": Operation("plugins", "hermes_cli.plugins_loader", "_evict_modules"),
    "effective_approval_mode": Operation("tool_guards", "approval.context", "_get_approval_mode"),
    "valid_approval_modes": Operation("tool_guards", "approval.context", "_VALID_MODES"),
    "address_is_private": Operation("tool_guards", "utils.url_safety", "_is_blocked_ip"),
    "private_addresses_allowed": Operation("tool_guards", "utils.url_safety", "_global_allow_private_urls"),
    "guarded_lookup": Operation("tool_guards", "utils.url_safety", "_getaddrinfo"),
    "tool_registry_generation": Operation("tool_guards", "tools.registry", "generation", "registry"),
    "chat_env_names": Operation("gateway_state", "gateway.session_context", "_VAR_MAP"),
    "scan_bundled_platform_names": Operation("gateway_state", "gateway.config", "_scan_bundled_plugin_platforms", "Platform"),
    "fallback_baseline_model": Operation("gateway_state", "gateway.run_agent_cache", "_fallback_baseline_model", "GatewayAgentCacheMixin"),
    "fallback_models_read": Operation("gateway_state", "gateway.run_config_loaders", "_refresh_fallback_model", "GatewayConfigLoadersMixin"),
    "hygiene_agent_build": Operation("gateway_state", "gateway.run_turn_hygiene", "_hmwa_hygiene_build_agent", "GatewayTurnHygieneMixin"),
    "claude_own_tool_name": Operation("model_transports", "agent.transports.anthropic", "_unprefix_oauth_tool_name"),
    "openai_tool_aliases": Operation("model_transports", "agent.transports.codex", "_LEGACY_ALIAS_FALLBACK"),
    "platform_default_hermes_home": Operation("cli_home", "hermes_constants", "_get_platform_default_hermes_home"),
    "rebind_config_reference": Operation("moved_home", "persistence.sqlite.housekeeping.profile_identity", "_rebind_config_reference"),
}
PATHS = {op.path for op in OPERATIONS.values()}


def declared_reaches() -> set[tuple[str, str, str]]:
    return {op.reach for op in OPERATIONS.values()}


def _uses_dependency(fn: ast.FunctionDef, op: Operation) -> bool:
    """One local import and a direct read or call, with no computed target."""
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    if len(body) != 2 or not isinstance(body[0], ast.ImportFrom):
        return False
    source, result = body
    if source.level or source.module != op.target or len(source.names) != 1:
        return False
    binding = source.names[0]
    if binding.asname or binding.name != (op.receiver or op.name):
        return False
    if not isinstance(result, (ast.Return, ast.Expr)):
        return False
    value = result.value
    if isinstance(value, ast.Subscript):
        if not isinstance(value.slice, ast.Constant):
            return False
        value = value.value
    if isinstance(value, ast.Call):
        if value.keywords or not all(isinstance(arg, (ast.Name, ast.Constant)) for arg in value.args):
            return False
        value = value.func
    if op.receiver:
        if not isinstance(value, ast.Attribute) or value.attr != op.name:
            return False
        value = value.value
    return isinstance(value, ast.Name) and value.id == binding.name


def partition(path: str, tree: ast.Module) -> tuple[ast.Module, set[str]]:
    """Return the uncontracted tree and the names of verified operations."""
    if path not in PATHS:
        return tree, set()
    remaining = []
    checked = set()
    for stmt in tree.body:
        op = OPERATIONS.get(stmt.name) if isinstance(stmt, ast.FunctionDef) else None
        if op and path == op.path and _uses_dependency(stmt, op):
            checked.add(stmt.name)
            # Keep decorators, defaults and annotations in the ordinary census.
            header = copy(stmt)
            header.body = []
            remaining.append(header)
        else:
            remaining.append(stmt)
    return ast.Module(body=remaining, type_ignores=tree.type_ignores), checked
