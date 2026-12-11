"""``hermes harness observe snapshot-builds`` / ``turn-timing``: builds and turns in a window, from receipts.

Read-only; the derivations are ``agent_runtime.observability``'s (``snapshot_build_census`` and
``turn_timing_census``).
"""

from __future__ import annotations

import sys
from datetime import datetime, UTC
from pathlib import Path
from agent_runtime.install_roots import attach_root_observability

__layer__ = "wiring"
__all__ = ["_cmd_observe_snapshot_builds", "_cmd_observe_turn_check", "_cmd_observe_turn_timing", "qa_namespace_paths"]


def live_serve_home(store_root: Path) -> tuple[Path | None, int | None]:
    """The home the LIVE serve registered (``serve_instances/<pid>.json``), newest first."""

    from agent_runtime.serve_registry import CLASSIFICATION_LIVE, list_serve_instances

    live = [row for row in list_serve_instances(store_root)
            if row.get("classification") == CLASSIFICATION_LIVE and row.get("hermes_home")]
    if not live:
        return None, None
    row = max(live, key=lambda item: str(item.get("started_at") or ""))
    return Path(row["hermes_home"]), row.get("pid")


def qa_namespace_paths(raw: str | None) -> tuple[Path, Path] | None:
    """``(agent.log, store root)`` of the QA lane namespace folder *raw*, or ``None`` when not given.

    RT-OBSERVE-QA-LANE-NAMESPACE-REFUSED: ``--namespace stagec-*`` from outside the launcher is refused
    (only the signed-in account's namespace is reachable there), so a perf recipe on a QA serve had no
    observe read. The read verbs take the lane's FOLDER instead and resolve no namespace: they only
    read its head home's ``logs/agent.log`` and its ``agent-runtime`` store. QA namespaces only — the
    folder's name carries the QA prefix — and it must exist. Raises ``ValueError`` otherwise.
    """

    if not raw:
        return None
    from hermes_cli._namespace_bootstrap import BASE_PROFILE, QA_PREFIX, STORE_DIRNAME
    from hermes_cli.logs import LOG_FILES

    root = Path(raw).expanduser()
    # MUTATION: drop the prefix check and test_observe_qa_namespace_root's non-QA case reddens.
    if not root.name.startswith(QA_PREFIX):
        raise ValueError(f"--qa-namespace-root reads a QA lane namespace ({QA_PREFIX}*), not {root.name!r}")
    if not root.is_dir():
        raise ValueError(f"--qa-namespace-root {root} is not a folder")
    return root / "profiles" / BASE_PROFILE / "logs" / LOG_FILES["agent"], root / STORE_DIRNAME


def _cmd_observe_snapshot_builds(args) -> int:
    from agent_runtime.vocabulary import emit_json
    from agent_runtime.observability import (
        agent_log_path, census_builds, format_census, log_files, parse_duration, read_lines,
    )

    try:
        window = parse_duration(getattr(args, "since", "1h") or "1h")
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    from agent_runtime.install_roots import paths
    from hermes_cli.logs import LOG_FILES

    try:
        qa = qa_namespace_paths(getattr(args, "qa_namespace_root", None))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    home, serve_pid = (None, None) if qa is not None else live_serve_home(paths.store_root())
    if getattr(args, "log", None):
        log, source = Path(args.log), "--log"
    elif qa is not None:
        log, source = qa[0], "--qa-namespace-root"
    elif home is not None:
        log, source = home / "logs" / LOG_FILES["agent"], f"live serve pid {serve_pid}"
    else:
        log, source = agent_log_path(), "no live serve; this CLI's profile"
    files = log_files(log)
    report = census_builds(read_lines(files), since=datetime.now() - window)
    report["window"]["files"] = [str(path) for path in files]
    report["home"] = {"path": str(log.parent.parent), "source": source}
    print(emit_json(attach_root_observability(report)) if getattr(args, "json", False) else format_census(report))
    return 0


def _cmd_observe_turn_timing(args) -> int:
    """Each turn's spans against the committed baseline, on the LIVE serve's home.

    The home is the one the running serve registered (``serve_instances/<pid>.json``),
    never this CLI's sticky profile: the two differ whenever the Launcher spawned the
    serve on another profile. ``--log`` overrides it.
    """

    if getattr(args, "check", False):
        return _cmd_observe_turn_check(args)

    import json
    from datetime import timezone

    from agent_runtime.install_roots import paths
    from agent_runtime.vocabulary import emit_json
    from agent_runtime.observability import agent_log_path, parse_duration
    from agent_runtime.observability import census_turn_timing, default_baseline_path, default_launcher_log, format_report
    from hermes_cli.logs import LOG_FILES

    try:
        window = parse_duration(getattr(args, "since", "1h") or "1h")
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    baseline_path = Path(args.baseline) if getattr(args, "baseline", None) else default_baseline_path()
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print(f"baseline unreadable: {baseline_path}: {exc}", file=sys.stderr)
        return 2
    try:
        qa = qa_namespace_paths(getattr(args, "qa_namespace_root", None))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    store_root = qa[1] if qa is not None else paths.store_root()
    home, serve_pid = live_serve_home(store_root)
    if getattr(args, "log", None):
        log, source = Path(args.log), "--log"
    elif qa is not None and home is None:
        log, source = qa[0], "--qa-namespace-root"
    elif home is not None:
        log, source = home / "logs" / LOG_FILES["agent"], f"live serve pid {serve_pid}"
    else:
        log, source = agent_log_path(), "no live serve; this CLI's profile"
    launcher_log = Path(args.launcher_log) if getattr(args, "launcher_log", None) else default_launcher_log()
    report = census_turn_timing(store_root=store_root, log=log, launcher_log=launcher_log, baseline=baseline,
                                since=datetime.now(UTC) - window)
    report["home"] = {"path": str(log.parent.parent), "source": source}
    report["baseline"]["path"] = str(baseline_path)
    print(emit_json(attach_root_observability(report)) if getattr(args, "json", False) else format_report(report))
    return 0


def _cmd_observe_turn_check(args) -> int:
    """``turn-timing --check``: the last N turns' receipts against the committed latency budgets.

    Reads the live serve's home log and every sibling profile's (a turn logs under the profile it
    runs in), and the Launcher diag log when one exists. Exit 1 on any FAIL, 2 when nothing to judge.
    """

    from agent_runtime.install_roots import paths
    from agent_runtime.vocabulary import emit_json
    from agent_runtime.observability import agent_log_path, read_lines
    from agent_runtime.observability import agent_logs, check, format_check, load_budgets, parse_local, serve_boots
    from agent_runtime.observability import default_launcher_log

    try:
        budgets = load_budgets(Path(args.budgets) if getattr(args, "budgets", None) else None)
        start = parse_local(args.from_time) if getattr(args, "from_time", None) else None
        end = parse_local(args.to_time) if getattr(args, "to_time", None) else None
    except (OSError, ValueError) as exc:
        print(f"turn-timing --check: {exc}", file=sys.stderr)
        return 2
    try:
        qa = qa_namespace_paths(getattr(args, "qa_namespace_root", None))
    except ValueError as exc:
        print(f"turn-timing --check: {exc}", file=sys.stderr)
        return 2
    store_root = qa[1] if qa is not None else paths.store_root()
    if getattr(args, "log", None):
        logs = [Path(args.log)]
    elif qa is not None and live_serve_home(store_root)[0] is None:
        logs = agent_logs(qa[0].parent.parent)
    else:
        home, _pid = live_serve_home(store_root)
        logs = agent_logs(home) if home is not None else agent_logs(agent_log_path().parent.parent)
    launcher_path = Path(args.launcher_log) if getattr(args, "launcher_log", None) else default_launcher_log()
    launcher_lines = (list(read_lines([launcher_path])) if launcher_path is not None and launcher_path.exists()
                      else None)
    report = check(log_sources=[read_lines([path]) for path in logs], launcher_lines=launcher_lines,
                   boots=serve_boots(store_root), budgets=budgets, last=getattr(args, "last", 10) or 0,
                   start=start, end=end)
    report["logs"] = [str(path) for path in logs]
    report["launcher_log_path"] = str(launcher_path) if launcher_lines is not None else None
    print(emit_json(attach_root_observability(report)) if getattr(args, "json", False) else format_check(report))
    if report["result"] == "FAIL":
        return 1
    return 2 if report["result"] == "NO TURNS" else 0
