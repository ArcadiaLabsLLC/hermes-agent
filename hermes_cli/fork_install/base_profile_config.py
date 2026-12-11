"""Initial runtime settings for the current Hermes root's base profile."""

from __future__ import annotations

from hermes_yaml import YAMLError

from agent_runtime.vocabulary import hold_file_lock
from hermes_cli.config_backend import Changes, local_file_layer
from hermes_cli.profiles import create_profile, get_profile_dir

__all__ = ["ensure_base_profile_runtime_config"]


def ensure_base_profile_runtime_config() -> None:
    """Provision base and fill its runtime section only when entirely absent."""
    home = get_profile_dir("base")
    config = home / "config.yaml"
    with hold_file_lock(home.parent / ".base-init.lock", timeout_seconds=15):
        if not home.exists():
            create_profile("base", no_alias=True, seed_model=False)
        # This profile is an install artifact. Seed the local file even
        # when the running session uses Remote Config for its user layer.
        backend, scope = local_file_layer(config)
        try:
            current = backend.read_user_doc(scope)
        except FileNotFoundError:
            current = None
        except (UnicodeError, YAMLError) as exc:
            raise RuntimeError(f"Could not read the base profile's YAML at {config}.") from exc
        if current is not None and not isinstance(current, dict):
            raise RuntimeError(f"The base profile's config at {config} must be a YAML mapping.")
        if current is not None and "agent_runtime" in current:
            return
        backend.write_changes(scope, Changes(set={"agent_runtime": {
            "redaction_mode": "observe",
            "read_model": {"enabled": True},
            "default_api_mode": "codex_responses",
        }}))
