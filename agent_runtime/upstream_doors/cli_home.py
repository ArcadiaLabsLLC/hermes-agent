"""The CLI's home and config: profile roots and named homes, doctor sections, the config lock and last-good read, the ``${VAR}`` reference grammar, the secret sources' profile alias rule, and the gateway command's profile argument.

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
    "default_hermes_home",
    "doctor_section",
    "gateway_profile_arg",
    "iter_named_profile_dirs",
    "platform_default_hermes_home",
    "plugin_config_write_lock",
    "profiles_root",
    "secret_profile_alias_target",
    "secret_profile_name",
]


def profiles_root() -> Path:
    """``hermes_cli.profiles._get_profiles_root`` — read by core_cache and snapshot."""
    from hermes_cli.profiles import _get_profiles_root

    return _get_profiles_root()


def default_hermes_home() -> Path:
    """``hermes_cli.profiles._get_default_hermes_home`` — read beside ``profiles_root`` by core_cache."""
    from hermes_cli.profiles import _get_default_hermes_home

    return _get_default_hermes_home()


def iter_named_profile_dirs():
    """``hermes_cli.profiles._iter_named_profile_dirs()`` — read by ``profile_home``."""
    from hermes_cli.profiles import _iter_named_profile_dirs

    return _iter_named_profile_dirs()


def doctor_section(title: str) -> None:
    """``hermes_cli.doctor_report._section`` — read by ``doctor_extensions``."""
    from hermes_cli.doctor_report import _section

    _section(title)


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


def gateway_profile_arg(home: str | None = None) -> str:
    """``hermes_cli.gateway._profile_arg`` — ``--profile <name>`` for a named profile's home, "" for the default
    one; ``messaging``'s ``explicit_profile_arg`` names the default itself."""
    from hermes_cli.gateway import _profile_arg

    return _profile_arg(home)


def platform_default_hermes_home() -> Path:
    """The platform default under the current environment, independent of profile overrides."""
    from hermes_constants import _get_platform_default_hermes_home

    return _get_platform_default_hermes_home()
