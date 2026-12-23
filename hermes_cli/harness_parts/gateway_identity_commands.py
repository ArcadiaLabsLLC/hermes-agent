"""``hermes harness gateway id`` / ``rename``: the install-identity verbs.

Separate from ``gateway_commands`` (pairing, peers, devices) because the install
identity is a different store (``agent_runtime.install_roots.install_identity``) with its own
error families.
"""

from __future__ import annotations

from agent_runtime.install_roots import attach_root_observability
from agent_runtime.devices import gateway_install_row, listener_endpoint
from agent_runtime.serve import read_socket_owner
from hermes_cli.harness_parts.errors import emit_harness_error
from agent_runtime.vocabulary import object_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = [
    "_cmd_gateway_id",
    "_cmd_gateway_rename",
    "_gateway_identity_error",
]


# ── remote-gateway install identity (Stage 0b) ───────────────────────────────
#
# The operator's door onto `agent_runtime/install_roots/install_identity.py`, which is the
# service half Stage 0a shipped and tested. These two handlers hold no rule of
# their own: WHAT a name may be, WHERE the record lives, and WHEN a record is
# minted are all decided there, because the greeting frame
# (`serve_process/boot_sockets.py`, the `install` block) reads the same module and two
# answers to "what is this install called" is the whole failure this lane exists
# to prevent.
#
# **No authorization gate, and that is a decision rather than an omission.**
# The A4 mirror (`lifecycle_commands._cli_authority`) exists so the CLI and
# `serve_rpc.handle_request` cannot answer differently about ONE service
# function — `perform_agent_retire` has two doors (`persona instance retire`
# and `runtime.agent.retire`). Stage 0b adds no RPC method, so there is one door and nothing to
# disagree with; a `CLI_CONSOLE` check here would gate a door against a
# predicate that allows every caller that exists, with no wire twin to stay
# honest against. The record is also not a level and not a secret. The day a
# paired DEVICE may rename an install, the door it comes through is a
# `gateway.*` method with a tier declaration (gateway plan Stage 1 / A5), and
# the gate goes there — where the caller is something the transport proved
# rather than the machine owner's own shell.


def _gateway_identity_error(identity, *, args) -> int:
    from agent_runtime.devices import gateway_identity_error

    code, message = gateway_identity_error(identity)
    return emit_harness_error(
        RuntimeError(identity.state), args=args, code=code, message=message
    )


def _cmd_gateway_id(args) -> int:
    """`harness gateway id` — which install is this, read WITHOUT minting one.

    The read-only half on purpose: a probe that mints leaves a side effect on a
    root it was only asked about, and Stage 4's install picker will run this
    against roots it does not own.
    """

    from agent_runtime.install_roots import roots
    from agent_runtime.install_roots import read_install_identity

    identity = read_install_identity(roots.store_root())
    if not identity.ok:
        return _gateway_identity_error(identity, args=args)
    # The identity is PER STORE ROOT, so "which root answered" is not decoration
    # here — it is the other half of the answer. A `gateway id` run against the
    # wrong root returns a perfectly well-formed identity for a runtime the
    # operator did not mean (the 2026-08-12 incident's shape, with an id in it).
    envelope = attach_root_observability(
        object_envelope("gateway_install", gateway_install_row(
            identity, endpoint=listener_endpoint(read_socket_owner(roots.store_root()))))
    )
    emit_envelope(envelope, args=args, default_output="json")
    return 0


def _cmd_gateway_rename(args) -> int:
    """`harness gateway rename <name>` — name this install; keep its id.

    Mints when the root has no record yet (``set_display_name``'s contract), so
    an operator can name an install before anything has ever booted against it.
    ``--dry-run`` therefore does NOT refuse an absent record — a real run would
    have succeeded there — but it does refuse an undecodable one, because a real
    run would refuse that too.
    """

    from agent_runtime.install_roots import roots
    from agent_runtime.install_roots import clean_display_name, read_install_identity, set_display_name

    dry_run = bool(getattr(args, "dry_run", False))
    # Asked here rather than only inside the service because `--dry-run` must
    # answer the same way as a real run, and a preview cannot ask a writer it is
    # not allowed to call. Same authority function either way — not a second
    # copy of the rule.
    cleaned = clean_display_name(args.name)
    if not cleaned:
        return emit_harness_error(
            ValueError(str(args.name)),
            args=args,
            code="invalid_payload",
            message=(
                "A display name must contain at least one printable character. "
                "It is chrome for a picker row, not an identifier — clearing it "
                "would leave the install with nothing to show, so the rename is "
                "refused rather than applied as blank."
            ),
        )

    root = roots.store_root()
    if dry_run:
        identity = read_install_identity(root)
        if not identity.ok and not identity.state.endswith(":absent"):
            return _gateway_identity_error(identity, args=args)
        row = gateway_install_row(identity, endpoint=listener_endpoint(read_socket_owner(root)))
        # The name the WRITE would land — normalised by the module's own rule,
        # never the raw argument.
        row["display_name"] = cleaned
    else:
        identity = set_display_name(root, args.name)
        if not identity.ok:
            return _gateway_identity_error(identity, args=args)
        row = gateway_install_row(identity, endpoint=listener_endpoint(read_socket_owner(root)))
        # S2c: tell every paired install what we are called now. A display name
        # is CACHE at the far end (`gateway_peers`' split) — the install itself
        # is the authority for its own name — so a rename that nobody announced
        # left every peer showing the old one until its next hello, which for an
        # install that is rarely dialled could be days. Best-effort and
        # off-thread; a rename does not wait on a LAN.
        try:
            from agent_runtime.devices import announce_in_background

            announce_in_background(
                root, {"display_name": identity.display_name}
            )
        except Exception:  # courtesy channel, never the write
            pass

    envelope = attach_root_observability(object_envelope("gateway_install", row))
    if dry_run:
        envelope["dry_run"] = True
    emit_envelope(envelope, args=args, default_output="json")
    return 0
