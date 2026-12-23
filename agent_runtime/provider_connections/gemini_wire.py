"""Where Google's OpenAI-style address differs from what the Chat Completions clients expect.

* A refusal's body is a one-item JSON list (``[{"error": {…}}]``), which no reader of ``error.body`` looks into.
* A thought comes as ordinary ``content``; ``extra_content.google.thought`` marks it.
* A tool call in the history without a signature is refused (HTTP 400), so one another model made gets Google's
  documented stand-in.

Both clients are built through the doors the core uses for every other provider, then wrapped at ``create``.
"""

from __future__ import annotations

__layer__ = "stores"

import contextlib
import json
import time
from collections.abc import Iterator
from typing import Any

#: What Google documents for a call its models did not sign.
_NOT_SIGNED_BY_GEMINI = {"google": {"thought_signature": "skip_thought_signature_validator"}}
_OPEN, _CLOSE = "<thought>", "</thought>"

#: The refusal code clients read for a used-up free limit (Eternia has the sentence for it).
FREE_LIMIT_USED = "google_free_limit_used"
DAILY_LIMIT_USED = "quota_exceeded"
_KEYS_PAGE = "https://aistudio.google.com/apikey"
_LIMITS_PAGE = "https://aistudio.google.com/rate-limit"


# ── the client ────────────────────────────────────────────────────────────────────────────────


def gemini_api_client(client_kwargs: dict[str, Any]) -> Any:
    """The build's own Chat Completions client (the SDK's, or raw HTTP where no SDK ships), wrapped."""
    from agent import process_bootstrap
    from agent.ssl_verify import resolve_httpx_verify
    from agent_runtime.provider_connections.sdk_free.client import sdk_free_client
    from hermes_cli.config_providers import get_custom_provider_tls_settings

    kwargs = {k: v for k, v in client_kwargs.items() if k != "auxiliary_chain"}
    if kwargs.get("http_client") is None:
        # The core has taken the person's certificate settings out of the kwargs by now.
        base_url = str(kwargs.get("base_url") or "")
        tls = get_custom_provider_tls_settings(base_url)
        verify = resolve_httpx_verify(
            ca_bundle=tls.get("ssl_ca_cert"), ssl_verify=tls.get("ssl_verify"), base_url=base_url)
        kwargs.pop("http_client", None)
        if (http_client := process_bootstrap.build_keepalive_http_client(base_url, verify=verify)) is not None:
            kwargs["http_client"] = http_client
    kwargs.setdefault("max_retries", 0)  # the turn loop retries
    client = sdk_free_client(kwargs, api_mode="chat_completions") or process_bootstrap.OpenAI(**kwargs)
    completions = client.chat.completions
    send = completions.create

    def create(*args: Any, **request: Any) -> Any:
        try:
            answer = send(*args, **request)
        except Exception as error:
            unwrap_refusal(error)
            raise
        if request.get("stream"):
            return _Stream(answer)
        for choice in getattr(answer, "choices", None) or ():
            _Thoughts().take_out(getattr(choice, "message", None))
        return answer

    completions.create = create
    return client


class _Stream:
    """The client's stream, each delta's thoughts taken out of its answer text."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)

    def __iter__(self) -> Iterator[Any]:
        thoughts = _Thoughts()
        try:
            for chunk in self._stream:
                for choice in getattr(chunk, "choices", None) or ():
                    thoughts.take_out(getattr(choice, "delta", None))
                yield chunk
        except Exception as error:
            unwrap_refusal(error)
            raise

    def __enter__(self) -> "_Stream":
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stream.close()


# ── thoughts ──────────────────────────────────────────────────────────────────────────────────


def _marked_as_thought(part: Any) -> bool:
    from agent.reasoning_carriers import field

    get = part.get if isinstance(part, dict) else lambda name: field(part, name)
    if get("thought") is True or get("type") in {"thought", "thinking", "reasoning"}:
        return True
    extra = get("extra_content")
    google = extra.get("google") if isinstance(extra, dict) else None
    return any(isinstance(side, dict) and side.get("thought") is True for side in (extra, google))


class _Thoughts:
    """Moves what is marked as a thought to ``reasoning_content``; a form nobody knows is left out."""

    def __init__(self) -> None:
        self._open = False  # a marked thought began, its closing tag may stand in the answer's first text

    def take_out(self, message: Any) -> None:
        content = getattr(message, "content", None)
        if content is None or content == "":
            return
        if isinstance(content, list):  # parts: only plain text is known to be answer
            answer = "".join(
                part["text"] for part in content
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
                and not _marked_as_thought(part))
            message.content = answer or None
            return
        if not isinstance(content, str):
            message.content = None
            return
        marked = _marked_as_thought(message)
        if not marked and not self._open:
            return  # plain answer; the core hides tagged thoughts itself
        thought, closed, answer = content.partition(_CLOSE)
        if not closed:
            thought, answer = (content, "") if marked else ("", content)
        self._open = marked and not closed
        message.content = answer or None
        if thought := thought.replace(_OPEN, ""):
            message.reasoning_content = thought


# ── history ───────────────────────────────────────────────────────────────────────────────────


def sign_unsigned_tool_calls(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """*messages*, the first tool call of each answer signed: Google wants one signature per answer, on its first."""
    from agent.reasoning_carriers import thought_signature

    def signed(message: dict[str, Any]) -> dict[str, Any]:
        calls = message.get("tool_calls") if isinstance(message, dict) else None
        if not isinstance(calls, list) or not calls or not isinstance(calls[0], dict):
            return message
        if thought_signature(calls[0].get("extra_content")):
            return message
        return {**message, "tool_calls": [{**calls[0], "extra_content": _NOT_SIGNED_BY_GEMINI}, *calls[1:]]}

    return [signed(message) for message in messages]


# ── refusals ──────────────────────────────────────────────────────────────────────────────────


def unwrap_refusal(error: Exception) -> None:
    """``error.body`` as the one refusal object other providers send, a used-up daily limit said in words."""
    body = getattr(error, "body", None)
    if body is None:
        with contextlib.suppress(Exception):
            body = json.loads(error.response.text)  # type: ignore[attr-defined]
    if isinstance(body, list):
        body = body[0] if body else None
    if not isinstance(body, dict):
        return
    inner = body.get("error")
    refusal = inner if isinstance(inner, dict) else body
    if getattr(error, "status_code", None) == 429:
        refusal = _daily_limit(refusal) or refusal
    with contextlib.suppress(Exception):
        error.body = refusal  # type: ignore[attr-defined]


def _daily_limit(refusal: dict[str, Any]) -> dict[str, Any] | None:
    """The refusal for a day's limit that is used up, or None for a limit per minute: Google names a short wait
    for both, and only the second one is over after it."""
    said = json.dumps(refusal, default=str).lower()
    if not any(sign in said for sign in ("perday", "quota_exceeded", "limit: 0")):
        return None
    free = "freetier" in said or "free_tier" in said
    whose = f"The {'free ' if free else ''}daily limit of this Google Gemini API key"
    reset = _next_midnight_pacific()
    return {
        "code": FREE_LIMIT_USED if free else DAILY_LIMIT_USED,
        "message": f"{whose} is used up. It starts again at midnight Pacific time. "
                   f"Google AI Studio shows your limits: {_LIMITS_PAGE}",
        **({"details": {"error_code": FREE_LIMIT_USED}} if free else {}),  # kept with the saved failed turn too
        **({"reset_at": reset} if reset is not None else {}),
    }


def classify_gemini_refusal(error: Any, *, status_code: int | None = None, **_facts: Any) -> dict[str, Any] | None:
    """The two refusals a person can do something about; None leaves the rest to the core."""
    body = getattr(error, "body", None)
    ends_here = {"retryable": False, "should_rotate_credential": True, "should_fallback": True}
    if isinstance(body, dict) and body.get("code") in (FREE_LIMIT_USED, DAILY_LIMIT_USED):
        return {"reason": "billing", **ends_here,
                "error_context": {key: body[key] for key in ("message", "reset_at") if key in body}}
    said = json.dumps(body, default=str).lower() if isinstance(body, dict) else str(error).lower()
    if status_code == 401 or (status_code == 400 and ("api key not valid" in said or "api_key_invalid" in said)):
        return {"reason": "auth", **ends_here, "error_context": {"display_message": (
            "Google does not accept this API key. Check it or make a new one in Google AI Studio "
            f"({_KEYS_PAGE}), then save it again.")}}
    return None


def _next_midnight_pacific() -> float | None:
    """When Google's daily limits start again; None where this device has no time zone table."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    try:
        zone = ZoneInfo("America/Los_Angeles")
    except Exception:
        return None
    tomorrow = datetime.fromtimestamp(time.time(), zone).date() + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=zone).timestamp()
