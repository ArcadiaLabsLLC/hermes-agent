"""Whether a profile is ready to run: the readiness walk over its binding, skills, MCP servers and provider, and its verdict row."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterator

from agent_runtime.providers import runtime_package_scope

from agent_runtime.install_roots import contains_path_tokens, path_token_issues
from agent_runtime.mcp import mcp_server_issues
from agent_runtime.vocabulary import cached_yaml_file, one_reading
from agent_runtime.mcp import configured_mcp_server_names, configured_mcp_servers, effective_required_mcp_servers
from agent_runtime.agent_readiness.profile_context import persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.agent_readiness.provider_readiness import provider_issue, runtime_dependency_issue
from agent_runtime.agent_readiness.readiness_words import (
    READINESS_AUTH_ATTENTION, READINESS_CONFIG_ERROR, READINESS_MCP_ATTENTION, READINESS_MISSING_PROFILE,
    READINESS_MISSING_SKILL, READINESS_READY, READINESS_RUNTIME_DEPENDENCY_MISSING, READINESS_SKILL_COLLISION,
    READINESS_SKILL_HASH_MISMATCH, READINESS_SKILL_INVALID_SOURCE, ReadinessIssue)
from agent_runtime.agent_readiness.skill_readiness import (
    local_skill_names, missing_skill_ids, resolve_skill_names, skill_hash_split, skill_ids_with_status)
from agent_runtime.skills import skill_pointers
from agent_runtime.vocabulary import skill_pointer_row

__layer__ = "stores"

__all__ = ["profile_readiness_for_persona", "readiness_walk_scope"]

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
@contextmanager
def readiness_walk_scope() -> Iterator[None]:
    """The width of one readiness walk: package answers are read once inside it, and so is each skill, profile and
    record more than one agent names.

    Every walk (the snapshot's roster walk, one agent's live ``persona`` row) asks the
    same interpreter the same package question per agent; this scope answers it once
    (the providers feature's ``runtime_package_scope``). Never wrap a span that installs packages.
    """

    with runtime_package_scope(), one_reading():
        yield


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
    findings.skill_resolutions = resolve_skill_names(list(persona.skills), skill_resolver=skill_resolver)
    findings.missing_skills = missing_skill_ids(findings.skill_resolutions)
    findings.skill_hash_mismatches, findings.skill_hash_absent = skill_hash_split(local_skill_names(persona))


def _read_profile_mcp(findings: _ReadinessFindings, binding) -> None:
    """The required MCP servers the profile config lacks, and its declarations that cannot be used here."""
    raw = cached_yaml_file(binding.profile_home / "config.yaml", default={}) or {}
    configured_mcp = configured_mcp_server_names(raw)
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
    findings.add_issue(runtime_dependency_issue(persona))
    findings.add_issue(provider_issue(persona))



def _skill_issues(findings: _ReadinessFindings) -> list[ReadinessIssue]:
    """One issue per skill check that found ids, in ladder order."""
    rows = findings.skill_resolutions
    checks = (
        (READINESS_MISSING_SKILL, "Missing skills: ", findings.missing_skills),
        (READINESS_SKILL_COLLISION, "Skill collisions: ", skill_ids_with_status(rows, "collision")),
        (READINESS_SKILL_INVALID_SOURCE, "Harness skills must resolve from shared_core: ",
         skill_ids_with_status(rows, "invalid_source")),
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



def _persona_path_token_issues(persona) -> list[dict[str, Any]]:
    """Typed issues for persona path fields whose tokens never expanded.

    ``agent_runtime.runtime_config`` expands ``${roots.…}`` at load time; a token that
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
