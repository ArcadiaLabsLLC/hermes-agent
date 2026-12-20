"""The Windows gateway launcher check upstream's ``hermes doctor`` runs first (its one fork line).

Here because this feature writes the launcher (``gateway_windows_launcher``)."""
from pathlib import Path
from hermes_cli.doctor_report import check_fail, check_info, check_ok, check_warn, doctor_check, Finding

from agent_runtime.upstream_doors import doctor_section as _section

def _check_gateway_launcher_interpreter(issues: list[str]) -> None:
    """Fail when the autostart launcher names an interpreter updates don't sync.

    The Windows launcher is written once at install time and then outlives
    every process that could notice it is wrong. When it names an interpreter
    outside the Hermes environment, the gateway boots against a package set no
    update maintains — and the only symptom is a missing-module traceback at
    some later boot, which reads as a code bug rather than an install one.
    Two separate incidents on one install traced back to exactly this: a fatal
    ``concurrent_log_handler`` import death, and a ``nemo_relay`` traceback
    that made a fully healthy boot look like a crash.
    """
    try:
        from hermes_cli import gateway_windows
        from hermes_cli.gateway import is_windows

        from agent_runtime.messaging import ManagedPythonUnavailable, resolve_managed_python
    except Exception as e:
        check_warn("Gateway launcher interpreter", f"(could not import gateway helpers: {e})")
        return

    if not is_windows():
        return

    rendered = gateway_windows.installed_launcher_interpreter()
    if rendered is None:
        return

    _section("Gateway Launcher")
    try:
        managed = resolve_managed_python()
    except ManagedPythonUnavailable as exc:
        check_warn("Could not verify gateway launcher interpreter", f"({exc})")
        return

    if Path(rendered) == Path(managed):
        check_ok("Gateway launcher uses the Hermes interpreter", f"({rendered})")
        return

    check_fail("Gateway launcher uses an unmanaged interpreter", f"(launcher: {rendered})")
    check_info(f"Hermes is installed into: {managed}")
    check_info("Dependencies sync into the Hermes environment, not that one, so the")
    check_info("gateway can die at boot on a missing module. Re-render the launcher:")
    check_info("  hermes gateway install")
    issues.append(
        f"Gateway launcher points at {rendered}, not the Hermes interpreter "
        f"{managed} — run 'hermes gateway install' from the Hermes environment"
    )

@doctor_check()
def check_gateway_launcher(should_fix: bool, f: Finding) -> None:
    _check_gateway_launcher_interpreter(f.issues)
