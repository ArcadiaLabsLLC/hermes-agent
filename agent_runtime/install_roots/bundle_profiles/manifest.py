"""A bundle profile manifest: which toolsets and features one Hermes distribution switches off.

One fork-owned YAML file per profile (``<profile>.yaml`` beside this module).
The manifest adds no switch of its own — every entry is applied through a
switch Hermes already has:

* ``toolsets.disabled`` -> config ``agent.disabled_toolsets``, which
  ``model_tools._select_tool_names`` subtracts LAST from every selection;
* ``config`` -> existing config keys (validated against
  ``hermes_cli.config_defaults.DEFAULT_CONFIG`` plus the few keys read with an
  in-code default, named in :data:`KEYS_READ_OUTSIDE_DEFAULTS`);
* ``environment`` -> variables an existing dependency already honours;
* ``refused_routes`` -> upstream routes refused caller-side
  (:mod:`agent_runtime.install_roots.bundle_profiles.route_gate`);
* ``packaging`` -> the import-closure walk's roots and switched-off modules,
  the optional extras the bundle ships, and the base distributions it omits
  (``scripts/bundle_profile_closure.py``); for a phone profile also its targets,
  the skill marker, and the compiled distributions it admits
  (``scripts/bundle_profile_gate.py``).

``unswitched`` records the matrix rows that have no existing switch, so the gap
is data a reader can see rather than a flag somebody invented.
"""

from __future__ import annotations

import copy
import dataclasses
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

from agent_runtime.vocabulary import yaml_io

__layer__ = "policy"

PROFILES_DIR = Path(__file__).resolve().parent
SCHEMA_VERSION = 1

#: Config keys Hermes reads with an in-code default and no DEFAULT_CONFIG entry.
#: Each names its reader, so the exception is checkable. The distribution switches
#: (default on = today's behaviour) are read through ``agent_runtime.install_roots.config_switch``
#: and live here rather than in upstream's DEFAULT_CONFIG, so the fork adds no lines
#: to that file.
KEYS_READ_OUTSIDE_DEFAULTS = {
    "delegation.worktree_isolation": "tools/delegate_tool_config.py::_get_worktree_isolation",
    "mcp.stdio_servers": "agent_runtime/mcp/environment.py::mcp_stdio_servers_allowed",
    "mcp.client": "agent_runtime/mcp/environment.py::mcp_client_enabled",
    "tts.piper.download_voices": "speech/synthesis/local.py::_load_piper_voice_for_config",
    "terminal.external_backends": "terminal_backends/backends.py::external_backends_allowed",
    "gateway.platform_adapters": "gateway/run_adapters.py::platform_adapters_allowed",
    "updates.checkout_bound": "agent_runtime/build_identity/checkout_probe.py::checkout_bound_enabled",
    "voice.mode_enabled": "tui_gateway/methods_voice.py::_voice_mode_available",
    # The phone switches (embedded-hermes plan Stage 2 steps 6 and 8, and the sign-in runner).
    "agent.provider_sdks": "agent_runtime/provider_connections/sdk_free/client.py::provider_sdks_enabled",
    "tui_gateway.pydantic_contracts": "agent_runtime/serve_methods/contracts/contract_seam.py::pydantic_contracts_enabled",
    "sessions.git_probe": "tui_gateway/git_probe.py::git_probe_enabled",
    # Upstream's own connectors switch (read with an in-code default, no DEFAULT_CONFIG entry).
    "tools.connectors.enabled": "tools/connectors/gateway/config.py::load_config",
    # ``providers.<slug>.enabled`` is upstream's per-provider switch (DEFAULT_CONFIG's ``providers``
    # is an empty mapping, so no slug is a default key).
    "providers.qwen-oauth.enabled": "hermes_cli/config_providers.py::is_provider_enabled",
    # The Launcher is the one model downloader (embedded-hermes plan D1-D3): default on = full Hermes.
    "local_models.downloads": "agent_runtime/install_roots/bundle_profiles/model_downloads.py::model_downloads_enabled",
    # Default ``binary`` (the git program); the phone profile picks ``dulwich`` (01-system-architecture.md § Which git
    # runs a sync).
    "realm_sync.git_backend": "agent_runtime/realm_git/git_plumbing.py::sync_git_backend",
    # Default OFF: sign-ins in the OS secure store (owner ruling 2026-09-28 item 4).
    "auth.os_secure_store": "hermes_cli/fork_install/desktop_secure_store.py::os_secure_store_enabled",
}


#: The targets a profile may name in ``packaging.targets``: the phones (CPython's own mobile platforms,
#: the interpreter the host app embeds). A desktop profile names none — it ships the installer's
#: interpreter (``interpreters.lock.json``). ``scripts/bundles/targets.TARGETS`` carries a row for
#: each (``tests/scripts/test_bundle_profile_package.py`` pins it); this module never imports the packager.
PACKAGING_TARGETS = ("android_arm64", "ios_arm64")

#: Phone targets for QA only, NEVER shipped: the Android emulator (x86_64) and the iPhone simulator, so a
#: phone bundle can be tried without a physical phone (row RT-PHONE-EMULATOR-TARGETS). A profile may not
#: name one (:func:`validate_manifest` refuses it); the packager builds one on request. Like a shipped
#: phone, the host app embeds CPython, so nothing is pinned. ``scripts/bundles/targets.TARGETS`` carries
#: a row for each.
QA_ONLY_PHONE_TARGETS = ("android_x86_64", "ios_arm64_simulator")

#: Every phone target, shipped or QA-only: the host app embeds the interpreter.
PHONE_TARGETS = (*PACKAGING_TARGETS, *QA_ONLY_PHONE_TARGETS)


class PoolScope(Enum):
    """What the packager's pool phase installs (``packaging.pool``; 04-boot-and-lifecycle.md § Before Stage 1 — the
    bundled-phone build).

    ``EXPORT``: the whole ``uv export`` of core + extras (the desktop: every base dependency has a wheel).
    ``CLOSURE``: only the distributions the profile's import closure needs (a phone profile omits base
    dependencies, and several of them have no phone wheel)."""

    EXPORT = "export"
    CLOSURE = "closure"


class ProfileManifestError(ValueError):
    """The manifest names something Hermes does not have, or is malformed."""


@dataclass(frozen=True)
class RefusedRoutes:
    feature: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class ProfileManifest:
    profile: str
    disabled_toolsets: tuple[str, ...]
    config: Mapping[str, Any]
    environment: Mapping[str, str]
    refused_routes: RefusedRoutes
    unswitched: tuple[Mapping[str, str], ...]
    packaging_roots: tuple[str, ...]
    switched_off_modules: tuple[str, ...]
    packaging_extras: tuple[str, ...] = ()
    omitted_distributions: tuple[Mapping[str, Any], ...] = ()
    # The packaging step (scripts/bundle_profile_package.py).
    #: agent resources shipped beside the code: a ``scripts/build/inputs.py`` RESOURCE_ENV name
    #: (``skills``) or a repo-relative directory (the harness skills); ``--verify`` checks each ships
    packaging_resources: tuple[str, ...] = ()
    #: bundled plugin directories (``plugins/<dir>``) that ship; an unlisted one is not packaged
    packaging_plugins: tuple[str, ...] = ()
    #: bundle-root-relative path or glob (``app/...``, ``site-packages/...``) -> why it is left out
    excluded_data: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: engine pack name -> the extras it carries OUTSIDE the core bundle (downloaded on first use)
    packaging_packs: Mapping[str, tuple[str, ...]] = dataclasses.field(default_factory=dict)
    #: base distribution -> how it is reached with no static import (stdlib ``zoneinfo`` loads
    #: ``tzdata``); the closure ships it, and refuses a name that is not a base dependency
    dynamic_distributions: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: requirement of a shipped distribution -> why a placeholder module stands in for it
    #: (``av`` under faster-whisper: arrays only); the closure never follows into it
    placeholder_distributions: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: ``scripts/bundle_profile_closure.TARGETS`` keys the bundle is built for; empty = the
    #: desktop installer's interpreter
    packaging_targets: tuple[str, ...] = ()
    #: when non-empty, a skill ships only if its ``platforms:`` frontmatter names one of these —
    #: the existing per-skill OS switch, so a phone ships only skills marked for phones
    packaging_skill_platforms: tuple[str, ...] = ()
    #: skills (frontmatter ``name:``) that also ship under ``packaging_skill_platforms``, their
    #: shipped ``SKILL.md`` marked for those platforms (RT-PHONE-SKILLS-NONE-MARKED: upstream's
    #: tracked skills name desktop OSes only, and the fork does not edit them)
    packaging_skill_names: tuple[str, ...] = ()
    #: compiled (non-pure-Python) distribution -> why the profile gate admits it
    admitted_native: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: distributions a phone ships as their pure-Python (``none-any``) wheel on every target, even where a
    #: compiled wheel exists for it: the pool keeps only that wheel's hash and the gate judges it so
    #: (owner RULED 2026-11-16 for dulwich: one behaviour on both phones, nothing compiled to admit)
    packaging_pure_wheels: tuple[str, ...] = ()
    #: ship the forced set's scanned-package modules under the sibling root the embedded entry mounts
    #: (``agent_runtime/install_roots/bundle_profiles/forced_tree.py``), never under the scanned ``tools/`` / ``plugins/``
    packaging_forced_sibling_tree: bool = False
    #: ship first-party modules without their ``#`` comments, line for line (scripts/bundles/strip_comments.py)
    packaging_strip_comments: bool = False
    #: ship first-party function docstrings emptied, line for line (scripts/bundles/strip_comments.py)
    packaging_strip_function_docstrings: bool = False
    #: ... and class and module docstrings too (needs ``packaging_strip_function_docstrings``)
    packaging_strip_class_and_module_docstrings: bool = False
    #: what the packager's pool phase installs (:class:`PoolScope`); absent = the whole export
    packaging_pool: PoolScope = PoolScope.EXPORT
    #: switched-off module -> why it ships anyway: a shipped module imports it lazily and unguarded on a
    #: path a device runs, so it joins the forced set (with its module-level imports) as a pinned module
    #: does. The judgement for a lazy edge the walk cannot see from kept code (it runs inside a forced
    #: module); ``scripts/bundle_profile_gate.py`` counts the lazy edges into unshipped modules left unjudged.
    packaging_forced_modules: Mapping[str, str] = dataclasses.field(default_factory=dict)
    #: module, or ``plugins/<dir>`` folder, that shipped code names and the bundle leaves out -> why no
    #: reachable path needs it; the packager refuses an absence not named here (scripts/bundles/judged_absences.py)
    packaging_left_out: Mapping[str, str] = dataclasses.field(default_factory=dict)


def manifest_path(profile: str) -> Path:
    return PROFILES_DIR / f"{profile}.yaml"


def load_profile(profile: str, *, validate: bool = True) -> ProfileManifest:
    """Read ``<profile>.yaml``; with ``validate`` every name is checked against Hermes."""
    path = manifest_path(profile)
    if not path.is_file():
        raise ProfileManifestError(f"no bundle profile manifest at {path}")
    return parse_manifest(yaml_io.load(path.read_text(encoding="utf-8")), validate=validate)


def _strings(value: Any, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ProfileManifestError(f"{where} must be a list of non-empty strings")
    return tuple(value)


def _mapping(value: Any, where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ProfileManifestError(f"{where} must be a mapping")
    return dict(value)


def _omitted(row: Any) -> dict:
    row = _mapping(row, "packaging.omitted_distributions[]")
    name, degrades = row.get("distribution"), row.get("degrades")
    if not isinstance(name, str) or not name or not isinstance(degrades, str) or not degrades:
        raise ProfileManifestError("packaging.omitted_distributions[] needs a distribution and what it degrades")
    imports = _strings(row.get("imports"), "packaging.omitted_distributions[].imports")
    if not imports:
        raise ProfileManifestError(f"omitted distribution {name!r} must name its import names")
    stand_in = row.get("stand_in")
    if stand_in is not None and (not isinstance(stand_in, str) or not stand_in):
        raise ProfileManifestError(f"omitted distribution {name!r}: stand_in names a module")
    dropped = _strings(row.get("dropped_extras"), "packaging.omitted_distributions[].dropped_extras")
    if any(not re.fullmatch(r"[A-Za-z0-9._-]+\[[A-Za-z0-9._-]+\]", entry) for entry in dropped):
        raise ProfileManifestError(f"omitted distribution {name!r}: dropped_extras entries are 'dist[extra]'")
    out = {"distribution": name, "imports": imports, "degrades": degrades}
    if dropped:
        # A shipped distribution's requested extra that requires this one ships WITHOUT that extra; the
        # closure proves the distribution still imports with this one absent (bundle_profile_closure).
        out["dropped_extras"] = dropped
    if stand_in:
        out["stand_in"] = stand_in  # a first-party module whose stand_in_modules() the entry registers
    return out


def _manifest_flag(value: Any, where: str) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ProfileManifestError(f"{where} must be true or false")
    return value


def _dist(name: str) -> str:
    """A distribution name as the lock spells it (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _reasons(value: Any, where: str) -> dict[str, str]:
    """A path -> non-empty reason mapping: every entry says why it exists."""
    value = _mapping(value, where)
    if not all(isinstance(k, str) and k and isinstance(v, str) and v.strip() for k, v in value.items()):
        raise ProfileManifestError(f"{where} must map names to non-empty reasons")
    return value


def _left_out(value: Any) -> dict[str, str]:
    """``packaging.left_out``: groups of ``{why, names}`` -> each name with its group's reason."""
    if value is not None and not isinstance(value, list):
        raise ProfileManifestError("packaging.left_out must be a list of {why, names}")
    out: dict[str, str] = {}
    for row in value or ():
        row = _mapping(row, "packaging.left_out[]")
        why, names = row.get("why"), _strings(row.get("names"), "packaging.left_out[].names")
        if not isinstance(why, str) or not why.strip() or not names:
            raise ProfileManifestError("packaging.left_out[] needs a why and the names it covers")
        twice = sorted(name for name in names if name in out)
        if twice:
            raise ProfileManifestError(f"packaging.left_out names twice: {twice}")
        out.update(dict.fromkeys(names, why))
    return out


def _pool_scope(value: Any) -> PoolScope:
    if value is None:
        return PoolScope.EXPORT
    try:
        return PoolScope(value)
    except ValueError:
        raise ProfileManifestError(
            f"packaging.pool must be one of {', '.join(s.value for s in PoolScope)}: got {value!r}") from None


def parse_manifest(data: Any, *, validate: bool = True) -> ProfileManifest:
    """Build a :class:`ProfileManifest` from parsed YAML."""
    data = _mapping(data, "manifest")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ProfileManifestError(f"schema_version must be {SCHEMA_VERSION}")
    profile = data.get("profile")
    if not isinstance(profile, str) or not profile:
        raise ProfileManifestError("profile must be a non-empty string")
    routes = _mapping(data.get("refused_routes"), "refused_routes")
    packaging = _mapping(data.get("packaging"), "packaging")
    environment = _mapping(data.get("environment"), "environment")
    if not all(isinstance(v, str) for v in environment.values()):
        raise ProfileManifestError("environment values must be strings")
    manifest = ProfileManifest(
        profile=profile,
        disabled_toolsets=_strings(_mapping(data.get("toolsets"), "toolsets").get("disabled"), "toolsets.disabled"),
        config=_mapping(data.get("config"), "config"),
        environment=environment,
        refused_routes=RefusedRoutes(
            feature=str(routes.get("feature") or ""),
            paths=_strings(routes.get("paths"), "refused_routes.paths"),
        ),
        unswitched=tuple(_mapping(row, "unswitched[]") for row in (data.get("unswitched") or [])),
        packaging_roots=_strings(packaging.get("roots"), "packaging.roots"),
        switched_off_modules=_strings(packaging.get("switched_off_modules"), "packaging.switched_off_modules"),
        packaging_extras=_strings(packaging.get("extras"), "packaging.extras"),
        omitted_distributions=tuple(_omitted(row) for row in (packaging.get("omitted_distributions") or [])),
        packaging_resources=_strings(packaging.get("resources"), "packaging.resources"),
        packaging_plugins=_strings(packaging.get("plugins"), "packaging.plugins"),
        excluded_data=_reasons(packaging.get("excluded_data"), "packaging.excluded_data"),
        packaging_packs={name: _strings(_mapping(pack, f"packaging.packs.{name}").get("extras"),
                                        f"packaging.packs.{name}.extras")
                         for name, pack in _mapping(packaging.get("packs"), "packaging.packs").items()},
        dynamic_distributions=_reasons(packaging.get("dynamic_distributions"), "packaging.dynamic_distributions"),
        placeholder_distributions=_reasons(packaging.get("placeholder_distributions"),
                                           "packaging.placeholder_distributions"),
        packaging_targets=_strings(packaging.get("targets"), "packaging.targets"),
        packaging_skill_platforms=_strings(packaging.get("skill_platforms"), "packaging.skill_platforms"),
        packaging_skill_names=_strings(packaging.get("skill_names"), "packaging.skill_names"),
        admitted_native=_reasons(packaging.get("admitted_native"), "packaging.admitted_native"),
        packaging_pure_wheels=_strings(packaging.get("pure_wheels"), "packaging.pure_wheels"),
        packaging_forced_sibling_tree=_manifest_flag(packaging.get("forced_sibling_tree"), "packaging.forced_sibling_tree"),
        packaging_strip_comments=_manifest_flag(packaging.get("strip_comments"), "packaging.strip_comments"),
        packaging_strip_function_docstrings=_manifest_flag(packaging.get("strip_function_docstrings"),
                                                           "packaging.strip_function_docstrings"),
        packaging_strip_class_and_module_docstrings=_manifest_flag(
            packaging.get("strip_class_and_module_docstrings"), "packaging.strip_class_and_module_docstrings"),
        packaging_pool=_pool_scope(packaging.get("pool")),
        packaging_forced_modules=_reasons(packaging.get("forced_modules"), "packaging.forced_modules"),
        packaging_left_out=_left_out(packaging.get("left_out")),
    )
    if validate:
        validate_manifest(manifest)
    return manifest


def _default_has(dotted: str) -> bool:
    from hermes_cli.config_defaults import DEFAULT_CONFIG

    node: Any = DEFAULT_CONFIG
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def validate_manifest(manifest: ProfileManifest) -> None:
    """Fail loud on a config key Hermes does not have — no invented switches. Whether each
    ``toolsets.disabled`` name is a real toolset is the chat-tools feature's question
    (``agent_runtime.chat_tools.refuse_unknown_profile_toolsets``), asked by the packager."""
    bad_keys = sorted(
        key for key in manifest.config
        if "." not in key or not (_default_has(key) or key in KEYS_READ_OUTSIDE_DEFAULTS)
    )
    if bad_keys:
        raise ProfileManifestError(f"config keys Hermes does not read: {bad_keys}")
    both = sorted({_dist(n) for n in manifest.packaging_pure_wheels} & {_dist(n) for n in manifest.admitted_native})
    if both:
        raise ProfileManifestError(f"packaging.pure_wheels and packaging.admitted_native both name: {both}")
    qa_only = [t for t in manifest.packaging_targets if t in QA_ONLY_PHONE_TARGETS]
    if qa_only:
        raise ProfileManifestError(f"packaging.targets names a QA-only target, never shipped: {qa_only}")
    unknown_targets = [t for t in manifest.packaging_targets if t not in PACKAGING_TARGETS]
    if unknown_targets:
        raise ProfileManifestError(f"packaging.targets names no packager target: {unknown_targets}")
    if manifest.refused_routes.paths and not manifest.refused_routes.feature:
        raise ProfileManifestError("refused_routes.feature must name the switched-off feature")


def apply_to_config(manifest: ProfileManifest, config: Mapping[str, Any]) -> dict:
    """Return a copy of ``config`` with the profile's switches applied.

    ``agent.disabled_toolsets`` becomes the union of what the config already
    disables and what the profile disables (order kept, config first); each
    ``config`` entry overwrites its dotted key.
    """
    result = copy.deepcopy(dict(config))
    agent = result.setdefault("agent", {})
    if not isinstance(agent, dict):
        raise ProfileManifestError("config.agent must be a mapping")
    existing = agent.get("disabled_toolsets") or []
    if isinstance(existing, str):
        existing = [existing]
    merged = list(dict.fromkeys([*existing, *manifest.disabled_toolsets]))
    agent["disabled_toolsets"] = merged
    for dotted, value in manifest.config.items():
        *parents, leaf = dotted.split(".")
        node = result
        for part in parents:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                raise ProfileManifestError(f"config key {dotted!r} crosses a non-mapping at {part!r}")
            node = child
        node[leaf] = copy.deepcopy(value)
    return result
