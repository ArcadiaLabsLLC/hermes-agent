"""``runtime.provider.*`` — provider catalog, sign-in, refresh, usage and sign-out.

Translation shims and nothing else: the work is ``agent_runtime.providers.account``
(list / usage / refresh / sign-out over upstream's own functions) and
``agent_runtime.providers.signin`` (sign-in sessions over the machine sign-in
child). The contract a client integrates from is
``docs/agent-runtime-harness/runtime-provider-methods.md``.

Credentials never ride a frame: results are catalog rows, session state,
booleans and usage windows; a refusal carries a closed ``data.reason`` and, for
an unexpected raise, the exception CLASS name — never ``str(exc)``, which is why
every handler here catches instead of letting the dispatcher's
``handler error: {exc}`` boundary format one.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ

from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_NOT_FOUND,
    RpcContext,
    defer_or_inline,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.params import _text_param
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = [
    "PROVIDER_CONTRACT",
    "_runtime_provider_configure",
    "_runtime_provider_dependency_install",
    "_runtime_provider_env_token_remove",
    "_runtime_provider_key_set",
    "_runtime_provider_list",
    "_runtime_provider_models",
    "_runtime_provider_pack_activate",
    "_runtime_provider_credential_remove",
    "_runtime_provider_refresh",
    "_runtime_provider_reset",
    "_runtime_provider_signin_begin",
    "_runtime_provider_signin_cancel",
    "_runtime_provider_signin_complete",
    "_runtime_provider_signin_poll",
    "_runtime_provider_signout",
    "_runtime_provider_source_set",
    "_runtime_provider_usage",
]

#: This family's own result-shape number (the ``MEDIA_CONTRACT`` precedent).
PROVIDER_CONTRACT = 1

#: The longest pasted authorization code accepted (Anthropic's is ~100 chars).
MAX_CODE_CHARS = 2048

#: The longest pasted API key accepted (provider keys run to a few hundred chars).
MAX_KEY_CHARS = 4096

#: The most models.dev ids one ``runtime.provider.models`` call may ask for.
MAX_CATALOG_IDS = 64

#: Provider refusals that name a bad request rather than a failed operation.
_INVALID_PARAM_REASONS = frozenset({"provider_unknown", "auth_mode_unsupported", "auth_mode_unknown",
                                    "base_url_invalid", "source_unsupported", "source_unknown",
                                    "no_key_var", "empty_secret", "api_key_control_character"})

#: Provider refusals that name an agent this runtime cannot answer for (RT-PROVIDER-USAGE-PER-AGENT-PROFILE).
_NOT_FOUND_REASONS = frozenset({"agent_unknown", "credential_unknown"})

#: Provider refusals that name a state of the home rather than a bad request.
_CONFLICT_REASONS = frozenset({"source_absent", "agent_profile_unavailable", "env_token_unknown",
                               "credential_scope_mismatch", "credential_ambiguous", "credential_locked",
                               "credential_shared", "no_credential"})

_FAMILY_CODES = {"invalid_params": ERR_INVALID_PARAMS, "conflict": ERR_CONFLICT, "not_found": ERR_NOT_FOUND}


def _refused(rid: Any, method_name: str, reason: str, code: int, message: str = "", **data: Any) -> dict:
    return err(rid, code, message or f"{method_name} refused: {reason}", {"reason": reason, **data})


def _failed(rid: Any, method_name: str, exc: BaseException) -> dict:
    # The frame carries the class name only; the serve's own log keeps the traceback, so a
    # handler_failed is never again a failure nobody can read (RT-FU-A-MULTIPLEXED-SERVE-ANSWERS-YOUR-PROVIDER-LIST:
    # the owner's Connections read handler_failed for a day and errors.log held nothing).
    # MUTATION: drop this log line and test_provider_handler_failed_logs_its_traceback reddens.
    # Frames only, never the exception's message or locals: a provider write's message can carry the
    # key it was writing (test_the_key_is_in_no_reply_refusal_failure_or_log_line).
    import traceback

    frames = "".join(traceback.format_list(traceback.extract_tb(exc.__traceback__)))
    logger.error("provider_handler_failed method=%s error_class=%s\n%s", method_name, type(exc).__name__, frames)
    return err(rid, ERR_HANDLER_FAILED, f"{method_name} failed",
               {"reason": "handler_failed", "method": method_name, "error_class": type(exc).__name__})


def _stamp(result: dict) -> dict:
    return {"contract": PROVIDER_CONTRACT, **result}


def _answer(rid: Any, method_name: str, work: Callable[[], dict]) -> dict:
    """Run ``work`` and turn every outcome into ONE frame, credential-free."""
    from agent_runtime.install_roots import refresh_home_env
    from agent_runtime.providers import ProviderRefused
    from agent_runtime.providers import SignInRefused

    from agent_runtime.install_roots import profile_secret_fallback

    try:
        # A key ``auth set-key`` / ``auth remove`` wrote from another process is seen before the read
        # (RT-SERVE-STALE-ENV-AFTER-SET-KEY).
        refresh_home_env()
        # The serve's own home owns these credentials. Once the serve multiplexes (it hosts a turn on
        # another profile's store) an unscoped ``get_secret`` raises ``UnscopedSecretError``, and every
        # provider read and write here failed ``handler_failed`` (RT-FU-A-MULTIPLEXED-SERVE-ANSWERS-YOUR-PROVIDER-LIST,
        # the owner's Connections: "provider status refused: handler_failed"). The fallback is consulted only
        # while multiplexing with no scope bound, so a single-profile serve reads what it read before and a
        # named agent's own binding (``answer_for_agent``) still wins.
        # MUTATION: call ``work()`` outside this block and
        # test_provider_list_answers_on_a_multiplexed_serve reddens.
        with profile_secret_fallback(None):
            result = work()
        return ok(rid, _stamp(result))
    except SignInRefused as refusal:
        return _refused(rid, method_name, refusal.reason, _FAMILY_CODES[refusal.code], **refusal.data)
    except ProviderRefused as refusal:
        code = (ERR_INVALID_PARAMS if refusal.reason in _INVALID_PARAM_REASONS
                else ERR_NOT_FOUND if refusal.reason in _NOT_FOUND_REASONS
                else ERR_CONFLICT if refusal.reason in _CONFLICT_REASONS else ERR_HANDLER_FAILED)
        return _refused(rid, method_name, refusal.reason, code, refusal.message, **refusal.data)
    except Exception as exc:  # class name only, never the message
        return _failed(rid, method_name, exc)


def _off_reader(rid: Any, method_name: str, context: RpcContext | None, work: Callable[[], dict]) -> dict:
    """Network-bound work goes to the worker lane when the transport has one."""
    return defer_or_inline(rid, method_name, context, lambda: _answer(rid, method_name, work))


def _provider_or_refuse(rid: Any, method_name: str, params: dict) -> tuple[str | None, dict | None]:
    provider = _text_param(params, "provider")
    if provider is None:
        return None, _refused(rid, method_name, "provider_required", ERR_INVALID_PARAMS)
    return provider.lower(), None


def _login_id_or_refuse(rid: Any, method_name: str, params: dict) -> tuple[str | None, dict | None]:
    login_id = _text_param(params, "login_id")
    if login_id is None:
        return None, _refused(rid, method_name, "login_id_required", ERR_INVALID_PARAMS)
    return login_id, None


def _signins_or_refuse(rid: Any, method_name: str, context: RpcContext | None) -> tuple[Any, dict | None]:
    """This serve's sign-in sessions, or a ``service_unavailable`` refusal with no serve behind the call."""
    if context is None or context.provider_signins is None:
        return None, _refused(rid, method_name, "service_unavailable", ERR_CONFLICT)
    return context.provider_signins(), None


def _agent_target(params: dict):
    from agent_runtime.serve.rpc.serve_rpc.provider_agent_scope import AgentProviderTarget

    return AgentProviderTarget(_text_param(params, "persona_instance_id"), _text_param(params, "persona_id"))


# ── catalog / usage ──────────────────────────────────────────────────────────


@method("runtime.provider.list", tier=TIER_READ)
def _runtime_provider_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The real provider catalog with pools, logins and sign-in methods.
    Params: ``persona_instance_id`` / ``persona_id`` optional — answer under that agent's profile.
    Sign-in runs inside this serve, so there is nothing to warm (``prewarm_signin``, which an older
    Eternia still sends, is ignored — RT-PROVIDER-SIGN-IN-RUNS-INSIDE-THE-RUNNING-HERMES)."""
    from agent_runtime.providers import provider_list
    from agent_runtime.serve.rpc.serve_rpc.provider_agent_scope import answer_for_agent

    target = _agent_target(params)
    return _off_reader(rid, "runtime.provider.list", context,
                       lambda: answer_for_agent(target, provider_list))


@method("runtime.provider.models", tier=TIER_READ)
def _runtime_provider_models(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The models.dev entry of each asked catalog id, from the engine's own models.dev cache
    (RT-PHONE-PROVIDER-MODELS-FROM-THE-ENGINE): a phone has no installed home to read
    ``models_dev_cache.json`` from. Params: ``catalog_ids`` — a list of models.dev provider ids.
    Answers ``{"catalog": {<id>: <entry>}}``; an id the registry lacks is absent, not an error,
    and an empty registry answers ``{"catalog": {}}``. Only the asked ids ride the frame."""
    catalog_ids = params.get("catalog_ids")
    if catalog_ids is None:
        return _refused(rid, "runtime.provider.models", "catalog_ids_required", ERR_INVALID_PARAMS)
    if (not isinstance(catalog_ids, list) or len(catalog_ids) > MAX_CATALOG_IDS
            or not all(isinstance(cid, str) and cid for cid in catalog_ids)):
        return _refused(rid, "runtime.provider.models", "catalog_ids_invalid", ERR_INVALID_PARAMS,
                        max_ids=MAX_CATALOG_IDS)
    from agent_runtime.providers import models_dev_entries

    def work() -> dict:
        return {"catalog": models_dev_entries(catalog_ids)}

    return _off_reader(rid, "runtime.provider.models", context, work)


@method("runtime.provider.usage", tier=TIER_READ)
def _runtime_provider_usage(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Account limits / rate-limit windows. Params: ``provider`` optional — one provider's lane, or with
    none the ``hermes.account_usage/v1`` envelope (``{schema, generated_at, active_provider, lanes}``) over
    every signed-in lane, the answer ``hermes harness usage --json`` prints; ``persona_instance_id`` /
    ``persona_id`` optional — answer under that agent's profile, the way its turn runs. ``account.email`` is
    answered to the machine owner only; a paired device or any other remote caller reads it null."""
    from agent_runtime.serve.authorization.callers import is_machine_owner
    from agent_runtime.providers import provider_usage, usage_envelope, without_login_email
    from agent_runtime.serve.rpc.serve_rpc.provider_agent_scope import answer_for_agent

    provider = _text_param(params, "provider")
    target = _agent_target(params)
    # MUTATION: refuse provider_required with no provider and test_usage_with_no_provider_answers_only_signed_in_lanes reds.
    read = (lambda: provider_usage(provider.lower())) if provider is not None else usage_envelope
    owner = context is None or is_machine_owner(context.caller)
    # MUTATION: owner = True and test_a_paired_device_reads_no_login_email reds.
    shown = read if owner else (lambda: without_login_email(read()))
    return _off_reader(rid, "runtime.provider.usage", context, lambda: answer_for_agent(target, shown))


@method("runtime.provider.dependency.install", tier=TIER_CONSOLE)
def _runtime_provider_dependency_install(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Install the provider's one missing SDK extra into this runtime's environment. Params: ``provider``."""
    from agent_runtime.providers import install_provider_dependency

    provider, refusal = _provider_or_refuse(rid, "runtime.provider.dependency.install", params)
    if refusal is not None:
        return refusal
    return _off_reader(rid, "runtime.provider.dependency.install", context,
                       lambda: install_provider_dependency(provider))


@method("runtime.provider.pack.activate", tier=TIER_CONSOLE)
def _runtime_provider_pack_activate(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Load an unpacked provider pack without a restart. Params: ``site_packages`` (absolute)."""
    from agent_runtime.providers import activate_pack

    site_packages = _text_param(params, "site_packages")
    if site_packages is None:
        return _refused(rid, "runtime.provider.pack.activate", "site_packages_required", ERR_INVALID_PARAMS)
    return _answer(rid, "runtime.provider.pack.activate",
                   lambda: activate_pack(site_packages))


# ── sign-in session ──────────────────────────────────────────────────────────


@method("runtime.provider.signin.begin", tier=TIER_CONSOLE)
def _runtime_provider_signin_begin(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Start one sign-in. Params: ``provider``; ``flow``, ``profile`` optional."""
    provider, refusal = _provider_or_refuse(rid, "runtime.provider.signin.begin", params)
    if refusal is not None:
        return refusal
    flow, profile = _text_param(params, "flow"), _text_param(params, "profile")
    signins, unavailable = _signins_or_refuse(rid, "runtime.provider.signin.begin", context)
    if unavailable is not None:
        return unavailable
    return _answer(rid, "runtime.provider.signin.begin",
                   lambda: signins.begin(provider, flow, profile))


@method("runtime.provider.signin.poll", tier=TIER_CONSOLE)
def _runtime_provider_signin_poll(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The session's state. Params: ``login_id``."""
    login_id, refusal = _login_id_or_refuse(rid, "runtime.provider.signin.poll", params)
    if refusal is not None:
        return refusal
    signins, unavailable = _signins_or_refuse(rid, "runtime.provider.signin.poll", context)
    if unavailable is not None:
        return unavailable
    return _answer(rid, "runtime.provider.signin.poll", lambda: signins.poll(login_id))


@method("runtime.provider.signin.complete", tier=TIER_CONSOLE)
def _runtime_provider_signin_complete(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Hand a ``paste_code`` session its pasted code. Params: ``login_id``, ``code``."""
    login_id, refusal = _login_id_or_refuse(rid, "runtime.provider.signin.complete", params)
    if refusal is not None:
        return refusal
    code = _text_param(params, "code")
    if code is None or len(code) > MAX_CODE_CHARS or any(ch in code for ch in "\r\n\0"):
        return _refused(rid, "runtime.provider.signin.complete", "code_invalid", ERR_INVALID_PARAMS)
    signins, unavailable = _signins_or_refuse(rid, "runtime.provider.signin.complete", context)
    if unavailable is not None:
        return unavailable
    return _answer(rid, "runtime.provider.signin.complete",
                   lambda: signins.complete(login_id, code))


@method("runtime.provider.signin.cancel", tier=TIER_CONSOLE)
def _runtime_provider_signin_cancel(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Stop an unfinished sign-in. Params: ``login_id``."""
    login_id, refusal = _login_id_or_refuse(rid, "runtime.provider.signin.cancel", params)
    if refusal is not None:
        return refusal
    signins, unavailable = _signins_or_refuse(rid, "runtime.provider.signin.cancel", context)
    if unavailable is not None:
        return unavailable
    return _answer(rid, "runtime.provider.signin.cancel", lambda: signins.cancel(login_id))


# ── API key ──────────────────────────────────────────────────────────────────


def _on_phone() -> bool:
    """A bound host secure store is the only home a key may land in here (no plaintext ``.env``)."""
    import sys

    from agent_runtime.install_roots import installed_profile

    return sys.platform in installed_profile.PHONE_PLATFORMS


@method("runtime.provider.key.set", tier=TIER_CONSOLE)
def _runtime_provider_key_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Save a provider's API key in the serve's own home (RT-PHONE-PROVIDER-KEY-SAVED-BY-THE-ENGINE):
    ``hermes harness auth set-key --stdin`` without the child, for a phone that has no process to
    spawn. Params: ``provider``, ``key``; ``label`` optional (a custom pool's entry label).
    Calls the providers door's ``save_provider_key`` (the one credential choke point, then the
    default-model seed). The key lives in this call's params and one local; no frame and no log
    line carries it. On a phone the home ``.env`` is a host-store slot: unbound, it would be a
    plaintext file, so the method refuses (``host_store_unbound``)."""
    from agent_runtime.providers import save_provider_key

    name = "runtime.provider.key.set"
    provider, refusal = _provider_or_refuse(rid, name, params)
    if refusal is not None:
        return refusal
    key = _text_param(params, "key")
    if key is None or len(key) > MAX_KEY_CHARS:
        return _refused(rid, name, "key_invalid", ERR_INVALID_PARAMS, max_chars=MAX_KEY_CHARS)
    # A CR, LF, NUL or other hidden character is the one key check's, in ``set_key``
    # (``agent_runtime/providers/api_key_check.py``): trimmed at the ends, refused ``api_key_control_character`` inside.
    if _on_phone():
        from agent_runtime.store import binding as host_store

        if not host_store.bound():
            return _refused(rid, name, "host_store_unbound", ERR_CONFLICT)
    label = _text_param(params, "label")

    return _off_reader(rid, name, context, lambda: save_provider_key(provider, key, label=label, requested_by=name))


# ── refresh / sign-out ───────────────────────────────────────────────────────


def _pool_write(rid: Any, name: str, params: dict, context: RpcContext | None,
                action: Callable[..., dict], *, required: bool) -> dict:
    provider, refusal = _provider_or_refuse(rid, name, params)
    if refusal is not None:
        return refusal
    if params.keys() - {"provider", "credential"}:
        return _refused(rid, name, "scope_unsupported", ERR_INVALID_PARAMS)
    credential = _text_param(params, "credential")
    if credential is None and (required or "credential" in params):
        return _refused(rid, name, "credential_required", ERR_INVALID_PARAMS)
    return _off_reader(rid, name, context, lambda: action(provider, credential))


@method("runtime.provider.reset", tier=TIER_CONSOLE)
def _runtime_provider_reset(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Clear local credential status. Params: provider, optional credential id."""
    from agent_runtime.providers import provider_reset

    return _pool_write(rid, "runtime.provider.reset", params, context, provider_reset, required=False)


@method("runtime.provider.credential.remove", tier=TIER_CONSOLE)
def _runtime_provider_credential_remove(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Remove one credential. Params: provider, credential id."""
    from agent_runtime.providers import provider_credential_remove

    return _pool_write(rid, "runtime.provider.credential.remove", params, context,
                       provider_credential_remove, required=True)


@method("runtime.provider.refresh", tier=TIER_CONSOLE)
def _runtime_provider_refresh(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Rotate one pooled OAuth grant. Params: ``provider``; ``credential`` optional."""
    from agent_runtime.providers import provider_refresh

    provider, refusal = _provider_or_refuse(rid, "runtime.provider.refresh", params)
    if refusal is not None:
        return refusal
    credential = _text_param(params, "credential")
    return _off_reader(rid, "runtime.provider.refresh", context,
                       lambda: provider_refresh(provider, credential))


@method("runtime.provider.env_token.remove", tier=TIER_CONSOLE)
def _runtime_provider_env_token_remove(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Remove a stale env token sign-out reported. Params: ``provider``, ``variable`` (one of the
    signout answer's ``env_tokens[].variable``)."""
    from agent_runtime.providers import provider_env_token_remove

    provider, refusal = _provider_or_refuse(rid, "runtime.provider.env_token.remove", params)
    if refusal is not None:
        return refusal
    variable = _text_param(params, "variable")
    if variable is None:
        return _refused(rid, "runtime.provider.env_token.remove", "variable_required", ERR_INVALID_PARAMS)
    return _off_reader(rid, "runtime.provider.env_token.remove", context,
                       lambda: provider_env_token_remove(provider, variable))


@method("runtime.provider.signout", tier=TIER_CONSOLE)
def _runtime_provider_signout(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Clear this provider's sign-in. Params: ``provider``."""
    from agent_runtime.providers import provider_signout

    provider, refusal = _provider_or_refuse(rid, "runtime.provider.signout", params)
    if refusal is not None:
        return refusal
    return _off_reader(rid, "runtime.provider.signout", context,
                       lambda: provider_signout(provider))


@method("runtime.provider.configure", tier=TIER_CONSOLE)
def _runtime_provider_configure(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Set a multi-mode provider's ``model.auth_mode`` on the bound provider home.
    Params: ``provider``, ``auth_mode``; ``base_url`` optional. Selects the provider."""
    from agent_runtime.providers import provider_configure

    provider, refusal = _provider_or_refuse(rid, "runtime.provider.configure", params)
    if refusal is not None:
        return refusal
    auth_mode = _text_param(params, "auth_mode")
    if auth_mode is None:
        return _refused(rid, "runtime.provider.configure", "auth_mode_required", ERR_INVALID_PARAMS)
    base_url = params.get("base_url")
    if base_url is not None and not isinstance(base_url, str):
        return _refused(rid, "runtime.provider.configure", "base_url_invalid", ERR_INVALID_PARAMS)
    return _answer(rid, "runtime.provider.configure",
                   lambda: provider_configure(provider, auth_mode.lower(), base_url))


@method("runtime.provider.source.set", tier=TIER_CONSOLE)
def _runtime_provider_source_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Choose which stored credential the provider's turns spend (``providers.<id>.credential_source``).
    Params: ``provider``, ``source``. Selects nothing else."""
    from agent_runtime.providers import provider_source_set

    provider, refusal = _provider_or_refuse(rid, "runtime.provider.source.set", params)
    if refusal is not None:
        return refusal
    source = _text_param(params, "source")
    if source is None:
        return _refused(rid, "runtime.provider.source.set", "source_required", ERR_INVALID_PARAMS)
    return _answer(rid, "runtime.provider.source.set",
                   lambda: provider_source_set(provider, source.lower()))
