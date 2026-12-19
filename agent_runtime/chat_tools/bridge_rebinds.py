"""The fork's rebinds of upstream's tool-search bridge functions, each wrapping the upstream function it is handed.

Rebound in ``tools/deferral.py`` and ``agent/conversation_loop.py`` (marked ``fork seam`` lines): an in-scope eager
name is admitted through ``tool_call``, a search reports the
eager tools that answer it, and a direct call to a deferred tool is told the ``tool_call`` route.
"""

from __future__ import annotations

import functools
import json
from typing import Any, Iterable, Optional

from tools.tool_search_catalog import BRIDGE_TOOL_NAMES, TOOL_CALL_NAME

__layer__ = "models"


def _chat_def_name(td: Any) -> Any:
    """A chat-shape tool-def's ``function.name`` (None when absent or not a dict)."""
    if not isinstance(td, dict):
        return None
    return (td.get("function") or {}).get("name")


def _is_registered_tool(name: str) -> bool:
    """Whether the live registry holds ``name``; a raising registry reads as unregistered."""
    try:
        from tools.registry import registry

        return registry.get_entry(name) is not None
    except Exception:
        return False


#: Stamped on a search result that found an eager tool for a query.
DIRECT_CALL_RULE = (
    "Names under directly_available are already in your tool list: call them by name, "
    "not through tool_call."
)


# ── one door for a name the session already has (lane bridge-direct, 2026-10-08) ────
#
# Upstream's bridge refuses a ``tool_call`` that names a directly-listed tool and tells
# the model to call it by name. On the chat lane that correction costs a full provider
# round trip (a ~50K-token request, 4–16 s) for a call whose intent was unambiguous;
# Amelia turn ``agent-chat-send-db7a2d34`` (2026-10-08) paid it for the Launcher's
# generated-content list tool while the same name sat in its eager list. Both vendors'
# native discovery dispatch a discovered tool by name through one door, so the fork
# admits an in-scope eager name through the bridge and keeps upstream's correction for
# the one case it is right about: an UNKNOWN name. Scope is the union the executor and
# the dispatcher already check — a name must be in the session's own definitions — so
# this grants nothing; it only stops refusing what the session already offers.


def directly_available_names(tool_defs) -> frozenset[str]:
    """The names in ``tool_defs`` the model may call by name: scoped, not deferrable, not a bridge tool.

    Read from the session's PRE-ASSEMBLY definitions, the same list the bridge's scope
    checks read, so an eager tool the session never produced is not admitted here either.
    """
    from tools.deferral import is_deferrable_tool_name, load_config_readonly

    config = load_config_readonly()
    defer = config.effective_defer_tools
    names = set()
    for td in tool_defs or ():
        name = _chat_def_name(td)
        if not name or name in BRIDGE_TOOL_NAMES:
            continue
        if not is_deferrable_tool_name(name, defer, config=config):
            names.add(name)
    return frozenset(names)


def admit_direct_in_resolve(upstream):
    """``resolve_underlying_call`` that admits a registered eager name instead of refusing it.

    Upstream's answer stands for everything else: a connector batch, a multi-entry local
    batch, a bridge name, and an unknown name — the last keeps its "did you mean" correction,
    which is the one the model actually needs.
    """

    def resolve_underlying_call(args, session_tool_names=None):
        name, raw_args, err = upstream(args, session_tool_names)
        if err is None:
            return name, raw_args, err
        from tools.connectors import is_connector_name
        from tools.deferral import normalize_tool_call_entries

        entries, parse_err = normalize_tool_call_entries(args)
        if parse_err or len(entries) != 1:
            return name, raw_args, err
        candidate = entries[0]["name"]
        if is_connector_name(candidate) or not _is_registered_tool(candidate):
            return name, raw_args, err
        if session_tool_names is not None and candidate not in set(session_tool_names):
            return name, raw_args, err  # upstream scopes the call to the session's tools; so does the fork
        return candidate, entries[0]["arguments"], None

    resolve_underlying_call.__doc__ = (upstream.__doc__ or "") + "\n\nFork: a registered eager name is admitted, not refused (bridge_rebinds)."
    return resolve_underlying_call


def admit_direct_in_scope(upstream):
    """``scoped_deferrable_names`` widened to the names the bridge may reach: deferred OR eager, in scope.

    Both scope checks — ``tools.calls._dispatch_bridge_tool`` and the executor's unwrap —
    read this one function, so the eager admission and the deferred admission cannot drift.
    """

    def scoped_deferrable_names(tool_defs):
        return frozenset(upstream(tool_defs)) | directly_available_names(tool_defs)

    scoped_deferrable_names.__doc__ = (upstream.__doc__ or "") + "\n\nFork: eager names in scope are included (bridge_rebinds)."
    return scoped_deferrable_names


def mark_direct_hits(upstream):
    """``dispatch_tool_search`` that also says which EAGER tools answer a query.

    Upstream's catalog holds deferrable tools only, so a search for a capability the
    session already has eagerly returned its deferred siblings and hid the one to call
    (``launcher generated list`` → inspect/edit/update, 2026-10-08). The eager subset is
    searched with the same scorer and reported under ``directly_available`` per query,
    beside the unchanged ``matches``; nothing is added to ``tools`` because those schemas
    are already on the wire.
    """

    def dispatch_tool_search(args, *, current_tool_defs, config=None, connector_search=None, call=None):
        raw = upstream(args, current_tool_defs=current_tool_defs, config=config,
                       connector_search=connector_search, call=call)
        try:
            payload = json.loads(raw)
        except Exception:
            return raw
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            return raw
        from tools.deferral import search_catalog
        from tools.tool_search_catalog import build_catalog

        direct = directly_available_names(current_tool_defs)
        eager_defs = [td for td in current_tool_defs or () if _chat_def_name(td) in direct]
        if not eager_defs:
            return raw
        catalog = build_catalog(eager_defs)
        try:
            limit = max(1, min(int((args or {}).get("limit") or 5), 25))
        except (TypeError, ValueError):
            limit = 5
        marked = False
        for group in results:
            if not isinstance(group, dict):
                continue
            hits = search_catalog(catalog, str(group.get("query") or ""), limit=limit)
            if hits:
                group["directly_available"] = [hit.name for hit in hits]
                marked = True
        if marked:
            payload["direct_rule"] = DIRECT_CALL_RULE
        return json.dumps(payload, ensure_ascii=False)

    dispatch_tool_search.__doc__ = (upstream.__doc__ or "") + "\n\nFork: eager hits are reported as directly_available (bridge_rebinds)."
    return dispatch_tool_search


def deferred_call_route(name: Any, valid_tool_names: Iterable[str]) -> Optional[str]:
    """The answer for a direct call to a tool this session defers behind the bridge, or None.

    Upstream answers every name outside ``valid_tool_names`` (the eager list) with "does not
    exist" and its catalog, so a model calling a deferred tool by its own name is told the tool
    is missing and three such calls end the turn as partial (RT-DIRECT-CALL-TO-A-DEFERRED-TOOL-
    SAYS-IT-DOES-NOT-EXIST, live 2026-11-14 with ``todo_list``). None — upstream's answer — for a
    blank name (its anti-priming reply stays), a name no tool registered, a name the turn's
    config would not defer, or a session without ``tool_call``. Fail-open: never raises."""
    name = str(name or "").strip()
    if not name or TOOL_CALL_NAME not in set(valid_tool_names or ()):
        return None
    try:
        from tools.registry import registry
        from tools.deferral import is_deferrable_tool_name, load_config_readonly

        if registry.get_entry(name) is None:
            return None
        config = load_config_readonly()  # the turn's defer included (with_turn_defer)
        if not is_deferrable_tool_name(name, config.effective_defer_tools, config=config):
            return None
    except Exception:
        return None
    example = json.dumps({"calls": [{"name": name, "arguments": {}}]}, ensure_ascii=False)
    return (f"'{name}' is not in your direct tool list: it is loaded on demand. Call it through "
            f"{TOOL_CALL_NAME} with the same arguments, e.g. {TOOL_CALL_NAME} {example} "
            f"(put your arguments in \"arguments\").")


def route_deferred_name(upstream):
    """Wrap upstream's ``_invalid_tool_name_error_content`` with :func:`deferred_call_route`
    (the marked rebind in ``agent/conversation_loop.py``; ledger row of that file)."""

    @functools.wraps(upstream)
    def invalid_tool_name_error_content(name, valid_tool_names):
        route = deferred_call_route(name, valid_tool_names)
        return route if route is not None else upstream(name, valid_tool_names)

    return invalid_tool_name_error_content
