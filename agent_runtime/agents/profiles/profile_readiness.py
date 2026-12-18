from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, NamedTuple

from hermes_cli.auth import AuthError
from agent_runtime.providers import missing_runtime_packages, probe_runtime_provider, runtime_package_scope

from agent_runtime.install_roots import contains_path_tokens, path_token_issues
from agent_runtime.mcp import mcp_server_issues
from agent_runtime.store import cached_yaml_file
from agent_runtime.agents.profiles.profile_context import persona_profile_context, resolve_persona_profile
from agent_runtime.skills import SKILL_HASH_MISMATCH, harness_skill_hash_states, skill_pointers
from agent_runtime.vocabulary import skill_pointer_row

__layer__ = "stores"

READINESS_READY = "ready"
READINESS_MISSING_PROFILE = "missing_profile"
READINESS_CONFIG_ERROR = "config_error"
READINESS_AUTH_ATTENTION = "auth_attention"
READINESS_MCP_ATTENTION = "mcp_attention"
READINESS_MISSING_SKILL = "missing_skill"
READINESS_SKILL_COLLISION = "skill_collision"
READINESS_SKILL_INVALID_SOURCE = "skill_invalid_source"
READINESS_SKILL_HASH_MISMATCH = "skill_hash_mismatch"
READINESS_RUNTIME_DEPENDENCY_MISSING = "runtime_dependency_missing"


class ReadinessIssue(NamedTuple):
    """One readiness finding: its code (a ``READINESS_*`` name) and the line the operator reads."""

    code: str
    summary: str

#: The UNPATCHED ``hermes_cli.runtime_provider.resolve_runtime_provider``, captured on first use.
#: The provider stack loads lazily (PEP 562 below): a store-only import of this module — the
#: persona package at plugin load, under a cold ``harness gateway peers list`` — must not pay for it.
_RUNTIME_PROVIDER_RESOLVER = None


def __getattr__(name: str):
    if name != "resolve_runtime_provider":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    global _RUNTIME_PROVIDER_RESOLVER
    from hermes_cli.runtime_provider import resolve_runtime_provider

    _RUNTIME_PROVIDER_RESOLVER = resolve_runtime_provider
    globals()[name] = resolve_runtime_provider
    return resolve_runtime_provider


def _runtime_provider_resolver():
    """This module's ``resolve_runtime_provider`` — a test's patch when one is set — loaded on first use."""
    return globals().get("resolve_runtime_provider") or __getattr__("resolve_runtime_provider")

_SEVERITY = {
    READINESS_MISSING_PROFILE: 60,
    READINESS_RUNTIME_DEPENDENCY_MISSING: 50,
    READINESS_CONFIG_ERROR: 40,
    READINESS_AUTH_ATTENTION: 30,
    READINESS_MCP_ATTENTION: 20,
    READINESS_SKILL_HASH_MISMATCH: 15,
    READINESS_SKILL_COLLISION: 16,
    READINESS_SKILL_INVALID_SOURCE: 17,
    READINESS_MISSING_SKILL: 10,
    READINESS_READY: 0,
}


def _local_skill_names(persona) -> list[str]:
    """The skill names ``persona``'s pointers name in this machine's shared folder (``local/<skill>``)."""
    return [pointer.skill for pointer in skill_pointers(persona.skills) if pointer.realm_id is None]


def _skill_hash_split(skills: list[str]) -> tuple[list[str], list[str]]:
    """The persona's canonical skills, split into ``differs`` and ``never read``.

    ONE walk for both halves — the read is a content hash over every package, so
    asking twice would double the most expensive term in the readiness walk
    (770 ms cold; see the memo refusal below).
    """

    states = harness_skill_hash_states(skills)
    return (
        [state.skill for state in states if state.state == SKILL_HASH_MISMATCH],
        [state.skill for state in states if not state.compared],
    )


# WHY THERE IS NO PER-PERSONA MEMO OVER THIS WALK (W2-H2, refused 2026-08-22).
#
# The obvious remedy for "the snapshot re-runs this per persona per build" is a
# memo keyed on the persona's inputs. It is refused, and the refusal is written
# here rather than left to be re-derived by the next person who reaches for it.
#
# What the walk READS: the persona's own fields; the profile binding (profiles
# root, ``profile.yaml``, the ``active_profile`` pointer); ``config.yaml``'s
# content; ``machine_roots.json``; and — this is the one that decides it — the
# CONTENT of every resolved skill package, because ``content_hash`` /
# ``installed_hash`` / ``hash_matches_expected`` / ``skill_hash_mismatches`` are
# in the returned row. A memo that skipped that input would serve a stale hash
# verdict after a skill edit: the artifact-stat anti-pattern (a key over fewer
# inputs than the body reads), which this repo has already paid for once.
#
# What an HONEST key would therefore cost: the resolver walk to learn which
# packages are selected, then the per-package stat set over each. That is
# precisely the key ``agent_runtime.skills.content_hash.skill_package_content_hash`` already
# computes and already caches for the process (``content_hash._CONTENT_HASH_CACHE``, keyed on
# every package file's mtime_ns+size), one layer below this function — so the
# memo's key would duplicate, at this layer, the majority of the work it was
# added to skip.
#
# The measurement says the same thing in milliseconds. Against the operator's
# real profiles root, 5 runtime personas, 2026-08-22: this walk costs 947 ms on
# the first build in a process and 146 ms on every build after it, of which the
# skill term (resolve + content hashes + compatibility) is 770 ms cold and about
# 99 ms steady — and the parts an honest key would have to re-do are ~102 of
# those 146 ms. A new cache class that saves ~44 ms and can go stale is a
# liability, not a remedy.
#
# The cost the drop actually feels lives in the OTHER half of the
# ``agents_readiness`` section (3,054 ms of the 4,001 ms first build): the
# tool-visibility resolve and its ``check_fn`` sweep. That half is now timed
# separately and reported on the ``snapshot_agents_readiness`` receipt in
# ``agent.log`` (``snapshot._log_agents_readiness_split``), and it is what
# W2-H1's grace-window backoff addresses.
def readiness_walk_scope():
    """The width of one readiness walk: package answers are read once inside it.

    Every walk (the snapshot's roster walk, one agent's live ``persona`` row) asks the
    same interpreter the same package question per agent; this scope answers it once
    (the providers feature's ``runtime_package_scope``). Never wrap a span that installs packages.
    """

    return runtime_package_scope()


@dataclass
class _ReadinessFindings:
    """What one readiness walk found, filled in by the walk's named steps in order.

    Mutable on purpose: a step that raises inside a bound profile leaves every earlier step's
    findings standing beside the ``config_error`` it becomes (``_walk_bound_profile``).
    """

    required_mcp: list[str]
    machine_root_issues: list[dict[str, Any]]
    issues: list[ReadinessIssue] = field(default_factory=list)
    skill_resolutions: list[dict[str, Any]] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    skill_hash_mismatches: list[str] = field(default_factory=list)
    skill_hash_absent: list[str] = field(default_factory=list)
    missing_mcp: list[str] = field(default_factory=list)

    def add_issue(self, issue: tuple[str, str] | None) -> None:
        """Record a step's issue, when it found one."""
        if issue:
            self.issues.append(ReadinessIssue(*issue))


class _ProfileWalk(Enum):
    """Which walk a persona's profile binding gets."""

    BINDING_ISSUE = "binding_issue"  # the binding itself is not ready: its own issue is the finding
    BOUND_PROFILE = "bound_profile"  # a profile home: walked inside its context, config read
    NO_PROFILE_HOME = "no_profile_home"  # ready, no home: every required MCP server is missing


def _profile_walk(binding) -> _ProfileWalk:
    if binding.readiness != READINESS_READY:
        return _ProfileWalk.BINDING_ISSUE
    if binding.profile_home is not None:
        return _ProfileWalk.BOUND_PROFILE
    return _ProfileWalk.NO_PROFILE_HOME


def profile_readiness_for_persona(
    persona, *, task=None, stage=None, skill_resolver=None
) -> dict[str, Any]:
    """One persona's readiness row: the walk its binding gets, its issues, the dominant one and the evidence."""
    # ``task`` / ``stage`` are accepted and DELIBERATELY ignored. They are not
    # residue: `test_profile_readiness_requires_explicit_mcp_declaration_for_
    # visual_scope` calls this WITH a visual-scoped task precisely to prove that
    # a work description can no longer manufacture a `launcher_qa` requirement
    # (the policy S64 retired). Removing them would delete that regression pin's
    # only vector. The rest of the chain — `resolve_mcp_admission`,
    # `_requested_servers`, `effective_required_mcp_servers` — had no such pin
    # and lost the parameters at S66.
    binding = resolve_persona_profile(persona)
    findings = _ReadinessFindings(
        required_mcp=effective_required_mcp_servers(persona),
        machine_root_issues=_persona_path_token_issues(persona),
    )
    _WALKS[_profile_walk(binding)](findings, persona, binding, skill_resolver)
    verdict = _dominant_issue([*findings.issues, *_skill_issues(findings), *_mcp_issues(findings)])
    return _readiness_payload(persona, binding, findings, verdict)


def _walk_binding_issue(findings: _ReadinessFindings, persona, binding, skill_resolver) -> None:
    findings.add_issue((binding.readiness, binding.summary))


def _walk_bound_profile(findings: _ReadinessFindings, persona, binding, skill_resolver) -> None:
    try:
        # CONTEXT-LOCAL binding, deliberately — not the env-exporting
        # ``persona_profile_context``. This walk runs on the snapshot
        # builder thread every 2-4 s in a live ``harness serve`` and takes
        # no ``WORKDIR_LOCK``, so the env mode's save/mutate/restore was a
        # lost-update race AND made every ambient ``get_hermes_home()``
        # reader on every other thread resolve THIS persona's profile for
        # the width of the walk (2026-08-23: chat turns overlapping a walk
        # billed 1,796 / 2,343 ms of context build with 3 / 6 visibility
        # bundle rebuilds, against 453 ms for a bundle-free turn).
        #
        # Sound because the walk reaches no env-pinned reader: it spawns no
        # subprocess and drives no plugin, its skill/config/machine-root
        # reads all resolve through ``get_hermes_home()`` (ContextVar-first)
        # or an explicit path, and the ONE raw-env reader it does reach —
        # ``hermes_cli.auth._auth_file_path`` on the provider probe
        # below — now reads ``get_hermes_auth_home()``, which this mode
        # binds context-locally. See ``persona_profile_context``.
        with persona_profile_context(binding):
            _read_skills(findings, persona, skill_resolver)
            _read_profile_mcp(findings, binding)
            _read_runtime_issues(findings, persona)
    except Exception as exc:  # pragma: no cover - defensive, covered by behavior tests with monkeypatch
        findings.add_issue((READINESS_CONFIG_ERROR, f"Profile config read failed: {type(exc).__name__}"))


def _walk_no_profile_home(findings: _ReadinessFindings, persona, binding, skill_resolver) -> None:
    _read_skills(findings, persona, skill_resolver)
    findings.missing_mcp = list(findings.required_mcp)
    _read_runtime_issues(findings, persona)


_WALKS: dict[_ProfileWalk, Callable[..., None]] = {
    _ProfileWalk.BINDING_ISSUE: _walk_binding_issue,
    _ProfileWalk.BOUND_PROFILE: _walk_bound_profile,
    _ProfileWalk.NO_PROFILE_HOME: _walk_no_profile_home,
}


def _read_skills(findings: _ReadinessFindings, persona, skill_resolver) -> None:
    """The persona's skill rows, the missing ones and the hash halves."""
    findings.skill_resolutions = _resolve_skill_names(list(persona.skills), skill_resolver=skill_resolver)
    findings.missing_skills = _missing_skill_ids(findings.skill_resolutions)
    findings.skill_hash_mismatches, findings.skill_hash_absent = _skill_hash_split(_local_skill_names(persona))


def _read_profile_mcp(findings: _ReadinessFindings, binding) -> None:
    """The required MCP servers the profile config lacks, and its declarations that cannot be used here."""
    raw = cached_yaml_file(binding.profile_home / "config.yaml", default={}) or {}
    configured_mcp = _configured_mcp_server_names(raw)
    findings.missing_mcp = [name for name in findings.required_mcp if name not in configured_mcp]
    # A server that IS configured but whose machine binding cannot
    # resolve here (unbound logical root, root bound to a path that
    # no longer exists, gated to another OS) is not "present" — it
    # would be dropped before spawn. Report the typed reason rather
    # than letting the agent discover a dead path at tool time.
    #
    # The same lane also carries canonical-template drift, which is
    # blocking as of 2026-08-01: a block that matches the template
    # only up to a fallback living in another repo is a declaration
    # nobody can trust, and it fails here loudly rather than at tool
    # time. Report-only — readiness never rewrites a config; the
    # issue's fix_hint carries the pasteable canonical block.
    #
    # SCOPE (widened 2026-08-01, ledger item 10). ``required`` is
    # passed as a scope, not a filter: the lane validates the
    # required names AND every configured block that has a canonical
    # template. The two classes answer different questions —
    # "this DECLARATION is wrong" is a defect whoever requires it,
    # while "this server is MISSING" (``missing_mcp`` above) only
    # means anything against a requirement and stays required-scoped.
    # Scoping both to ``required`` is what made the blocking drift
    # check evaluate nothing on the live snapshot lane, where every
    # persona's required list is empty.
    findings.machine_root_issues.extend(
        issue.row() for issue in mcp_server_issues(configured_mcp_servers(raw), required=findings.required_mcp)
    )


def _read_runtime_issues(findings: _ReadinessFindings, persona) -> None:
    """The runtime packages this build lacks for the persona, then its provider's verdict."""
    findings.add_issue(_runtime_dependency_issue(persona))
    findings.add_issue(_provider_issue(persona))


def _skill_ids_with_status(skill_resolutions: list[dict[str, Any]], status: str) -> list[str]:
    return [row["skill_id"] for row in skill_resolutions if row["status"] == status]


def _skill_issues(findings: _ReadinessFindings) -> list[ReadinessIssue]:
    """One issue per skill check that found ids, in ladder order."""
    rows = findings.skill_resolutions
    checks = (
        (READINESS_MISSING_SKILL, "Missing skills: ", findings.missing_skills),
        (READINESS_SKILL_COLLISION, "Skill collisions: ", _skill_ids_with_status(rows, "collision")),
        (READINESS_SKILL_INVALID_SOURCE, "Harness skills must resolve from shared_core: ",
         _skill_ids_with_status(rows, "invalid_source")),
        (READINESS_SKILL_HASH_MISMATCH, "Skill hash mismatch: ", findings.skill_hash_mismatches),
    )
    return [ReadinessIssue(code, prefix + ", ".join(ids)) for code, prefix, ids in checks if ids]


def _mcp_issues(findings: _ReadinessFindings) -> list[ReadinessIssue]:
    """The missing required MCP servers, then one issue per unusable declaration (with its fix)."""
    issues = []
    if findings.missing_mcp:
        issues.append(ReadinessIssue(READINESS_MCP_ATTENTION, f"Missing MCP servers: {', '.join(findings.missing_mcp)}"))
    for row in findings.machine_root_issues:
        summary = f"{row['summary']} — fix: {row['fix_hint']}" if row.get("fix_hint") else row["summary"]
        issues.append(ReadinessIssue(READINESS_MCP_ATTENTION, summary))
    return issues


def _readiness_payload(persona, binding, findings: _ReadinessFindings, verdict: ReadinessIssue) -> dict[str, Any]:
    return {
        "readiness": verdict.code,
        "summary": verdict.summary,
        "hermes_profile": binding.hermes_profile,
        "skills": [skill_pointer_row(pointer) for pointer in skill_pointers(persona.skills)],
        "missing_skills": findings.missing_skills,
        "skill_hash_mismatches": findings.skill_hash_mismatches,
        # The companion that makes the line above a positive claim: without
        # it an empty mismatch list reads identically for "both packages
        # were read and agreed" and "there was no installed package to
        # read". DATA, deliberately not a new readiness CODE — a canonical
        # skill with no shared package already reaches the ladder as
        # ``missing_skill`` (nothing resolves the id) or
        # ``skill_invalid_source`` (something outside shared_core does), and
        # a third code answering the same question is the duplicate
        # authority this file has no room for.
        "skill_hash_absent": findings.skill_hash_absent,
        "skill_resolutions": findings.skill_resolutions,
        "required_mcp_servers": list(persona.required_mcp_servers),
        "effective_required_mcp_servers": list(findings.required_mcp),
        "missing_mcp_servers": findings.missing_mcp,
        # Binding failures AND canonical-template drift. One list because both
        # now mean the same thing to an operator: this MCP declaration is not
        # usable as written. (The separate advisory ``mcp_template_drift`` key
        # is retired with the advisory class it existed for.)
        "machine_root_issues": findings.machine_root_issues,
    }


def _dominant_issue(issues: list[ReadinessIssue]) -> ReadinessIssue:
    """The most severe issue (the first of equals), or ready when there is none."""
    if not issues:
        return ReadinessIssue(READINESS_READY, "ready")
    return max(issues, key=lambda item: _SEVERITY.get(item.code, 0))


# Provider readiness TTL memo.
#
# ``resolve_runtime_provider`` selects a credential and, when a token is near
# expiry, performs a LIVE OAuth refresh (``refresh_codex_oauth_pure``, ~2.8s and
# the dominant 8s↔20s snapshot variance driver, measured 2026-07-23). A snapshot
# is a read-only observability build and must NOT do a network round-trip per
# agent per build. Cleanly separating "inspect cached token state" from "refresh"
# lives deep in the auth credential pool and would risk changing auth semantics
# (explicitly out of scope), so this caches the READINESS ANSWER with a short TTL
# instead: the same resolve (and, on the TTL boundary, the same possible refresh)
# runs at most once per 60s per (provider, model), and a genuinely expired
# credential surfaces the SAME ``auth_attention`` answer it does today — just
# without a per-build refresh. The memo also keys on the resolver's identity, so
# a monkeypatched/hot-swapped ``resolve_runtime_provider`` invalidates the entry
# immediately (same pattern as ``_installed_skill_catalog``).
#
# The key MUST carry the active profile/auth scope, not just (provider, model):
# ``_provider_issue`` runs inside ``persona_profile_context``, which diverts the
# Hermes home and the shared-auth home context-locally so
# ``resolve_runtime_provider`` reads PER-PROFILE config and secrets. Keyed on
# (provider, model) alone, the first profile's verdict leaks to every other
# profile requesting the same pair within the TTL — one build could show agent B
# "ready" on agent A's credentials (or falsely flag A with B's auth_attention).
# Both components resolve through the ContextVar-first accessors INSIDE this
# call, so the key reflects the CALLER's active binding rather than whatever
# scope happens to own the process env right now (env writes are process-wide;
# the ContextVars are per-task — see agent_runtime/agents/profiles/profile_context.py).
_PROVIDER_ISSUE_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class _ProviderIssueEntry:
    """One memoised provider verdict: when it was read, by which resolver, and the answer."""

    at: float
    fn: Any
    issue: ReadinessIssue | None


_provider_issue_memo: dict[tuple[str, str, str, str], _ProviderIssueEntry] = {}


def _provider_issue_cache_clear() -> None:
    """Test hook — drop the provider readiness TTL memo."""
    _provider_issue_memo.clear()


def _is_local_llama(provider) -> bool:
    from agent_runtime.providers import is_local_llama_provider

    return is_local_llama_provider(provider)


def _reads_local_llama(provider) -> bool:
    """Whether this provider is the local engine and this build carries it (the phone leaves it out)."""
    from agent_runtime.install_roots import runs_here

    return runs_here("agent_runtime.providers.local_llama") and _is_local_llama(provider)


def _local_llama_issue(model) -> ReadinessIssue | None:
    """A local model reads ready when the catalog lists it selectable.

    Saved local identity is not an API-key credential. Live readiness is checked at the model lease
    boundary; do not hide the configurable agent merely because its local server is off or this
    probe is out of process."""
    from agent_runtime.providers import local_llama_catalog_visibility as catalog_visibility

    if any(row["model_id"] == model and row["selectable"] for row in catalog_visibility()["models"]):
        return None
    return ReadinessIssue(READINESS_CONFIG_ERROR, "Configure the selected local llama model on this installation")


def _provider_issue(persona) -> ReadinessIssue | None:
    """The persona's provider verdict: the local engine's catalog, nothing to check, or the memoised probe."""
    provider = getattr(persona, "provider", None)
    model = getattr(persona, "model", None)
    if _reads_local_llama(provider):
        return _local_llama_issue(model)
    if not provider and not model:
        return None
    return _memoised_provider_issue(provider, model)


def _provider_issue_key(provider, model) -> tuple[str, str, str, str]:
    """The memo key: the active profile home and auth home, then the provider and model."""
    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_auth_home

    # BOTH components are ContextVar-aware resolvers, never raw env reads. Under
    # ``persona_profile_context`` there IS no env mirror to read — the binding is
    # context-local — and under the env-exporting mode the two channels agree,
    # so the resolvers are correct in both and the raw reads were correct in
    # only one. The rule the auth component was always written to: the key must
    # mirror the auth store selection's ACTUAL input, and
    # ``hermes_cli/auth.py::_auth_file_path`` consumes ``get_hermes_auth_home()``.
    return (str(get_hermes_home()), get_hermes_auth_home(), str(provider or ""), str(model or ""))


def _memoised_provider_issue(provider, model) -> ReadinessIssue | None:
    import time

    key = _provider_issue_key(provider, model)
    fn = _runtime_provider_resolver()
    now = time.monotonic()
    entry = _provider_issue_memo.get(key)
    if entry is not None and entry.fn is fn and now - entry.at < _PROVIDER_ISSUE_TTL_SECONDS:
        return entry.issue
    issue = _compute_provider_issue(fn, provider, model)
    _provider_issue_memo[key] = _ProviderIssueEntry(at=now, fn=fn, issue=issue)
    return issue


def cached_provider_readiness(persona) -> dict[str, str | None]:
    """The provider verdict the last readiness walk left in the memo, read and never probed.

    ``{"provider": "ready" | "not_ready" | "unknown", "reason": ...}``: ``unknown`` when no current memo
    entry exists (no walk ran inside the TTL, or a persona with nothing to check); ``reason`` is
    ``auth_failed`` for a refused sign-in, the memo's own issue code otherwise. The first send's accept
    reads this instead of walking a cold profile (RT-PKG-THE-FIRST-SEND-REUSES-OR-PLACES-ONE-INSTANCE-ONCE, D3).
    """
    import time

    provider, model = getattr(persona, "provider", None), getattr(persona, "model", None)
    entry = _provider_issue_memo.get(_provider_issue_key(provider, model)) if provider or model else None
    if entry is None or time.monotonic() - entry.at >= _PROVIDER_ISSUE_TTL_SECONDS:
        return {"provider": "unknown", "reason": None}
    if entry.issue is None:
        return {"provider": "ready", "reason": None}
    reason = "auth_failed" if entry.issue.code == READINESS_AUTH_ATTENTION else entry.issue.code
    return {"provider": "not_ready", "reason": reason}


def _compute_provider_issue(resolver, provider, model) -> ReadinessIssue | None:
    if resolver is _RUNTIME_PROVIDER_RESOLVER:
        if provider == "openai-codex":
            return _codex_provider_issue()
        # Readiness is a READ: the resolved runtime dict is discarded below —
        # only whether it RAISED is used. The plain resolver would nevertheless
        # advance a round-robin credential pool and rewrite the whole credential
        # store to persist the cursor, so an unattended build moves
        # ``auth.json`` with no credential change. That file is read by this
        # very pass and is NOT in the snapshot's declared input closure, so the
        # moved bytes buy a false cache HIT rather than a rebuild (MCF-16) —
        # the same class as the codex branch above, which already refuses to
        # refresh during a snapshot. Route through the named non-persisting
        # entry point; a monkeypatched resolver stands in for the whole
        # function and is called as supplied.
        resolver = probe_runtime_provider
    try:
        resolver(requested=provider, target_model=model)
    except AuthError as exc:
        return ReadinessIssue(READINESS_AUTH_ATTENTION, _safe_provider_summary(str(exc)))
    except Exception as exc:
        return ReadinessIssue(READINESS_CONFIG_ERROR, f"Provider readiness check failed: {type(exc).__name__}")
    return None


def _codex_provider_issue() -> ReadinessIssue | None:
    """Codex readiness, answered by the RUN PATH's credential sources — read-only.

    Was ``_pooled_provider_issue``, and the rename is the fix: it asked
    ``load_pool("openai-codex").peek()`` and nothing else, so it reported
    attention off the pool alone while the turn it was describing was being
    served by ``resolve_codex_runtime_credentials()`` from the singleton token
    set in the auth store. One authority answered the card and a different one
    answered the request. A pool entry inside an exhaustion cooldown — up to an
    hour by default, longer for a persisted 429 reset — put an amber
    "Provider credential attention required" line on an agent whose every turn
    succeeded.

    The order and both sources now live beside the run path they mirror, in
    ``agent_runtime.providers.probes.codex_credentials_resolvable_read_only``; the
    reason they cannot be answered by simply calling the resolver is written
    there and at ``codex_auth_store_credentials_present``. What has NOT changed
    is why this branch exists at all (MCF-16): readiness refreshes no token,
    advances no rotation cursor and writes no byte of the credential store,
    which the plain resolver would do on a file the snapshot's fingerprint does
    not declare.
    """

    try:
        from agent_runtime.providers import codex_credentials_resolvable_read_only

        resolvable = codex_credentials_resolvable_read_only()
    except Exception as exc:
        return ReadinessIssue(READINESS_CONFIG_ERROR, f"Provider readiness check failed: {type(exc).__name__}")
    if not resolvable:
        return ReadinessIssue(READINESS_AUTH_ATTENTION, "Provider credential attention required")
    return None


def _runtime_dependency_issue(persona) -> ReadinessIssue | None:
    from agent_runtime.providers import packages_this_build_needs

    # MUTATION: skip packages_this_build_needs and a phone persona on openai reads "Missing runtime
    # packages: openai" (tests/agent_runtime/test_provider_packages_one_answer.py).
    missing = packages_this_build_needs(missing_runtime_packages(
        provider=getattr(persona, "provider", None),
        api_mode=getattr(persona, "api_mode", None),
        model=getattr(persona, "model", None),
    ))
    if not missing:
        return None
    return ReadinessIssue(READINESS_RUNTIME_DEPENDENCY_MISSING, f"Missing runtime packages: {', '.join(missing)}")


def _safe_provider_summary(message: str) -> str:
    text = str(message or "provider credential attention required")
    for unsafe in ("api_key", "API key", "access_token", "refresh_token", "Authorization"):
        text = text.replace(unsafe, "credential")
    return text


#: The three accepted spellings of a config's MCP server map, merged in this order.
_MCP_SERVER_KEY_PATHS = (("mcp", "servers"), ("mcp_servers",), ("mcpServers",))


def _config_node(raw: dict[str, Any], key_path: tuple[str, ...]) -> Any:
    node: Any = raw
    for key in key_path:
        node = node.get(key) if isinstance(node, dict) else None
    return node


def configured_mcp_servers(raw: dict[str, Any]) -> dict[str, Any]:
    """Merged ``mcp_servers`` map across the three accepted config spellings."""

    merged: dict[str, Any] = {}
    for key_path in _MCP_SERVER_KEY_PATHS:
        node = _config_node(raw, key_path)
        if isinstance(node, dict):
            merged.update((str(name), cfg) for name, cfg in node.items())
    return merged


def _configured_mcp_server_names(raw: dict[str, Any]) -> set[str]:
    return set(configured_mcp_servers(raw))


def declared_mcp_server_names(persona) -> list[str]:
    """Every MCP server this persona DECLARES — required plus profile-configured.

    ``required_mcp_servers`` is the persona's explicit dependency; the profile's
    ``mcp_servers`` config block is the surface it would actually be handed on a
    lane that runs discovery. Both are declarations, and a lane that registers
    neither drops both, so the capability accounting in ``mcp_lane`` reads the
    union.

    A persona with no bound profile contributes only its ``required_mcp_servers``:
    it inherits whatever profile the process happens to be running under, and
    attributing the ambient operator config to it would make this probe answer
    differently depending on ``HERMES_HOME`` — the exact class of lie this
    module exists to retire.

    Cheap by construction: the profile binding is path arithmetic and the config
    read is the same mtime-cached parse ``profile_readiness_for_persona`` already
    performs. Never raises — a declaration probe must not be able to break a
    visibility resolve.
    """

    names = set(effective_required_mcp_servers(persona))
    try:
        binding = resolve_persona_profile(persona)
        if binding.profile_home is not None:
            raw = cached_yaml_file(binding.profile_home / "config.yaml", default={}) or {}
            names.update(_configured_mcp_server_names(raw))
    except Exception:  # pragma: no cover - defensive; declaration probe is best-effort
        pass
    return sorted(names)


def _persona_path_token_issues(persona) -> list[dict[str, Any]]:
    """Typed issues for persona path fields whose tokens never expanded.

    ``agent_runtime.store.config`` expands ``${roots.…}`` at load time; a token that
    is still literal here means resolution failed, and the persona would
    otherwise run against a path that cannot exist. Surfacing it as readiness
    keeps the failure visible instead of degrading into a silent no-workdir.
    """

    scope = getattr(persona, "repo_scope", None)
    if not contains_path_tokens(scope):
        return []
    persona_id = str(getattr(persona, "id", "") or "persona")
    return [
        issue.row()
        for issue in path_token_issues(
            scope, field=f"agent_runtime.personas.{persona_id}.repo_scope"
        )
    ]


def _resolve_skill_names(
    skill_names: list[str], *, skill_resolver=None
) -> list[dict[str, Any]]:
    """One resolution row per skill pointer, each resolved in the folder it names.

    A stored bare name is no pointer and is not checked. A caller's resolver shares its per-root
    registry map, one walk per folder."""
    from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS
    from agent_runtime.skills import resolve_skill_pointer

    pointers = skill_pointers(skill_names)
    if not pointers:
        return []
    registries = getattr(skill_resolver, "_root_registries", None)
    rows: list[dict[str, Any]] = []
    for pointer in pointers:  # each once (skill_pointers)
        resolution = resolve_skill_pointer(pointer, _root_registries=registries)
        if resolution is None:
            continue
        canonical = pointer.skill if pointer.realm_id is None and pointer.skill in CANONICAL_SHARED_SKILL_IDS else None
        rows.append(_skill_resolution_row(str(pointer), resolution, canonical, skill_resolver))
    return rows


def _package_hash(candidate, skill_resolver) -> str | None:
    """A resolved package's content hash, through the caller's resolver when it has one."""
    from agent_runtime.skills import skill_package_content_hash

    if skill_resolver is not None:
        return skill_resolver.content_hash(candidate)
    return skill_package_content_hash(candidate.skill_dir, candidate.skill_md)


def _expected_hash(canonical_skill: str | None) -> str | None:
    """The shipped package's hash for a canonical shared skill, when its manifest is on disk."""
    from agent_runtime.skills import harness_skill_source, skill_package_content_hash

    if canonical_skill is None:
        return None
    manifest = harness_skill_source(canonical_skill)
    return skill_package_content_hash(manifest.parent, manifest) if manifest.is_file() else None


def _skill_resolution_row(skill_id: str, resolution, canonical_skill: str | None, skill_resolver) -> dict[str, Any]:
    from agent_runtime.skills import skill_runtime_compatibility

    selected = resolution.candidates[0] if len(resolution.candidates) == 1 else None
    standard = skill_runtime_compatibility(selected, surface="mission_chat", root_node_mode=False)
    root_node = skill_runtime_compatibility(selected, surface="mission_worker", root_node_mode=True)
    installed_hash = _package_hash(selected, skill_resolver) if selected else None
    expected_hash = _expected_hash(canonical_skill)
    candidates = [
        {"source_kind": candidate.source_kind, "content_hash": _package_hash(candidate, skill_resolver)}
        for candidate in resolution.candidates
    ]
    return {
        "skill_id": skill_id,
        "status": resolution.status,
        "source_kind": selected.source_kind if selected else None,
        "content_hash": installed_hash,
        "installed_hash": installed_hash,
        "expected_hash": expected_hash,
        "hash_matches_expected": (
            installed_hash == expected_hash if expected_hash is not None and installed_hash is not None else None
        ),
        "loadable": bool(
            resolution.status == "resolved" and (standard.get("compatible") or root_node.get("compatible"))
        ),
        "loadability": {"mission_chat": standard, "root_node": root_node},
        "candidate_count": len(resolution.candidates),
        "candidates": candidates,
    }


def _missing_skill_ids(skill_resolutions: list[dict[str, Any]]) -> list[str]:
    """Missing-skill ids derived from already-resolved rows.

    Single source of truth for "missing" (the resolver's ``status == 'missing'``)
    so ``profile_readiness_for_persona`` derives the missing set from the rows it
    already computed instead of walking the resolver a second time.
    """

    return _skill_ids_with_status(skill_resolutions, "missing")


# S54 removed ``_missing_skill_names``, a compatibility wrapper over
# ``_missing_skill_ids(_resolve_skill_names(...))``. Re-verified dead AFTER item
# 10 (d89059dd7) landed in this file: that commit did not touch it, and the
# canonical resolver pair it wrapped is what readiness actually calls.

def effective_required_mcp_servers(persona) -> list[str]:
    """Return only servers declared by the persona/profile authority.

    S64 retired the role/work-description policy that once widened this set;
    S66 removed the ``task`` / ``stage`` parameters that were kept "for caller
    compatibility" behind it. Nothing passed them and nothing read them, so the
    signature now states the rule the body already enforced: **only a
    declaration can create an MCP requirement.**
    """

    return list(getattr(persona, "required_mcp_servers", []) or [])
