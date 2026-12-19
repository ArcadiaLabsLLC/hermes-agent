"""Non-interactive setup over Hermes's credential lifecycle."""

from .lazy import lazy_module

auth_commands = lazy_module("hermes_cli.harness_parts.auth_commands")

__layer__ = "wiring"


def add_auth(subs) -> None:
    parser = subs.add_parser("auth", help="Connect a provider without a terminal prompt")
    actions = parser.add_subparsers(dest="auth_action", required=True)
    key = actions.add_parser("set-key", help="Save an API key from stdin")
    key.add_argument("provider", help="Provider id")
    key.add_argument("--label", help="Display label")
    key.add_argument("--stdin", action="store_true", help="Read the key from stdin (required)")
    key.add_argument("--profile", help="Target profile (default: current)")
    key.set_defaults(func=auth_commands._cmd_auth_set_key)
    login = actions.add_parser("login", help="Stream provider sign-in events")
    login.add_argument("provider", help="Provider id")
    login.add_argument("--flow", choices=["browser", "device_code", "paste_code"])
    login.add_argument("--json", action="store_true", help="Emit NDJSON events (required)")
    login.add_argument("--profile", help="Target profile (default: current)")
    login.set_defaults(func=auth_commands._cmd_auth_login)
    mark = actions.add_parser("mark", help="QA namespaces only: mark this provider's credential spent or refused")
    mark.add_argument("provider", help="Provider id")
    mark.add_argument("mark", choices=["spent", "refused", "clear"])
    mark.set_defaults(func=auth_commands._cmd_auth_mark)
