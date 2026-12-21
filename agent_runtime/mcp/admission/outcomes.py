"""The typed outcomes and the one line that renders them: the denial, the
admission, the admission and teardown outcomes, and
``render_mcp_admission_line``."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from agent_runtime.mcp.vocabulary import MCP_OPERATING_SKILL_STALE, MCP_DENIAL_CODES, machine_root_issue_codes, _DEFAULT_CONNECT_TIMEOUT_SECONDS

__layer__ = "models"


@dataclass(frozen=True, slots=True)
class McpAdmissionDenial:
    """One typed reason a declared MCP server is not available for this run.

    ``row()`` is deliberately the same shape as ``root_issues.PathTokenIssue.row()``
    and the R0 ``mcp_not_registered_on_lane`` row, so operator surfaces that
    already render typed issue rows need no new case.
    """

    server: str
    code: str
    summary: str
    fix_hint: str = ""

    def __post_init__(self) -> None:
        # A denial is a typed reason from a closed vocabulary (rule 14): a code
        # outside it is refused here, at construction, never shipped as a free
        # string an operator surface would have to guess at.
        if self.code not in MCP_DENIAL_CODES and self.code not in machine_root_issue_codes():
            raise ValueError(
                f"McpAdmissionDenial code {self.code!r} is not in MCP_DENIAL_CODES "
                "or the machine_roots issue taxonomy"
            )

    def row(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "server": self.server,
            "summary": self.summary,
            "fix_hint": self.fix_hint,
        }


@dataclass(frozen=True, slots=True)
class McpAdmission:
    """The resolved, side-effect-free answer to "what may this run register?"

    Resolution NEVER spawns, connects or registers anything — it is pure policy
    over config + the persona's declaration, so an operator can inspect it
    (``hermes harness persona tool-diff <id> --explain-mcp``) before the flag is
    ever flipped, and so the whole transition table is unit-testable.
    """

    lane: str
    role: str
    permission_mode: str
    enabled: bool
    requested: tuple[str, ...] = ()
    server_names: tuple[str, ...] = ()
    denied: tuple[McpAdmissionDenial, ...] = ()
    server_configs: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    #: Prefixed registry names removed from the model's tool list for this run
    #: (the resident-actor backstop behind the ``read_only`` include list; see
    #: the module docstring's R2 section).
    blocked_tool_names: tuple[str, ...] = ()
    connect_timeout_seconds: float = _DEFAULT_CONNECT_TIMEOUT_SECONDS

    @property
    def is_empty(self) -> bool:
        return not self.server_names

    def denial_rows(self) -> list[dict[str, Any]]:
        return [denial.row() for denial in self.denied]

    def explain(self) -> dict[str, Any]:
        """Stable, machine-readable operator view. No side effects."""

        return {
            "lane": self.lane,
            "role": self.role,
            "permission_mode": self.permission_mode,
            "enabled": self.enabled,
            "requested": list(self.requested),
            "admitted": list(self.server_names),
            "denied": self.denial_rows(),
            # The COMPILED positive allowlist per admitted server — what will
            # actually be registered. Absent/empty means "everything this server
            # advertises" (the launcher's full-capability glob rows). An operator
            # checking a read_only shape before flipping the flag needs to see
            # the include, not infer it from the block list.
            "tool_include": {
                name: sorted(str(tool) for tool in (config.get("tools") or {}).get("include") or [])
                for name, config in self.server_configs.items()
            },
            "blocked_tool_names": list(self.blocked_tool_names),
            "connect_timeout_seconds": self.connect_timeout_seconds,
        }


@dataclass(frozen=True, slots=True)
class McpAdmissionOutcome:
    """What actually happened when an admission was executed."""

    admitted: tuple[str, ...] = ()
    denied: tuple[McpAdmissionDenial, ...] = ()
    duration_ms: int = 0
    attempted: bool = False
    #: The subset of ``denied`` that EXECUTION minted — busy / timeout /
    #: admitted-but-did-not-register. Kept separate from the policy denials
    #: ``denied`` also carries, because only these were unknowable when the
    #: turn's runtime-context envelope was sealed, and therefore only these need
    #: the runner's in-band backstop. Reporting a policy denial twice would tell
    #: the agent the same thing in two voices.
    execution_denied: tuple[McpAdmissionDenial, ...] = ()
    #: ``{server: "warm" | "cold"}`` as observed BEFORE this run registered
    #: anything — the one attribution that turns ``mcp_admission_ms`` from a
    #: number into an explanation. Empty when a caller supplied its own
    #: ``register`` (tests, previews): classification reads the live transport
    #: map, and a custom registrar means there is no live transport to read.
    transport_paths: Mapping[str, str] = field(default_factory=dict)
    #: The admitted servers whose resident registry scope this run reused (D1.01): no
    #: registrar call, no ``registry.generation`` move. The runner's
    #: ``mcp_admission_reused`` flag is 1 when this covers every admitted server.
    reused: tuple[str, ...] = ()

    def denial_rows(self) -> list[dict[str, Any]]:
        return [denial.row() for denial in self.denied]

    @property
    def degraded(self) -> bool:
        """Did EXECUTION fail to deliver something the policy already admitted?"""

        return bool(self.attempted and self.execution_denied)


@dataclass(frozen=True, slots=True)
class McpTeardownOutcome:
    """What the end-of-run registry-scope removal actually removed.

    Advisory, never fatal: by the time teardown runs the turn has already
    produced its answer, so a fault here is reported as a typed row and the run
    still completes. ``failures`` being non-empty is the signal that a scope
    outlived its run and the next run's toolset scope
    (:func:`scope_toolsets_to_admission`) is carrying isolation alone.
    """

    servers: tuple[str, ...] = ()
    removed_tool_names: tuple[str, ...] = ()
    failures: tuple[McpAdmissionDenial, ...] = ()
    duration_ms: int = 0

    @property
    def ok(self) -> bool:
        return not self.failures

    def failure_rows(self) -> list[dict[str, Any]]:
        return [failure.row() for failure in self.failures]


#: Bullet prefix, so the line sits in the same list the wall-budget line renders
#: into on the runtime-context envelope's volatile tail.
_ADMISSION_LINE_PREFIX = "- MCP tools:"


def render_mcp_admission_line(
    admission: McpAdmission | None,
    *,
    outcome: McpAdmissionOutcome | None = None,
) -> str:
    """One compact, agent-visible line naming what this turn did NOT get.

    Design §D3. The third visibility surface, and the one that retires W3: a QA
    agent that sees no ``mcp__launcher_qa__*`` tools and no explanation invents
    alternatives (which is how ``pwsh -File`` calls end up in agent output and
    why the launcher repo needs a grep gate for them). Telling it the truth in
    band is cheaper than fencing every workaround it can invent.

    Returns ``""`` when there is genuinely nothing to say: no admission at all,
    or an admission that declared nothing and denied nothing. A persona with no
    MCP server still pays nothing.

    **Every admission that HAPPENED names its servers** (operator ruling,
    2026-07-27). One sentence, two shapes:

    * a PARTIAL admission appends the admitted names after the denial wording;
    * a fully-CLEAN admission renders that sentence on its own.

    The denial half alone is actively misleading on a mixed turn: an agent told
    only "launcher_qa is dark" reads "MCP is dark" and improvises around the
    server it actually has — the same W3 improvisation this line exists to stop,
    arrived at from the other direction. The clean case used to stay silent on
    the theory that an agent which HAS the tools needs no telling; that theory
    assumes the agent reads its tool list rather than its turn context, and when
    it does not, silence is indistinguishable from absence — W3 again, from a
    third direction. Naming what it has costs one sentence and removes the
    inference.

    The denial wording itself is untouched in both shapes, so the flag-on /
    flag-off "one voice" contract on it is byte-for-byte the same
    (``test_mcp_lane_agent_context_line``).

    ``outcome`` contributes only its ``execution_denied`` rows (busy / timeout /
    admitted-but-did-not-register). The policy denials it also carries are
    already on the turn's envelope, and saying the same thing twice in two
    voices is how an agent learns to discount both. Pass ``admission=None`` with
    an ``outcome`` to render the execution half alone — that is what the runner's
    in-band backstop does.

    Pure and volatile: rendered per turn onto the runtime-context envelope's
    volatile tail (exactly like ``turn_budget.render_turn_budget_line``) and
    never folded into the hashed HUD body, so a cached ``unchanged`` delivery can
    never show the agent a stale capability claim.
    """

    denials = list(admission.denied) if admission is not None else []
    if outcome is not None:
        seen = {(denial.server, denial.code) for denial in denials}
        denials.extend(
            denial
            for denial in outcome.execution_denied
            if (denial.server, denial.code) not in seen
        )
    if not denials:
        # Nothing was refused. If something was ADMITTED, say so — the positive
        # half is the whole line on a clean turn.
        clean = _admitted_clause(admission, {})
        return f"{_ADMISSION_LINE_PREFIX}{clean}" if clean else ""

    # One entry per server, first (most specific) code wins — resolution denials
    # are ordered narrowest-first and execution rows are appended after them.
    ordered: dict[str, str] = {}
    for denial in denials:
        ordered.setdefault(str(denial.server), str(denial.code))
    detail = ", ".join(f"{server} ({code})" for server, code in ordered.items())
    return (
        f"{_ADMISSION_LINE_PREFIX} {detail} — declared for this persona but NOT available "
        "on this turn, so no mcp__<server>__* tools for it are in your tool list. This is a "
        "capability fact, not a permission problem: do not retry, do not hunt for a "
        "permission mode, and do not substitute a shell/PowerShell workaround or a second "
        "lane. There is no harness-side fallback contract to take instead — that lane no "
        "longer exists, so this route is closed for the turn. Say plainly in your reply "
        "that the tools were unavailable and what you could not verify without them, then "
        "finish the turn. Only an operator can lift this, by fixing the condition the code "
        "above names in the root or persona-profile config.yaml."
        + _admitted_clause(admission, ordered)
    )


def _admitted_clause(
    admission: McpAdmission | None, denied_servers: Mapping[str, str]
) -> str:
    """The positive half of an admission — ``""`` when nothing was admitted.

    Rendered on BOTH shapes: appended after the denial wording on a partial
    admission, and standing alone as the whole line on a clean one. Same bytes
    either way, so there is one sentence to read and one place to change it.

    Admitted-then-degraded servers are excluded by construction: anything that
    reached ``execution_denied`` is already in ``denied_servers``, so a server
    can never be reported as both available and unavailable on one line.
    """

    names = [
        str(server)
        for server in getattr(admission, "server_names", ()) or ()
        if str(server) and str(server) not in denied_servers
    ]
    if not names:
        return ""
    listed = ", ".join(dict.fromkeys(names))
    # Facts only (owner ruling L2.12, 2026-10-10): how to reach a deferred tool is
    # the capability block's deferred line, not a second copy here.
    return f" Admitted on this turn: {listed}."


def render_stale_manual_clause(stale: Iterable[Any]) -> str:
    """One agent-visible sentence per stale operating manual (``agent_runtime.skills.StaleSkill``), ``""`` when
    none is stale. It rides the admission line's voice (RT-SKILL-FRESHNESS-CHECK)."""

    return "".join(
        f" Operating manual {item.skill} is stale ({MCP_OPERATING_SKILL_STALE}): your copy is "
        f"version {item.live_version or 'unversioned'}, the shipped source ({item.source}) is "
        f"version {item.shipped_version}. Where the manual and the surface disagree, trust the "
        "surface, and say in your reply that the manual was stale; only an operator can install "
        "the new copy (`hermes harness install-harness-skills`)."
        for item in stale
    )
