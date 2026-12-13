"""The runtime half of profile namespaces: the store-root isolation assertion.

Plan: ``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
§2.1, §4 H1. The resolver itself (ids, layout, the CLI pre-parse) is
``hermes_cli/fork_install/namespace_bootstrap.py`` — stdlib only, because it runs before any hermes module is
importable; this module re-exports what the runtime needs from it.

:func:`assert_namespace_isolation` sits beside ``resolution.assert_probe_isolation`` in
``paths.store_root``: while a namespace is named, every resolved store root, home and head home
must lie INSIDE that namespace — a path in the base root, in another namespace, or anywhere else
raises :class:`NamespaceIsolationViolation` before any store I/O. Unset (or ``base``) it is one
dict lookup and returns.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from typing import Any

from hermes_cli.fork_install import (
    BASE_ID,
    ENV,
    QA_PREFIX,
    Layout,
    NamespaceRefused,
    Reason,
    base_root,
    layout,
    namespace_kind,
    namespace_stamp,
    validate_id,
)

from agent_runtime.vocabulary import AgentRuntimeError

__layer__ = "models"

__all__ = [
    "BASE_ID",
    "base_root",
    "ENV",
    "Layout",
    "NamespaceIsolationViolation",
    "NamespaceRefused",
    "Reason",
    "assert_namespace_isolation",
    "install_stamp",
    "layout",
    "namespace_kind",
    "namespace_named",
    "namespace_stamp",
    "qa_blocked_push_url",
    "qa_namespace",
    "store_identity",
    "validate_id",
]

_VERIFIED: set[tuple[Any, ...]] = set()


class NamespaceIsolationViolation(AgentRuntimeError):
    """A namespaced process resolved a path outside its own namespace."""

    code = "namespace_isolation"

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


def install_stamp(env: Mapping[str, str] | None = None) -> dict[str, str | None]:
    """``{base_root, edition}`` of the install THIS process runs from (RT-NAMESPACE-OWNER-INSTALL-STAMP).

    Both editions open one shared namespace, so the store a serve owns no longer says which install
    is serving it: this does. ``edition`` is the build stamp's (``hermes_cli.steward.is_bundled_payload``):
    ``bundled`` or ``developer``. Never raises; an unresolvable base root is ``None``.
    """
    from pathlib import Path

    from hermes_cli.steward import is_bundled_payload

    try:
        root: str | None = str(base_root(os.environ if env is None else env))
    except Exception:
        root = None
    bundled = is_bundled_payload(Path(__file__).resolve().parents[2])
    return {"base_root": root, "edition": "bundled" if bundled else "developer"}


def store_identity(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """What every owner record and registry row names its store and install by."""
    return {"namespace": namespace_stamp(env), "install": install_stamp(env)}


def namespace_named(env: Mapping[str, str] | None = None) -> bool:
    """True while this process runs in a namespace (``HERMES_NAMESPACE`` set and not ``base``)."""
    return namespace_stamp(env) != ""


#: ``QA_PREFIX`` — the Launcher's QA namespaces (``stagec-smoke``, ``stagec-*``): disposable, so never a
#: writer to a network remote (RT-WORK-QA-NAMESPACE-PUSH-FENCE); one constant with the QA provider pool's.


def qa_namespace(env: Mapping[str, str] | None = None) -> bool:
    """True while this process runs in a Launcher QA namespace (``HERMES_NAMESPACE=stagec-*``)."""
    return namespace_stamp(env).startswith(QA_PREFIX)


#: A remote that is a filesystem path: ``file://``, a drive path, an absolute path. Anything else is a
#: network remote — over-approximated, so a relative path is refused too (the safe direction).
_LOCAL_REMOTE = re.compile(r"(?i)^(file://|[a-z]:[\\/]|[\\/])")


def qa_blocked_push_url(push_url: Callable[[], str], env: Mapping[str, str] | None = None) -> str | None:
    """THE QA push fence (RT-WORK-QA-NAMESPACE-PUSH-FENCE): in a QA namespace, the push URL when it is not a
    local path (the push must be refused), else None. ``push_url`` is read only inside a QA namespace.

    Every ``push origin`` site asks this before pushing: the Work writer and the batch landing (``lane_git``).
    """

    if not qa_namespace(env):
        return None
    url = str(push_url() or "").strip()
    return None if _LOCAL_REMOTE.match(url) else url


def assert_namespace_isolation(resolution: Any, *, env: Mapping[str, str] | None = None) -> None:
    """Fail fast when a namespaced process would resolve a store/home path outside its namespace."""
    source = os.environ if env is None else env
    ns_id = namespace_stamp(source)
    if not ns_id:
        return
    head = str(source.get("HERMES_HEAD_HOME") or "").strip() or None
    checked = (("store_root", resolution.store_root), ("HERMES_HOME", resolution.hermes_home), ("HERMES_HEAD_HOME", head))
    key = (ns_id, *(str(source.get(k) or "") for k in ("HERMES_DEPENDENCY_ROOT", "HERMES_NAMESPACES_DIR", "HERMES_HOME",
                                                       "LOCALAPPDATA")), *(str(v) for _, v in checked))
    if key in _VERIFIED:
        return
    try:
        item = layout(ns_id, source)
    except NamespaceRefused as exc:
        raise NamespaceIsolationViolation(exc.reason.value, exc.detail) from exc
    for label, path in checked:
        if path is None:
            continue
        where = item.classify(path)
        if where != "own":
            raise NamespaceIsolationViolation(
                Reason.ISOLATION.value,
                f"{label} {path} lies in {where}; namespace {ns_id!r} may only resolve paths inside {item.root}",
            )
    _VERIFIED.add(key)
