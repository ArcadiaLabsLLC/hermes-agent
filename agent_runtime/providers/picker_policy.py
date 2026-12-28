"""Non-secret model-picker provenance for the harness provider descriptors.

Compatibility is browse curation, NOT account entitlement. Codex uses a
bounded, account-scoped live catalog; credentials never enter this projection.
"""

from __future__ import annotations

__layer__ = "policy"

import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import List, Optional

MODEL_PICKER_POLICY_SCHEMA = "hermes.model_picker_policy/v1"

# Billing is route metadata, not login shape: e.g. Anthropic's external flow is
# also an API-key entrance. Unknown account terms must never become "included".
_ACCOUNT_ROUTES = frozenset({
    "openai-codex", "copilot", "copilot-acp", "claude-code", "qwen-oauth",
    "minimax-oauth", "xai-oauth",
})


def model_picker_policy_for(slug: str) -> dict:
    """Project a route, isolating discovery failures to that descriptor only."""
    policy = {
        "schema": MODEL_PICKER_POLICY_SCHEMA,
        "billing_mode": "account" if slug in _ACCOUNT_ROUTES else "catalog",
        "catalog_mode": "reference",
        "source": "models.dev",
    }
    if slug != "openai-codex":
        return policy

    policy["source"] = "hermes_cli.codex_models"
    token = None
    try:
        from agent_runtime.upstream_doors import pool_codex_credential, read_codex_tokens

        # Match runtime's singleton > pool precedence using reads only. The runtime resolver
        # can import/refresh/probe and write auth, which is inappropriate on the frequent
        # provider-status path. The global-root rung that used to sit between these two was
        # retired by the 2026-09-17 theme-7 ruling: a persona that shares the head's
        # credentials has that store bound as its ACTIVE one, so the singleton read IS it.
        try:
            token = read_codex_tokens()["tokens"]["access_token"]
        except Exception:
            token = pool_codex_credential()[0]
        models = get_verified_codex_models(token) if token else None
        if models is not None and (not isinstance(models, dict) or any(
            not isinstance(mid, str) or not mid.strip() for mid in models
        )):
            raise ValueError("Malformed live catalog")
        if models is not None:
            policy["catalog_mode"] = "verified"
            policy["model_ids"] = list(dict.fromkeys(mid.strip() for mid in models))
            # What a session on each model gets, not what the direct API sells: the two differ.
            policy["context_windows"] = {mid.strip(): size for mid, size in models.items() if size}
        else:
            policy["catalog_mode"] = "unavailable"
            policy["error"] = _unavailable_reason(token)
    except Exception:
        policy["catalog_mode"] = "unavailable"
        policy["error"] = "catalog_error"
    return policy


#: Seconds of remaining life under which a stored Codex access token reads as expiring: the
#: runtime refreshes it on its next resolve, so an ``unavailable`` answer is transient.
_EXPIRING_SKEW_SECONDS = 120


def _unavailable_reason(token: str | None) -> str:
    """Why a Codex catalog is ``unavailable`` — a typed code, never a credential or account id.

    ``credential_missing``: no stored token; ``credential_expiring``: the token is expired or about
    to be (a client should probe again after the runtime refreshes it); ``catalog_unverified``: a
    live token whose catalog could not be verified."""
    if not token:
        return "credential_missing"
    from agent_runtime.upstream_doors import codex_access_token_is_expiring

    if codex_access_token_is_expiring(token, _EXPIRING_SKEW_SECONDS):
        return "credential_expiring"
    return "catalog_unverified"


# Process-local only. The key is a one-way token digest; neither credentials nor
# account identifiers cross the provider-visibility wire.
_picker_lock = threading.Lock()


def _picker_cache_path() -> Path:
    from hermes_constants import get_hermes_home

    return get_hermes_home() / "cache" / "codex-model-picker.json"


def get_verified_codex_models(access_token: str) -> Optional[dict[str, Optional[int]]]:
    """Visible live base IDs plus Hermes-local 900K context aliases, each with its context size.

    None means unverified; an empty dict is a valid live empty account catalog.
    The bounded disk cache spans short-lived `harness providers` processes.
    No unverified base models (including Astra or Spark) are synthesized.
    """
    from agent.codex_headers import codex_account_headers

    if not access_token or not codex_account_headers(access_token).get("ChatGPT-Account-ID"):
        return None
    key = hashlib.sha256(access_token.encode("utf-8")).hexdigest()
    now = time.time()
    with _picker_lock:
        path = _picker_cache_path()
        try:
            cached = json.loads(path.read_text(encoding="utf-8-sig"))
            if (cached.get("key") == key and cached.get("expires", 0) > now
                    and isinstance(cached.get("models"), dict)):
                return cached["models"] if cached.get("verified") else None
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        models = _fetch_verified_models_from_api(access_token)
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False
            ) as handle:
                json.dump({"key": key, "expires": time.time() + (300 if models is not None else 30),
                           "verified": models is not None, "models": models or {}}, handle)
                temporary = Path(handle.name)
            os.replace(temporary, path)
        except OSError:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
        return models


def _fetch_verified_models_from_api(access_token: str) -> Optional[dict[str, Optional[int]]]:
    """The account's live catalog through upstream's reader, or None when unverified.

    Upstream owns the request: ``codex_account_headers`` (account + residency
    headers) and ``fetch_codex_catalog_entries`` (newest-client URL first, the
    ``0.0.0`` sentinel as fallback). This function only ranks the answer.
    """
    try:
        import httpx
        from agent.codex_headers import codex_account_headers
        from agent.model_metadata import fetch_codex_catalog_entries
        from agent_runtime.upstream_doors import codex_ranked_models

        headers = {"Authorization": f"Bearer {access_token}", **codex_account_headers(access_token)}
        entries, status = fetch_codex_catalog_entries(lambda url: httpx.get(url, headers=headers, timeout=5))
        if status != 200:
            return None
        return codex_ranked_models(entries)
    except Exception:
        # HTTP exception messages may contain request headers. Never log them.
        return None
