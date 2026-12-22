"""Boot-time helpers the loop and ``_cmd_serve`` call once: logging repoint, the boot
fault seam, the prewarms, the skill install and the
import-tax annotation.
"""

from __future__ import annotations

import os
from typing import Any

__layer__ = "lanes"

__all__ = [
    "BOOT_FAULT_ENV_VAR",
    "_annotate_import_tax",
    "_maybe_inject_boot_fault",
    "_prewarm_persona_chat_actors",
    "_prewarm_provider_runtime",
    "_repoint_logging_root_stderr",
    "install_harness_skills_at_boot",
]


# ── RL-19: the service runtime keeps its own stderr ─────────────────────────
#
# RL-17 gave the launcher's intermediary three ``DEVNULL`` handles, which was
# right — a pipe nobody reads is a runtime that blocks on its first full buffer
# — and it cost this: everything the runtime writes to stderr goes nowhere. On
# 2026-09-06 at 09:09:18Z a local hub stream went silent for thirty seconds and
# the watchdog tore it down, and the runtime's side of that half hour did not
# exist to be read.
#
# So under ``--service`` the runtime keeps its stderr in a file beside its own
# registry row: ``serve_instances/<pid>.stderr.log``, opened by the registry
# (one writer for that directory), floored by the same boot prune as the RL-16
# sidecars. Three sinks are wired to it and they are NOT the same sink:
#
# 1. the loop's stderr proxy MIRRORS every completed line into it, so the
#    ``_service_log`` transport events and every handler's stderr survive
#    having no audience on the frame lane;
# 2. ``logging``'s root handler is repointed if it was writing to stderr —
#    a library's ``logging.warning`` is exactly the material this file is for;
# 3. it becomes the loop's ``original_stderr``, so it is what is RESTORED when
#    ``serve_loop`` unwinds — anything written to stderr after that point, a
#    late ``atexit`` hook or a warning during teardown, still lands in the file.
#
# And one thing the redirect could NOT buy, discovered while proving it: an
# uncaught exception out of a serve child prints no traceback anywhere at all.
# The harness dispatch turns it into an error envelope the ``--ndjson`` serve
# never emits, so the interpreter never displays it and a restored
# ``sys.stderr`` is a channel nobody writes to. ``serve_loop``'s uncaught arm
# therefore writes the traceback into this file itself — see the
# ``except Exception`` at the bottom of that function.
#
# What is NOT here: an fd-level ``dup2``. A subprocess's raw fd 2 is a
# different question with a different blast radius (every child a handler
# spawns would inherit it), and the ruling is about what this process writes.


def _repoint_logging_root_stderr(stream: Any, *, previous: tuple[Any, ...]) -> int:
    """Move root ``StreamHandler``s that were writing to stderr onto *stream*.

    Only the handlers whose stream IS one of *previous* — the objects that were
    stderr at some point in this boot. A handler someone deliberately pointed at
    a file, a socket or stdout is left exactly where it is: this redirects the
    stderr lane, it does not collect logging.

    Returns how many it moved, and never raises: a boot must not fail because
    ``logging`` was configured in a shape this did not expect.
    """

    moved = 0
    try:
        import logging as _logging

        for handler in list(_logging.getLogger().handlers):
            handler_stream = getattr(handler, "stream", None)
            if handler_stream is None or not any(
                handler_stream is candidate for candidate in previous
            ):
                continue
            setter = getattr(handler, "setStream", None)
            if callable(setter):
                setter(stream)
            else:  # pragma: no cover - every StreamHandler has setStream
                handler.stream = stream
            moved += 1
    except Exception:  # pragma: no cover - defensive
        return moved
    return moved


#: The e2e's only way to make a REAL serve child end uncaught, exit plainly, or
#: vanish without a word. Inert without the variable — read once, right after
#: the ready frame, and absent from every other code path.
BOOT_FAULT_ENV_VAR = "HERMES_SERVE_BOOT_FAULT"


def _maybe_inject_boot_fault() -> None:
    """Three endings a test cannot otherwise ask a real child for.

    ``raise`` → an uncaught ``RuntimeError`` (proves ``uncaught:<Type>``),
    ``exit`` → ``SystemExit`` (proves the ``atexit`` fallback ``unknown_exit``),
    ``hard`` → ``os._exit`` (proves the ABSENCE that stands in for
    ``TerminateProcess``). Anything else, including unset, does nothing at all.
    """

    mode = (os.environ.get(BOOT_FAULT_ENV_VAR) or "").strip().lower()
    if not mode:
        return
    if mode == "exit":
        raise SystemExit(9)
    if mode == "hard":
        os._exit(9)
    raise RuntimeError(f"{BOOT_FAULT_ENV_VAR}={mode!r}: injected boot fault")


def _prewarm_provider_runtime() -> None:
    """Best-effort warmup of the per-process one-time costs a chat turn pays.

    Runs on a daemon thread right after the ready frame. Each step is
    independent and failure-isolated: a missing provider dependency surfaces on
    the first real turn with its normal typed error, exactly as it would without
    prewarm. TLS trust is upstream's one authority,
    ``agent.ssl_verify.install_truststore()`` (idempotent, never raises; logs a
    warning and returns ``False`` when truststore is unavailable) — there is no
    CA-bundle preflight left to run.
    """
    try:
        from agent_runtime.upstream_doors import load_openai_cls

        load_openai_cls()
    except Exception:
        pass
    try:
        from agent.ssl_verify import install_truststore

        install_truststore()
    except Exception:
        pass
    try:
        from agent_runtime.chat_tools import admit_for_toolsets

        home_toolsets = _home_agent_toolsets()
        # Admitted before ``tools.schemas``' import discovers, so the one sweep
        # loads Home's agent's plugins rather than a second sweep adding them.
        admit_for_toolsets(home_toolsets)
        from tools.schemas import get_tool_definitions

        # Warms the shared parts (tool module imports, registry build, config
        # parse) through Home's agent's own toolsets: the serve loads only the
        # plugins its readied agents use, and an every-toolset list here loaded
        # all of them (1,568 ms, 64 found; row
        # RT-FU-THE-ENGINE-LOADS-EVERY-PLUGIN-AT-BOOT-FOR-ITS-FIRST-TURN-WARM-UP).
        # MUTATION: warm with every toolset again and test_plugin_uses'
        # "the serve's warm-up loads only Home's agent's plugins" reddens.
        get_tool_definitions(enabled_toolsets=home_toolsets, quiet_mode=True)
    except Exception:
        pass
    try:
        # h-prewarm-order: the 5.3 s the boot actor prewarm spent before its
        # pre-connect was process-once work (scratch prune, SDK resource import);
        # paid here, before the actor pass, it holds no chat's prewarm behind it.
        from agent_runtime.chat_turn import warm_process_once_costs

        warm_process_once_costs()
    except Exception:
        pass


def _home_agent_toolsets() -> list[str]:
    """The toolsets Home's agent declares (``readiness_demand``'s one ordering); none without one."""

    from agent_runtime.agents import is_runtime_persona
    from agent_runtime.chat_tools import effective_toolsets
    from agent_runtime.agents import home_agent_persona_id
    from agent_runtime.agents import AgentStore

    agents = [agent for agent in AgentStore().list_all() if is_runtime_persona(agent)]
    home = home_agent_persona_id(agents)
    return [name for agent in agents if str(getattr(agent, "id", "") or "") == home
            for name in effective_toolsets(agent)]


def _prewarm_persona_chat_actors() -> None:
    """Best-effort background construction of the resident chat actors.

    THIRD on the one prewarm thread, behind the read-model build and the
    provider warmup, and the ordering is load-bearing in both directions: the
    launcher's canvas is waiting on the build, and an agent construction that
    runs after ``_load_openai_cls``/``install_truststore`` does not pay the SDK
    import itself (which is the single largest item in a cold construct).

    Inert unless the root config turns hot sessions on — with no resident
    registry there is nowhere to put a pre-built actor, and that is the ONLY
    gate (a ``prewarm_on_boot`` knob was written and withdrawn: every
    ``PersonaChatConfig`` field rides the read-model wire, so a new key is a
    cross-stack golden change — see the note on that class). The pass QUEUES;
    the constructions run on
    ``persona_chat_actor_prewarm``'s own single daemon worker, which stands down
    for any real turn in flight, so a chat sent during the boot window is never
    behind a warm.
    """

    try:
        from agent_runtime.chat_turn import prewarm_chat_actors_on_boot

        prewarm_chat_actors_on_boot()
    except Exception:
        import logging as _logging

        _logging.getLogger(__name__).debug(
            "serve chat-actor prewarm did not complete", exc_info=True
        )


def install_harness_skills_at_boot() -> str:
    """Re-join the runtime's copy of every canonical skill to this repo's copy.

    THE GAP THIS CLOSES (operator ruling 2026-08-30, plan
    ``archive/skill-install-trigger-relocation.md``). A canonical shared skill
    has two copies and only one is ever executed: a chat turn loads
    ``<hermes root>/shared/skills/<id>/SKILL.md``, never the repo's
    ``docs/agent-runtime-harness/harness-skills/<id>/SKILL.md``, because
    ``agent.skill_utils`` refuses any candidate for a canonical id whose
    ``source_kind`` is not ``shared_core``. Until this ran, the join was made by
    exactly three triggers — an explicit CLI verb, a realm-sync pull, and a
    pre-push hook — and every one of them fires when the machine PUBLISHES.
    A machine that merely ``git pull``s and boots was repaired by nothing.

    So it runs at the moment a CONSUMER acquires the drift instead: boot. It is
    the strongest spot in the census because it is the only one with an
    unambiguous home — the pre-push hook's whole refuse-to-guess-``HERMES_HOME``
    contortion (``scripts/verify_harness_skill_install.py``, exit 2) exists
    because a hook inherits an arbitrary pushing shell, while this process was
    spawned with its home explicitly pinned and has already resolved it.

    It installs every Harness skill (``install_harness_skills``), the set a persona's
    list can point at, so no per-persona pass is needed beside it.

    FAILURE POSTURE: loud, never fatal. The push gate blocked, because a push is
    a one-shot event and an install that did not take had to stop it. A boot is
    not: the next boot retries for free, and a chat runtime that refuses to start
    because a skill package would not copy is a far worse outcome than one that
    starts carrying a stale package and says so. Every failed result is named on
    the caller's log lane.

    WHICH ROOT. The destination is this process's own ``get_shared_skills_dir()``:
    a namespaced serve's ``HERMES_HOME`` lies inside its namespace, so it writes
    that namespace's ``shared/skills`` and never the base root a ``git pull``
    hook repaired (RT-SKILL-INSTALL-TARGETS-BASE-ROOT). The summary names the
    root it wrote, so the log says which namespace was repaired.

    Returns the one-line summary; raising is not part of the contract.
    """

    from agent_runtime.install_roots import get_shared_skills_dir
    from agent_runtime.skills import HARNESS_SKILLS, install_harness_skills

    results = install_harness_skills(skills=sorted(HARNESS_SKILLS))
    changed = [item.skill for item in results if item.changed]
    failed = [item for item in results if not item.ok]
    summary = (
        f"harness serve: skill install — {len(results)} package(s), "
        f"{len(changed)} refreshed, {len(failed)} failed"
        f" | into: {get_shared_skills_dir()}"
    )
    if changed:
        summary += f" | refreshed: {', '.join(sorted(set(changed)))}"
    return summary + "".join(
        f"\n  FAILED {item.skill}: {item.source} -> {item.destination}"
        f" (repo {item.source_hash}, installed {item.installed_hash})"
        for item in failed
    )


def _annotate_import_tax(timeline: Any) -> None:
    """Decompose ``interpreter_ms`` into named segments on the boot block (BW-0).

    ``interpreter_ms`` is one number covering process creation → this command's
    first instruction, and on the 2026-08-17 cold boot it was 20,421 ms against a
    warm baseline of ~2,000 ms — 18.4 s of unattributed cold-boot cost, next to
    1,437 ms of post-``booting`` work attributed phase by phase. The anchors that
    split it can only be read where they were taken (``hermes_cli.fork_install.boot_clock``,
    written by ``main.py``), so the derivation happens here and rides the frame
    the launcher already parses.

    Never raises and never fabricates: a segment whose endpoints were not both
    observed is simply absent, exactly as ``interpreter_ms`` itself is absent on
    a platform that will not report a process creation time. A boot that reached
    this loop without going through ``main()`` (every ``serve_loop`` unit test)
    annotates whatever subset its anchors support, which is additive and inert.
    """

    try:
        from hermes_cli import fork_install as _boot_clock

        timeline.annotate(
            _boot_clock.import_tax_segments(
                process_start=timeline.process_start_monotonic,
                dispatch_reached=timeline.started_monotonic,
            )
        )
    except Exception:  # pragma: no cover - observability must never fail a boot
        pass
