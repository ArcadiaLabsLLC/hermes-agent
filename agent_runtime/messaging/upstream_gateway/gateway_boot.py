"""The fork's half of upstream's ``hermes gateway`` command: the interpreter a persisted launcher names, the
POSIX-only uid guard, the boot's home-resolution receipt and the profile argument a gateway child carries.

Upstream ``hermes_cli/gateway.py`` imports these names from the messaging door in one fork line (class G11,
upstream-footprint-ledger row ``hermes_cli/gateway.py``) and reads every upstream name through the module at call
time. :func:`resolve_managed_python` finds the install's virtualenv with upstream's own lookup
(``hermes_constants.project_venv_dir``: ``venv``/``.venv`` in the checkout, else the running interpreter's venv
when it installs this checkout) and keeps one fork rule: it refuses rather than fall back to ``sys.executable``.
"""

from __future__ import annotations

import os
from pathlib import Path

from agent_runtime.messaging.upstream_gateway.gateway_home_receipt import (
    RESOLUTION_DEFAULT,
    RESOLUTION_ENV_VAR,
    build_gateway_home_receipt,
    env_key_names,
    suspicious_home_row,
    wrapper_profiles,
)
from agent_runtime.upstream_doors import gateway_profile_arg

__layer__ = "models"
__all__ = [
    "ManagedPythonUnavailable",
    "emit_gateway_home_receipt",
    "explicit_profile_arg",
    "posix_uid_or_zero",
    "resolve_managed_python",
]


def _gw():
    from hermes_cli import gateway

    return gateway


class ManagedPythonUnavailable(RuntimeError):
    """No interpreter could be resolved as the one Hermes is installed into."""


def resolve_managed_python() -> str:
    """Return the interpreter Hermes is INSTALLED INTO — the one updates sync.

    The venv is upstream's own answer (``hermes_constants.project_venv_dir``), so there is
    no second notion of "the managed environment"; an install whose venv lives outside the
    checkout (``$HERMES_HOME/venvs/<name>``, the Windows launchers' layout) is found as the
    running interpreter's venv when that venv installs this checkout.

    The difference from :func:`get_python_path` is the fallback, and it is the
    whole point: ``get_python_path`` ends in ``sys.executable``, which is
    right for ephemeral work in a dev checkout and wrong for anything
    persisted. Stamped into a launcher artifact, that fallback silently pins
    whichever interpreter happened to run the install — the gateway then boots
    for months against a package set nobody maintains, and the failure only
    surfaces as a missing-module traceback at some later boot.

    Raises :class:`ManagedPythonUnavailable` with a single-line reason naming
    what was looked for. Callers persisting an artifact must let it propagate
    rather than degrade to a guess.
    """
    from hermes_constants import project_venv_dir, venv_python_path

    gw = _gw()
    venv = project_venv_dir(gw.PROJECT_ROOT)
    if venv is None:
        raise ManagedPythonUnavailable(
            f"no Hermes virtualenv found (looked at {gw.PROJECT_ROOT / 'venv'}, {gw.PROJECT_ROOT / '.venv'} "
            "and the running interpreter's venv)"
        )
    interpreter = venv_python_path(venv, windows=gw.is_windows())
    if not interpreter.exists():
        raise ManagedPythonUnavailable(
            f"virtualenv {venv} has no interpreter at {interpreter}"
        )
    return str(interpreter)


def posix_uid_or_zero() -> int:
    getuid = getattr(os, "getuid", None)
    return int(getuid()) if callable(getuid) else 0


def emit_gateway_home_receipt(emit_diag, key_file=lambda path: path) -> dict:
    """Build and emit this boot's home-resolution receipt. Returns the receipt. *key_file* reads the ``.env`` where the
    system store keeps it (``secret_files.view``).

    Split out of :func:`run_gateway` so it is testable without booting a
    gateway — ``run_gateway`` guards a live process and cannot be called in a
    unit test.
    """
    from hermes_constants import get_default_hermes_root, get_hermes_home

    home = Path(get_hermes_home())
    receipt = build_gateway_home_receipt(
        hermes_home=home,
        resolution=os.environ.get(RESOLUTION_ENV_VAR) or RESOLUTION_DEFAULT,
        env_keys=env_key_names(key_file(home / ".env")),
    )
    emit_diag("gateway.home_resolution", **receipt)
    _gw().logger.info("Gateway home resolution: %s", receipt["summary"])

    suspicious = suspicious_home_row(
        receipt,
        installed_wrapper_profiles=wrapper_profiles(
            Path(get_default_hermes_root()) / "profiles"
        ),
    )
    if suspicious is not None:
        emit_diag("gateway.home_suspicious", **suspicious)
        _gw().logger.warning(
            "%s — %s", suspicious["summary"], suspicious["fix_hint"]
        )
    return receipt


def explicit_profile_arg(*, profile: str | None = None, home: str | Path | None = None) -> str:
    """``--profile <name>`` naming the profile a gateway child runs, the default one included.

    Upstream ``_profile_arg`` answers "" for the default home, so an unsupervised child launched
    with it (the elevated Windows handoff, the post-update relaunch of a manual gateway or serve)
    followed the sticky ``active_profile`` in ``main._apply_profile_override`` and booted another
    profile (RT-EXPLICIT-PROFILE-ARGS-SEAM). *profile* names it outright; else *home* (default:
    this process's) is read — a ``<root>/profiles/<name>`` home gives its name, the default root
    gives ``default``, and any other root "" (it has no profile name to carry).
    """
    if profile is not None:
        return f"--profile {profile}" if profile else ""
    gw = _gw()
    named = gateway_profile_arg(str(home) if home is not None else None)
    if named:
        return named
    from hermes_constants import get_default_hermes_root

    target = Path(home) if home is not None else Path(gw.get_hermes_home())
    # MUTATION: answer "" here and every default-profile seam test reddens.
    return "--profile default" if target.resolve() == get_default_hermes_root().resolve() else ""
