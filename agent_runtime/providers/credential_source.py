"""Which STORED credential a provider's turns spend: ``providers.<id>.credential_source``.

A home can hold an Anthropic API key and a Claude account sign-in at once. Upstream's
ladder (``agent/anthropic_credentials.py::resolve_anthropic_token``) then spends the key on
every turn, and ``load_pool("anthropic")`` prunes the account rows so a 401/429 rotation
cannot flip the session onto OAuth. An explicit choice here replaces both behaviours:

* the resolver spends the CHOSEN family (``anthropic_source.resolve_chosen_anthropic_token``), and falls
  to the other only when the chosen one has nothing stored — never because the chosen
  token is benched for a model, which is the rotation guarantee the pruning protected;
* the pool keeps every row and BENCHES the unchosen family (:func:`benched_entry_ids`)
  while the chosen family has a row, instead of deleting it.

Unset keeps upstream's ladder byte for byte (a CLI user who hand-wrote a key sees no
change). The choice is per home: it lives in the bound provider home's ``config.yaml``
(``HERMES_AUTH_HOME`` when a binding shares the HEAD home's store, else this home), next to
the ``.env`` and ``auth.json`` that hold the credentials it chooses between.

Plan: Eternia ``docs/mission_control/planned/PROVIDER_API_KEY_AND_USAGE_SOURCE_2026-11-02.md``
(D2); row ``RT-ANTHROPIC-CREDENTIAL-SOURCE-CHOICE``. No credential value leaves this module:
the block answers ids, labels and booleans.

**Eternia's Anthropic Account never borrows Claude Code's login** (owner, 2026-11-14,
``RT-ANTHROPIC-ACCOUNT-NEVER-BORROWS-CLAUDE-CODE-LOGIN``: "the boundry its being put in is its
own connector login button"). In a process Eternia spawned (``HERMES_LAUNCHER_SPAWNED=1``,
:func:`borrowed_login_fenced`) the account half is the Hermes PKCE grant the connection's Sign
in button drives (plus an env token or a manual row the user put there, each shown on its own):
the pool's ``claude_code`` row is benched, the resolver decides every turn itself so upstream's
ladder never reaches ``~/.claude/.credentials.json`` / the Keychain, and the status facts
(:func:`present_credential_sources`, :func:`visible_entries`, :func:`account_signed_in`) never
count it. Upstream's readers still SEE the file; nothing here spends or reports it. Outside
Eternia (a CLI user) the ladder is upstream's, byte for byte.

**Generic here, per provider there.** This module is the choice, the bench, the fence and the
block for any provider; a provider that declares a choice (``login_catalog``'s
``PROVIDER_CREDENTIAL_SOURCES``) brings a family reader in :data:`_FAMILY_READERS` — today only
Anthropic (:mod:`agent_runtime.providers.anthropic_source`).

**The fence is one table, per provider** (:data:`BORROWED_LOGINS`, review w1118a.66 D3,
``RT-FU-A-QA-COPYS-QWEN-AND-COPILOT-SIGN-INS-COME-FROM-THIS-COMPUTERS-OWN-CLI-LOGINS``): a QA
copy runs with the machine user's HOME, so every other program's login under it is the
owner's. Qwen's is the Qwen CLI's ``~/.qwen/oauth_creds.json``: fenced, its one reader
(``hermes_cli/auth_qwen.py::_read_qwen_cli_tokens``) refuses it through
:func:`refuse_borrowed_login`, so the pool never seeds it, the runtime ladder never spends or
refreshes (rotates) it, and its status reads signed out; a Qwen row the profile's own pool
holds is what a turn spends. Copilot ACP runs the Copilot CLI on that CLI's own login: fenced,
it reads not connected (:func:`account_signed_in`) unless the pool holds a row of its own.
"""

from __future__ import annotations

import importlib
from typing import Any, Iterable, Optional

from agent_runtime.providers.credentials import provider_config_home
from agent_runtime.providers.login_expiry import CHOSEN_CREDENTIAL_UNUSABLE
from agent_runtime.providers.provider_refusal import ProviderRefused

__layer__ = "stores"

__all__ = [
    "ACCOUNT",
    "API_KEY",
    "BORROWED_LOGINS",
    "BORROWED_SOURCES",
    "CHOSEN_CREDENTIAL_UNUSABLE",
    "account_signed_in",
    "benched_entry_ids",
    "borrowed_login_fenced",
    "chosen_credential_source",
    "chosen_credential_unusable",
    "chosen_unusable_message",
    "credential_source_block",
    "credential_source_ids",
    "first_paste_source",
    "has_secret",
    "present_credential_sources",
    "provider_source_set",
    "record_first_paste_source",
    "refuse_an_unusable_chosen_credential",
    "refuse_borrowed_login",
    "unsent_reason",
    "visible_entries",
]

ACCOUNT = "account"
API_KEY = "api_key"

#: Per provider that declares a choice, the module that reads its families: ``entry_family(entry)``,
#: ``present_sources()`` and ``ladder_source(present)`` (what an unset choice spends).
_FAMILY_READERS = {"anthropic": "agent_runtime.providers.anthropic_source"}

#: The ONE fence table: per provider, the pool sources that are another program's own login on
#: this computer, mirrored in. A provider listed here never borrows in a process Eternia spawned
#: (:func:`borrowed_login_fenced`); an empty set means that program's login is never a pool row
#: (the Copilot CLI runs on its own) and the provider reads connected only through its pool.
BORROWED_LOGINS: dict[str, frozenset[str]] = {
    "anthropic": frozenset({"claude_code"}),  # Claude Code's ~/.claude/.credentials.json / Keychain
    "qwen-oauth": frozenset({"qwen-cli"}),  # the Qwen CLI's ~/.qwen/oauth_creds.json
    "copilot-acp": frozenset(),  # the Copilot CLI's own login (``copilot --acp``)
}

#: Every borrowed pool source, whatever its provider.
BORROWED_SOURCES = frozenset().union(*BORROWED_LOGINS.values())


def borrowed_login_fenced(provider: str = "anthropic") -> bool:
    """True in a process Eternia spawned: the provider's account never borrows another CLI's login."""
    # MUTATION: drop "qwen-oauth" from BORROWED_LOGINS and test_qwen_cli_login_borrow_fence reddens.
    if provider not in BORROWED_LOGINS:
        return False
    import os

    from agent_runtime.install_roots import launcher_spawned

    # MUTATION: return False here and test_anthropic_account_never_borrows_claude_code_login reddens.
    return launcher_spawned(os.environ)


def refuse_borrowed_login(provider: str) -> Optional[str]:
    """Why a fenced provider's borrowed-login reader must not read, else None (read as upstream does).

    The one door an upstream reader of another program's login file asks, beside the file's path."""
    if not borrowed_login_fenced(provider):
        return None
    return (f"Eternia never signs in to {provider} with this computer's own command-line login; "
            "sign in through this profile's own credential pool.")


def _borrowed(entry: Any, provider: str = "anthropic") -> bool:
    return str(getattr(entry, "source", "") or "") in BORROWED_LOGINS.get(provider, frozenset())


def visible_entries(provider: str, entries: Iterable[Any]) -> list[Any]:
    """*entries* minus the borrowed rows a fenced provider never reports (the Connections facts)."""
    entries = list(entries)
    if not borrowed_login_fenced(provider):
        return entries
    return [entry for entry in entries if not _borrowed(entry, provider)]


def credential_source_ids(provider: str) -> tuple[tuple[str, str], ...]:
    """``((id, label), …)`` the provider declares; empty = no choice to make."""
    from agent_runtime.providers.login_catalog import PROVIDER_CREDENTIAL_SOURCES

    return PROVIDER_CREDENTIAL_SOURCES.get((provider or "").strip().lower(), ())


def _providers_config() -> dict:
    """The ``providers`` block of the bound provider home's config, else this profile's."""
    from agent_runtime.providers.credentials import bound_provider_config

    config = bound_provider_config()
    if config is None:
        from hermes_cli.config import load_config_readonly

        config = load_config_readonly() or {}
    providers = config.get("providers") if isinstance(config, dict) else None
    return providers if isinstance(providers, dict) else {}


def _family_reader(provider: str) -> Any:
    """The provider's family reader module, or None when it declares no choice."""
    name = _FAMILY_READERS.get(provider)
    return importlib.import_module(name) if name else None


def chosen_credential_source(provider: str) -> Optional[str]:
    """The declared id at ``providers.<provider>.credential_source``, else None. Never raises.

    A value the provider does not declare reads as unset, so a hand-edited typo keeps the
    ladder instead of benching a family by accident."""
    try:
        declared = {source_id for source_id, _label in credential_source_ids(provider)}
        if not declared:
            return None
        block = _providers_config().get((provider or "").strip().lower())
        value = block.get("credential_source") if isinstance(block, dict) else None
    except Exception:
        return None
    value = str(value or "").strip().lower()
    return value if value in declared else None


def has_secret(entry: Any) -> bool:
    """A pool row with a usable secret (an access token or a runtime key)."""
    for name in ("access_token", "runtime_api_key"):
        try:
            value = getattr(entry, name, None)
        except Exception:
            value = None
        if isinstance(value, str) and value.strip():
            return True
    return False


def benched_entry_ids(provider: str, entries: Iterable[Any]) -> frozenset[str]:
    """Ids of the unchosen family's rows, while the chosen family holds at least one row.

    Called once per ``CredentialPool._available_entries``: a benched row is skipped exactly
    like one in cooldown, so neither ``select`` nor a 401/429 rotation can lease it. With
    nothing stored for the chosen family the bench lifts, matching the resolver's fall-through."""
    entries = list(entries)
    fenced = frozenset(str(entry.id) for entry in entries
                       if _borrowed(entry, provider)) if borrowed_login_fenced(provider) else frozenset()
    reader = _family_reader(provider)
    chosen = chosen_credential_source(provider) if reader is not None else None
    if chosen is None:
        return fenced
    rows = [entry for entry in entries if has_secret(entry) and str(entry.id) not in fenced]
    if not any(reader.entry_family(entry) == chosen for entry in rows):
        return fenced
    return fenced | frozenset(str(entry.id) for entry in rows if reader.entry_family(entry) != chosen)


# ── the chosen kind cannot serve (review w1118a.69 D1) ───────────────────────
# A model pick and a turn refuse with CHOSEN_CREDENTIAL_UNUSABLE while every stored row of the CHOSEN
# kind is exhausted or refused and a saved credential of the other kind exists
# (RT-FU-A-SAVED-API-KEY-IS-NEVER-USED-WHILE-THE-CHOSEN-SIGN-IN-IS-EXHAUSTED, D1 (a)). The bench stays:
# ``credential_source`` is a spending choice, so nothing is spent from the other kind until the person
# switches (``runtime.provider.source.set``).


def chosen_credential_unusable(provider: str, pool: Any = None, *, model: Optional[str] = None) -> bool:
    """True when the chosen kind holds rows but none can serve *model*, and the other kind holds one.

    False (the usual refusal stands) when no choice is set, when the chosen kind has nothing stored
    (the bench lifts, :func:`benched_entry_ids`), when nothing of the other kind is saved, or when a
    chosen row is usable. *pool* is an already-loaded pool, else the provider's is loaded in the
    caller's profile. Never raises: a pool that cannot be read is not proof of anything."""
    reader = _family_reader(provider)
    chosen = chosen_credential_source(provider) if reader is not None else None
    if chosen is None:
        return False
    try:
        if pool is None:
            from agent.credential_pool import load_pool

            pool = load_pool(provider)
        fenced = borrowed_login_fenced(provider)
        rows = [entry for entry in pool.entries()
                if has_secret(entry) and not (fenced and _borrowed(entry, provider))]
        families = {reader.entry_family(entry) for entry in rows}
        if chosen not in families:
            return False
        # MUTATION: drop this guard and test_no_saved_other_kind_keeps_the_usual_refusal reddens.
        if not families - {chosen}:
            return False
        # The unchosen rows are benched while a chosen row is stored, so this is the chosen kind's answer.
        # MUTATION: return True here and test_a_usable_chosen_row_is_not_refused reddens.
        return not pool.has_available(model=model)
    except Exception:
        return False


def model_auth_refusal(provider: str, model: str, *, missing_auth: bool) -> str | None:
    """Explain an unavailable known route using evidence from this profile only."""
    from agent.credential_pool import load_pool
    from agent_runtime.providers.login_expiry import LOGIN_EXPIRED_REASON, pool_login_expired

    try:
        pool = load_pool(provider)
        if chosen_credential_unusable(provider, pool, model=model):
            return CHOSEN_CREDENTIAL_UNUSABLE
        if pool_login_expired(pool):
            return LOGIN_EXPIRED_REASON
        if missing_auth and pool is not None and not pool.entries():
            return "sign_in_required"
    except Exception:
        # A failed read is no evidence that sign-in would help.
        return None
    return None


def chosen_unusable_message(provider: str) -> str:
    """The refusal's words: which kind was chosen, and that the other kind is not spent. No secret."""
    labels = dict(credential_source_ids(provider))
    chosen = chosen_credential_source(provider) or ""
    other = next((label for source_id, label in labels.items() if source_id != chosen), "the other credential")
    return (f"Provider '{provider}': the credential chosen for its turns ({labels.get(chosen, chosen)}) cannot "
            f"be used right now, so the request was not sent. A saved {other} is not spent unless you "
            "switch to it; switch which credential this provider uses, or wait for the chosen one to recover.")


def refuse_an_unusable_chosen_credential(request: Any) -> None:
    """Refuse a run, before any token, while its provider's CHOSEN credential cannot serve and one of
    the other kind is saved: named, typed :data:`CHOSEN_CREDENTIAL_UNUSABLE`, and the other kind is
    never spent. The runner calls it inside the persona's profile (``operator_turn_policy.OperatorTurn``), so
    that profile's pool and choice are what is read."""
    if not getattr(request, "provider", None):
        return
    provider = str(request.provider)
    if chosen_credential_unusable(provider, model=getattr(request, "model", None)):
        from agent_runtime.providers.login_expiry import NamedProviderNotConfiguredError

        raise NamedProviderNotConfiguredError(chosen_unusable_message(provider), provider=provider,
                                              credentials_reason=CHOSEN_CREDENTIAL_UNUSABLE)


def unsent_reason(exc: BaseException, provider: Optional[str]) -> Optional[tuple[str, str]]:
    """``(code, sentence)`` for a turn that ended before its model was asked, because *provider* could not be used; None
    for any other failure. The sentence names the provider and nothing of *exc*, whose text may hold a path or address."""
    from agent.auxiliary_unavailable import ProviderNotConfiguredError
    from hermes_cli.auth_constants import AuthError
    from hermes_cli.models import provider_label

    from agent_runtime.providers.key_addresses import own_account_refused, provider_kept
    from agent_runtime.providers.login_expiry import NamedProviderNotConfiguredError, refused_key_error
    from agent_runtime.providers.provider_refusal_verdict import PROVIDER_UNAVAILABLE_REASON

    if (left_out := getattr(exc, "left_out", None)) is not None:  # a ``ProviderDependencyError``'s
        return left_out
    if isinstance(exc, NamedProviderNotConfiguredError) and exc.credentials_reason:  # its words are the chat's
        return exc.credentials_reason, str(exc)
    if (refused := refused_key_error(exc, provider)) is not None:
        return refused.credentials_reason, str(refused)
    if provider in (None, "", "auto"):
        return None
    # MUTATION: leave this out and test_an_own_account_that_fails_spends_nobody_elses names an address.
    if own := own_account_refused(provider):
        return PROVIDER_UNAVAILABLE_REASON, own
    if provider_kept(provider):
        label = provider_label(provider)
        return PROVIDER_UNAVAILABLE_REASON, (
            f"This agent's own setup sends {label} to an address that was not saved together with your key or sign-in, so "
            "nothing was sent. Give this agent its own key for that address, or take the address out of its setup, then send "
            "the message again.")
    switched_off = (_providers_config().get(provider) or {}).get("enabled") is False
    if not switched_off and not isinstance(exc, (AuthError, ProviderNotConfiguredError)):
        return None
    why, fix = ("is switched off", "Switch it on") if switched_off else (
        ("is not set up on this computer", "Set it up") if getattr(exc, "code", None) == "invalid_provider" else
        ("has no key or sign-in that works here", "Connect it"))
    return PROVIDER_UNAVAILABLE_REASON, (f"{provider_label(provider)} {why}, so nothing was sent. {fix} in Connections, or choose "
                                         "another model, then send the message again.")


# ── the fact a client reads ──────────────────────────────────────────────────


def present_credential_sources(provider: str) -> dict[str, bool]:
    """``{source_id: stored?}`` for every source the provider declares. Reads, never refreshes."""
    reader = _family_reader(provider)
    if reader is None:
        return {source_id: False for source_id, _label in credential_source_ids(provider)}
    return reader.present_sources()


def _effective_source(provider: str, chosen: Optional[str], present: dict[str, bool]) -> Optional[str]:
    if chosen is not None:
        if present.get(chosen):
            return chosen
        return next((source_id for source_id, stored in present.items() if stored), None)
    reader = _family_reader(provider)
    return reader.ladder_source(present) if reader is not None else None


def credential_source_block(provider: str) -> Optional[dict]:
    """``{chosen, effective, sources: [{id, label, present}]}``; None for a provider without a table.

    ``effective`` is what a turn spends now, so a client never infers it from pool rows."""
    table = credential_source_ids(provider)
    if not table:
        return None
    chosen = chosen_credential_source(provider)
    try:
        present = present_credential_sources(provider)
    except Exception:
        present = {source_id: False for source_id, _label in table}
    return {
        "chosen": chosen,
        "effective": _effective_source(provider, chosen, present),
        "sources": [{"id": source_id, "label": label, "present": bool(present.get(source_id))}
                    for source_id, label in table],
    }


def _pool_signed_in(provider: str) -> bool:
    """A row of the provider's own pool, with a secret, that is not a borrowed login."""
    from agent.credential_pool import load_pool

    return any(has_secret(entry) and not _borrowed(entry, provider) for entry in load_pool(provider).entries())


def account_signed_in(provider: str) -> Optional[bool]:
    """A fenced provider's sign-in fact (a stored credential of its own), else None (ask upstream).

    Upstream's ``get_auth_status`` counts every pool row, the borrowed one included; for Qwen and
    Copilot ACP it reads the CLI's own login, which a fenced process never counts."""
    if not borrowed_login_fenced(provider):
        return None
    if _family_reader(provider) is not None:
        return any(present_credential_sources(provider).values())
    # MUTATION: answer None here and test_copilot_acp_reads_not_connected_on_its_cli_login reddens.
    return _pool_signed_in(provider)


def first_paste_source(before: Optional[dict]) -> Optional[str]:
    """The source a first saved API key records, from the provider's block as it was before the save
    (plan D2): none when the provider offers no choice or one is already recorded; else ``account``
    when an Account is stored (the person keeps spending what they were spending), otherwise ``api_key``."""
    if before is None or before.get("chosen") is not None:
        return None
    present = {row["id"]: row["present"] for row in before.get("sources") or ()}
    # MUTATION: answer API_KEY always and test_a_first_key_beside_a_stored_account_keeps_the_account reddens.
    if present.get(ACCOUNT):
        return ACCOUNT
    return API_KEY if API_KEY in present else None


def record_first_paste_source(provider: str, before: Optional[dict]) -> Optional[dict]:
    """Record [first_paste_source] for *provider* after its key was saved, and answer the block after.

    Never raises: the key is already saved, and neither the choice's refusal nor a failed read unsaves
    it; the block (None when it cannot be read) shows what turns spend."""
    try:
        choice = first_paste_source(before)
        if choice is not None:
            try:
                provider_source_set(provider, choice)
            except ProviderRefused:
                pass
        return credential_source_block(provider)
    except Exception:
        return None


def provider_source_set(provider: str, source: str) -> dict:
    """Choose which STORED credential a provider's turns spend (``providers.<id>.credential_source``).

    Only a provider ``PROVIDER_CREDENTIAL_SOURCES`` declares, only a declared source, and only one
    with a credential stored — a choice of nothing would bench the family that works. Written on
    the bound provider home's ``config.yaml`` (where the credentials it chooses between live)
    through the round-trip YAML writer; selects nothing else (not ``model.provider``). The answer is the fact the client re-reads, never a secret.
    """
    from utils import atomic_roundtrip_yaml_update

    from agent_runtime.providers.credential_source import credential_source_block, credential_source_ids, present_credential_sources

    ids = [source_id for source_id, _label in credential_source_ids(provider)]
    if not ids:
        raise ProviderRefused("source_unsupported", provider=provider)
    if source not in ids:
        raise ProviderRefused("source_unknown", provider=provider, sources=ids)
    try:
        stored = present_credential_sources(provider).get(source)
    except Exception as exc:  # class name only
        raise ProviderRefused("source_failed", type(exc).__name__, provider=provider) from None
    if not stored:
        raise ProviderRefused("source_absent", provider=provider, source=source)
    path = provider_config_home() / "config.yaml"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("", encoding="utf-8")
        atomic_roundtrip_yaml_update(path, f"providers.{provider}.credential_source", source)
        block = credential_source_block(provider) or {}
    except Exception as exc:  # class name only
        raise ProviderRefused("source_failed", type(exc).__name__, provider=provider) from None
    return {"provider": provider, "source": source, "effective": block.get("effective"),
            "sources": block.get("sources", [])}
