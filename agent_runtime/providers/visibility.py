"""``hermes harness providers``: which providers, keys and logins this operator can see.

Separate because the visibility envelope is read by the launcher's model picker;
every probe here is failure-isolated.
"""

from __future__ import annotations

import logging
from typing import Optional

from agent_runtime.upstream_doors import display_source

from .credential_health import credential_token_preview, folded_health, namespace_auth_stores, refused_tokens
from .provider_access import provider_access, provider_readiness
from .provider_lanes import active_provider_id, provider_lanes
from .visibility_probes import (
    provider_visibility_api_keys,
    provider_visibility_auth_logins,
    provider_visibility_environment,
)

__layer__ = "stores"
__all__ = [
    "_provider_visibility_catalog",
    "_record_visibility_block",
    "build_provider_visibility",
    "pool_provider_ids",
]

logger = logging.getLogger(__name__)


def _record_visibility_block(payload: dict, name: str, builder) -> None:
    """Build one failure-isolated ``provider_visibility`` block, and NAME the
    failure when the builder raises.

    The isolation itself is load-bearing (a broken status probe must never break
    the credential payload the launcher's model switcher depends on), but until
    EG-6.1 the isolator was a bare ``except Exception: pass`` and an absent block
    meant TWO things: "this hermes is too old to emit it" or "this hermes tried
    and the builder threw". The `catalog` block made that worst: it exists
    precisely to separate "never configured" from "configured and dead", so a
    silent drop fell the client back into the indistinguishable rendering the
    block was added to end.

    So a raise records ``block_errors[name] = <ExceptionClass>`` — the class NAME
    only, never ``str(exc)``, the same disclosure rule
    ``usage_lanes.detect.usage_failure`` and [credential_token_preview] follow: a status
    probe's message can carry a resolved key, a URL or a header.

    ``block_errors`` is written ONLY when something actually threw. A healthy
    build carries no such key at all, so the three wire states stay distinct:
    block present (built), block absent with no ``block_errors`` (old hermes /
    never emitted), block absent and named in ``block_errors`` (this hermes
    tried and failed).
    """
    try:
        value = builder()
    except Exception as exc:  # class name only, block isolated
        payload.setdefault("block_errors", {})[name] = type(exc).__name__
        return
    payload[name] = value


def _provider_visibility_catalog() -> list[dict]:
    """The `catalog` block: every CONNECTABLE provider, credential or not.

    Failure-isolated by its caller like every other v2 block. See
    `agent_runtime.providers.login_catalog.provider_login_catalog` for why this exists —
    in one line: without it a client cannot distinguish "never configured" from
    "configured and dead", because both render as an absence of usable models.
    """
    from agent_runtime.providers import provider_login_catalog
    from agent_runtime.providers import supports_browser_login, browser_login_methods

    # The machine sign-in methods are the transport's to advertise, so they are
    # decorated here, on the one producer the Launcher reads, not in the catalog.
    return [
        {
            **row,
            "browser_login": supports_browser_login(row["id"]),
            "browser_login_methods": browser_login_methods(row["id"]),
        }
        for row in provider_login_catalog()
    ]


def _lift_reopened_cooldowns(pool, entries: list, provider: str = "") -> list:
    """Clear a cooldown that has elapsed or (Codex) reopened early before reporting it.

    Live 2026-10-15: Connections showed a ChatGPT/Codex credential "Temporarily
    limited" until 2026-10-21 while its usage read healthy and a turn answered at once.
    A cooldown is only lifted where a credential is SELECTED (upstream's
    ``_available_entries(clear_expired=True)``, with its throttled quota probe); this read
    never selected, so it reported a stale window for days. The same public lift
    ``select()`` performs (``CredentialPool.lift_reopened_cooldowns``), run only when an
    entry is in cooldown; a failure keeps the rows as read and is logged with the provider
    id (``provider_cooldown_lift_failed``) — this read may run a Codex quota probe.
    """
    from agent.credential_pool import STATUS_EXHAUSTED

    if not any(getattr(entry, "last_status", None) == STATUS_EXHAUSTED for entry in entries):
        return entries
    try:
        pool.lift_reopened_cooldowns()
        from .credential_source import visible_entries

        return visible_entries(provider, pool.entries())
    except Exception as exc:
        logger.warning("provider_cooldown_lift_failed provider=%s error=%s", provider or "-", type(exc).__name__,
                       exc_info=True)
        return entries


def _credential_source(provider: str) -> Optional[dict]:
    """``{chosen, effective, sources}`` for a provider ``PROVIDER_CREDENTIAL_SOURCES`` declares, else
    None — the ONE fact a client reads for "which stored credential do turns spend", so it never
    infers it from pool rows (the unchosen family can be pruned or benched). A raise reads as None:
    it never breaks the credential payload."""
    try:
        from agent_runtime.providers import credential_source_block

        return credential_source_block(provider)
    except Exception:
        return None


def pool_provider_ids() -> set[str]:
    """The exact pool names listed by this home, including configured custom pools. An alias is its
    provider: the registry also holds each plugin's aliases as keys, and a key saved once would be listed twice."""
    from agent.credential_pool import list_custom_pool_providers
    from hermes_cli.auth_plugin_providers import canonical_registry_rows

    return {*(provider for provider, _ in canonical_registry_rows()), "openrouter", *list_custom_pool_providers()}


def build_provider_visibility(*, outward: bool = False) -> dict:
    """Typed, machine-readable snapshot of every credential pool — the contract
    the Launcher's provider/model surfaces consume instead of scraping the
    human `hermes auth list` table. Mirrors that command's provider iteration
    (skips empty pools, marks the selected credential) but emits structure, not
    prose, so a present-but-failing credential is never indistinguishable from
    an absent one. ``outward``: for a caller that is not this machine's owner, under neutral sign-in names.
    """
    from agent.credential_pool import load_pool
    from .provider_refusal import operator_text
    from .sign_in_names import outward_names
    from .anthropic_source import entry_family
    from .credentials import credential_write_refusal, owned_pools, owns_credential_home
    from .credential_source import visible_entries
    from .login_catalog import provider_disabled

    providers_out = []
    stores: Optional[list] = None
    for provider in sorted(pool_provider_ids()):
        if provider_disabled(provider):
            continue  # never even read a switched-off provider's credential source
        pool = load_pool(provider)
        # fork: a borrowed CLI login is never Eternia's connection (RT-ANTHROPIC-ACCOUNT-NEVER-BORROWS-CLAUDE-CODE-LOGIN)
        entries = visible_entries(provider, pool.entries())
        if not entries:
            continue
        entries = _lift_reopened_cooldowns(pool, entries, provider)
        current = pool.peek()
        refused: dict[str, dict] = {}
        if any(str(getattr(entry, "source", "") or "").startswith("env:") for entry in entries):
            try:
                stores = namespace_auth_stores() if stores is None else stores
                refused = refused_tokens(provider, stores)
            except Exception:  # the fold only darkens a row; it never breaks the payload
                logger.warning("provider_token_fold_failed provider=%s", provider, exc_info=True)
        # MUTATION: leave this {} and test_a_paired_device_reads_a_neutral_name_for_a_sign_in reads the login's own.
        names = outward_names(entries) if outward else {}
        credentials = []
        for idx, entry in enumerate(entries, start=1):
            credentials.append(
                {
                    "id": entry.id,
                    "kind": (entry_family(entry) if provider == "anthropic"
                             else "api_key" if entry.auth_type == "api_key" else "account"),
                    "index": idx,
                    "label": names.get(entry.id, entry.label),
                    "auth_type": entry.auth_type,
                    "source": display_source(entry.source),
                    "selected": current is not None and entry.id == current.id,
                    "health": folded_health(entry, refused),
                    # Last-4 only, matching the dashboard's existing preview
                    # rule. Enough to tell two keys apart in a UI; never enough
                    # to use. See credential_token_preview for why this is the
                    # only shape allowed anywhere near this payload.
                    "token_preview": credential_token_preview(entry),
                }
            )
        if outward:
            for row in credentials:
                if row["health"].get("message"):  # may quote the provider's own words
                    row["health"] = {**row["health"], "message": operator_text(row["health"]["message"])}
        providers_out.append({"id": provider, "credentials": credentials,
                              "credential_source": _credential_source(provider)})
    payload: dict = {
        "schema": "hermes.provider_visibility/v2",
        "providers": providers_out,
    }
    if providers_out:
        pools = owned_pools() if owns_credential_home() else {}
        for row in providers_out:
            for credential in row["credentials"]:
                credential["removable"] = credential_write_refusal(
                    pools, row["id"], credential["id"], removing=True) is None
    # v2 additions (transport plan W4): the fields the launcher used to
    # scrape out of the human `hermes status` ◆-box — model/provider, API-key
    # presence (upstream's `status_auth._API_KEYS` is the box's own registry,
    # read directly so this cannot drift from it), and OAuth login state. Each block is
    # failure-isolated: a broken import or status probe drops the block, it
    # NEVER breaks the credential payload above (which the launcher's model
    # switcher depends on). Consumers treat an absent block as "fall back to
    # the scrape", exactly like a v1 hermes — and since EG-6.1 a block that
    # dropped because its builder RAISED is named in `block_errors` by exception
    # class, so absence no longer means two things. See
    # [_record_visibility_block].
    _record_visibility_block(payload, "environment", provider_visibility_environment)
    _record_visibility_block(payload, "api_keys", provider_visibility_api_keys)
    _record_visibility_block(payload, "auth_logins", provider_visibility_auth_logins)
    from agent_runtime.install_roots import runs_here

    if runs_here("agent_runtime.local_llm.manager"):
        from agent_runtime.local_llm import local_llama_catalog_visibility

        _record_visibility_block(payload, "local_llama", local_llama_catalog_visibility)
    # The `catalog` block (plan PL-1). Additive and failure-isolated exactly
    # like the three blocks above, and — deliberately — WITHOUT a schema bump.
    #
    # Decided out loud at PL-1: the schema string stays
    # `hermes.provider_visibility/v2`. Every consumer feature-detects blocks
    # rather than reading the version (the Launcher decides "v2" by the
    # presence of `environment`, and never reads `schema` at all), so a bump
    # buys no consumer behaviour; meanwhile the string IS pinned by tests, one
    # of which was left stale and red by the v1→v2 bump. A version string
    # nothing branches on is a change-detector, so the additive-key path — the
    # one the plan names as preferred when a consumer pins the string — is
    # taken. `catalog` present ⇒ this hermes can name connectable providers.
    _record_visibility_block(payload, "catalog", _provider_visibility_catalog)
    # Each provider's readiness reads the catalog row's model picker built just above (one live
    # Codex catalog read, not two); a dropped catalog block reads as an unknown catalog.
    pickers = {row["id"]: row.get("model_picker") for row in payload.get("catalog") or ()}
    for row in providers_out:
        # MUTATION: judge every provider ``ready`` and test_each_provider_reads_back_its_readiness reddens.
        row["readiness"] = provider_readiness(row["credentials"], pickers.get(row["id"]))
    # The `dependencies` block (owner ruling 2026-10-15): which providers this
    # interpreter cannot run for lack of their SDK, and the one extra that fixes
    # each — a Connections row's warning and its install action. Additive and
    # failure-isolated like the blocks above.
    from agent_runtime.providers import provider_dependency_report
    _record_visibility_block(payload, "dependencies", provider_dependency_report)
    # Every lane's readiness, the active one and the runtime's access word
    # (RT-FU-THE-PROVIDER-LIST-GIVES-EVERY-LANE-ITS-READINESS-ACTIVE-ISSUE-AND-ACCESS): read from the
    # blocks above, so Eternia derives none of them. Additive and failure-isolated like every block.
    active_id = active_provider_id()
    payload["active_provider_id"] = active_id
    _record_visibility_block(payload, "lanes", lambda: provider_lanes(payload, active_id))
    if "lanes" in payload:
        payload["access"] = provider_access(payload["lanes"])
    return payload
