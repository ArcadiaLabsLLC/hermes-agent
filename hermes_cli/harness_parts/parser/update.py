"""Arguments for the machine-readable source checkout updater."""

from .lazy import lazy_module

__layer__ = "wiring"
__all__ = ["add_update"]

commands = lazy_module("hermes_cli.harness_parts.update")


def add_update(subs) -> None:
    verbs = subs.add_parser("update", help="Check or apply the selected source checkout's origin update")
    actions = verbs.add_subparsers(dest="update_action", required=True)
    check = actions.add_parser("check", help="Read the current and origin revisions")
    check.add_argument("--json", action="store_true", required=True, help="Return a JSON response")
    check.set_defaults(func=commands.check)
    apply = actions.add_parser("apply", help="Apply exactly the update returned by check")
    apply.add_argument("--json", action="store_true", required=True, help="Return a JSON response")
    apply.add_argument("--expected-checkout", required=True)
    apply.add_argument("--expected-branch", required=True)
    apply.add_argument("--expected-head", required=True)
    apply.add_argument("--expected-target", required=True)
    apply.add_argument("--mode", choices=("fast-forward", "preserve-and-reset"), default="fast-forward")
    apply.add_argument("--end-replies", action="store_true",
                       help="Update although agents reply; a reply is ended, or goes on in an open Eternia and may fail. "
                            "Without it a running reply refuses the update")
    apply.set_defaults(func=commands.apply)
