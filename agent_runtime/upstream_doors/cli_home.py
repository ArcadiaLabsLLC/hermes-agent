"""The CLI's home and config: doctor sections, the config lock and last-good read, the ``${VAR}`` reference grammar, the secret sources' profile alias rule, and the gateway command's profile argument.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ``
- ``FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES``
- ``FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE``
- ``FH-UP-PLUGIN-STATE-SHARES-ITS-WRITE-LOCK``
- ``FH-UP-THE-CLI-PUBLISHES-PROFILE-ROOTS-AND-DOCTOR-SECTIONS``
- ``FH-UP-THE-GATEWAY-COMMAND-NAMES-THE-DEFAULT-PROFILE-IN-ITS-CHILD-ARGS``
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

__layer__ = "models"
__all__ = [
    "config_credential_env_refs",
    "config_env_ref_pattern",
    "config_env_ref_var_name",
    "config_last_expanded",
    "doctor_section",
    "gateway_profile_arg",
    "platform_default_hermes_home",
    "plugin_config_write_lock",
    "secret_profile_alias_target",
    "secret_profile_name",
]


def doctor_section(title: str) -> None:
    """``hermes_cli.doctor_report._section`` — read by ``hermes_cli.fork_postinstall.gateway_launcher_check``."""
    from hermes_cli.doctor_report import _section

    _section(title)


@contextmanager
def plugin_config_write_lock(config_path: Path):
    """``hermes_cli.plugins_state._locked_plugin_state(config_path)`` with ``hermes_cli.config._CONFIG_LOCK``
    held inside it: upstream's cross-process plugin-state writer lock plus its in-process config lock, in
    upstream's own order (``save_plugin_setting``) — read by ``console_suggestions.settings``. Hook rows
    ``FH-UP-PLUGIN-STATE-SHARES-ITS-WRITE-LOCK`` and ``FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ``.

    Kept over the public ``ConfigStore.patch_keys``: it does not take the plugin-state lock upstream's own
    plugin-setting writer still holds across processes, so a write through it could be lost under one, and its
    ``expected_version`` is the file's version, not the settings revision the caller checks inside the lock."""
    from hermes_cli.config import _CONFIG_LOCK
    from hermes_cli.plugins_state import _locked_plugin_state

    with _locked_plugin_state(config_path), _CONFIG_LOCK:
        yield


def config_last_expanded(config_path: Path | str):
    """``hermes_cli.config._LAST_EXPANDED_CONFIG_BY_PATH[str(config_path)]`` read under ``_CONFIG_LOCK``, or
    None: the last config that parsed for that path, which upstream's writers publish under that lock —
    read by ``mcp_environment.last_good_credential_sources``. Hook row
    ``FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ``.

    Kept over the public ``ConfigStore.for_path(p).read(EFFECTIVE, on_error=RECOVER)``: that reads (and may reload)
    a fresh mapping, while the caller needs the snapshot upstream last published, which carries the reference
    provenance ``install_roots.config_read_scope.remember_last_good_refs`` attaches to it."""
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
    ``FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES``. Since v1.0.7 it also names the refs in
    ``mcp_servers.*.headers`` (Hermes' own HTTP client sends them), so a stdio MCP child is denied those too, as
    upstream's live policy denies them: names only, no value is read."""
    from terminal_backends.local_env_policy import _config_credential_env_refs

    return _config_credential_env_refs(references)


def secret_profile_name(hermes_home: Path | None) -> str:
    """``agent.secret_sources.registry._active_profile_name(hermes_home)``: the active profile's name, "" for
    the default — read by ``mcp_environment.last_good_credential_sources``. Hook row
    ``FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE``.

    Kept over the public ``hermes_constants.profile_layout_name``: the secret sources fall back to
    ``HERMES_PROFILE_NAME`` / ``HERMES_PROFILE`` when the home is not a ``profiles/<name>`` path (the kanban
    dispatcher pins it on its workers), and the alias rule must name the profile exactly as they do."""
    from agent.secret_sources.registry import _active_profile_name

    return _active_profile_name(hermes_home)


def secret_profile_alias_target(var: str, profile: str) -> str | None:
    """``agent.secret_sources.registry._profile_alias_target(var, profile)``: ``FOO`` for ``FOO_<PROFILE>``
    when the secret sources alias it, else None — read by ``mcp_environment.last_good_credential_sources``.
    Hook row ``FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE``."""
    from agent.secret_sources.registry import _profile_alias_target

    return _profile_alias_target(var, profile)


def gateway_profile_arg(home: str | None = None) -> str:
    """``hermes_cli.gateway._profile_arg`` — ``--profile <name>`` for a named profile's home, "" for the default
    one; ``messaging``'s ``explicit_profile_arg`` names the default itself."""
    from hermes_cli.gateway import _profile_arg

    return _profile_arg(home)


def platform_default_hermes_home() -> Path:
    """The platform default under the current environment, independent of profile overrides."""
    from hermes_constants import _get_platform_default_hermes_home

    return _get_platform_default_hermes_home()
