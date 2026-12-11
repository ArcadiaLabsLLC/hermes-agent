"""Fork-owned half of ``tools/tool_search.py``: the ``never_defer`` promotions, the
top-hit parameter schemas, and the always-present standalone ``tool_describe``
(RECORDED PARALLEL of upstream tool-search classify/describe — upstream-footprint-ledger
row ``tools/tool_search.py``).

Moved out of the upstream module by lane FOOTPRINT-DROP (2026-09-27); ``tool_search``
re-exports these names in one import line and calls them where the behaviour attaches.
"""

from __future__ import annotations

import functools
import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from tools.mcp.schema import mcp_prefixed_tool_name, sanitize_mcp_name_component
from tools.tool_search_catalog import BRIDGE_TOOL_NAMES, TOOL_CALL_NAME, TOOL_DESCRIBE_NAME

__layer__ = "stores"  # it keeps the turn's defer set and reads the launcher app functions store

#: Top search hits that carry their full ``parameters`` schema, and its size bound.
_SEARCH_HIT_SCHEMA_TOP_N = 3
_SEARCH_HIT_SCHEMA_MAX_CHARS = 6000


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


def parse_never_defer(never_defer_raw) -> tuple[str, ...]:
    """The config's ``never_defer`` list: stripped, non-empty, never a bridge name, sorted."""
    never_defer_names: set[str] = set()
    if isinstance(never_defer_raw, (list, tuple)):
        for item in never_defer_raw:
            try:
                cleaned = str(item).strip()
            except Exception:
                continue
            if not cleaned or cleaned in BRIDGE_TOOL_NAMES:
                continue
            never_defer_names.add(cleaned)
    return tuple(sorted(never_defer_names))


def attach_hit_parameters(record: dict[str, Any], index: int, params) -> None:
    """Inline a top hit's ``parameters`` so the model can call it without a describe round."""
    if index >= _SEARCH_HIT_SCHEMA_TOP_N:
        return
    params = params or {}
    try:
        if len(json.dumps(params, ensure_ascii=False)) <= _SEARCH_HIT_SCHEMA_MAX_CHARS:
            record["parameters"] = params
    except (TypeError, ValueError):
        pass


#: Fork tools that stay in the direct tool list. ``skill_search`` is the eternia-harness plugin's tool
#: (toolset ``skills``); upstream defers every plugin tool, and it used to stay eager only by being
#: named in upstream's core list in ``toolsets.py`` (moved here, lane h11-fp 2026-09-29).
#: The Mission Board tools ride with them (``RT-BOARD-TOOLS-NOT-EVIDENT``): the runtime HUD tells an agent a
#: board exists (``runtime_hud.hud`` "- Board: …"), and a told agent must SEE how — never find the tools
#: only after a ``tool_search``. They are every tool registered into the ``board`` toolset
#: (``tests/tools/test_board_tools_ride_eager_downstream.py`` holds the two sets equal).
BOARD_TOOLS = frozenset({"board_card_add", "board_cards"})
#: The opt-in ``schedule`` toolset's tools (``RT-SCHEDULE-TOOL-HIDDEN-FROM-OPTED-IN-AGENT``). A plugin tool, so
#: upstream deferred it: a persona whose profile declares ``schedule`` was sent 35 tools and not this one
#: (live, 2026-11-12). It is registered into a toolset only an opted-in profile declares, so naming it here
#: un-hides it for exactly those personas and grants nothing to anyone else
#: (``tests/agent_runtime/test_schedule_tool_sent_to_opted_in_agent.py`` holds the set equal to the toolset).
SCHEDULE_TOOLS = frozenset({"schedule_manage"})
# MUTATION: drop ``| SCHEDULE_TOOLS`` and test_schedule_tool_sent_to_opted_in_agent reddens (the tool is deferred).
#: The plan tool (``RT-PLAN-TOOL-IS-HIDDEN-BEHIND-TOOL-SEARCH``, owner 2026-11-14: "yes they should see the tool").
#: Upstream's curated ``tools.deferral.defer`` default names ``todo_list``; a direct call then answered
#: "does not exist" (live, 2026-11-14) and every Eternia plan surface reads what this tool writes. Promoted here,
#: not by editing upstream's default list, so the upstream footprint does not grow — the cost of that choice: a
#: user's own ``defer`` list cannot hide it (this set is checked first; the plan is a core surface). It grants
#: nothing: a session without the ``todo`` toolset still has no ``todo_list``. Measured 2026-11-14 (prompt_surface render):
#: +316 tool tokens a turn on every stock surface (its schema in, its catalog line out).
PLAN_TOOLS = frozenset({"todo_list"})
# MUTATION: drop ``| PLAN_TOOLS`` and test_plan_tool_rides_direct_by_default reddens (todo_list is deferred).
_BUILTIN_NEVER_DEFER = (frozenset({"agent_chat_send", "agent_chat_dispatches", "skill_search"})
                        | BOARD_TOOLS | SCHEDULE_TOOLS | PLAN_TOOLS)

#: MCP promotions, keyed by the server that produces them and spelled as that server EXPOSES each
#: tool. The registered name is derived below by the registry's own naming function — never typed by
#: hand: the first spelling of this set was the bare ``mcp_launcher_qa_open_app_tab`` while the
#: registry holds ``mcp__launcher_qa__mcp_launcher_qa_open_app_tab``, so the promotion matched
#: nothing and its pin, typed the same way, proved nothing (lane h-defer, owner run 2026-10-05).
#: The launcher_qa core verbs ride eagerly: a "screenshot news" turn spent two of its four model
#: round trips on tool_search + tool_describe before ``open_app_tab`` (owner run 2026-10-04). They
#: exist only in a run ADMITTED the ``launcher_qa`` server, so naming them here un-hides them for
#: exactly the personas that use it and grants nothing to anyone else.
#: ``capture_screenshot`` left the set (lane h-prompt-tools, ruling R2, 2026-10-05): zero calls on
#: record, and ``screenshot_window`` is the verb the screenshot skill teaches; it rides the listing.
_MCP_NEVER_DEFER_VERBS = {
    "launcher_qa": (
        "mcp_launcher_qa_open_app_tab",
        "mcp_launcher_qa_screenshot_window",
        "mcp_launcher_qa_launch_or_attach",
    ),
}
_MCP_NEVER_DEFER = {
    server: frozenset(mcp_prefixed_tool_name(server, verb) for verb in verbs)
    for server, verbs in _MCP_NEVER_DEFER_VERBS.items()
}
#: Every promoted MCP tool under its registered name: the set whose wire text is briefed
#: (``agent_runtime.chat_tools.downstream_schema.promoted_brief``), since the server's own manual rides eagerly.
PROMOTED_MCP_TOOLS: frozenset[str] = frozenset().union(*_MCP_NEVER_DEFER.values())
_NEVER_DEFER_TOOLS = _BUILTIN_NEVER_DEFER | PROMOTED_MCP_TOOLS


def never_defer_tool_names(config=None) -> frozenset[str]:
    """Promotions plus this connection's host preferences and config extension.

    Config EXTENDS the set; nothing in config can remove a hardcoded name.
    """
    if config is None:
        from tools.deferral import load_config_readonly

        config = load_config_readonly()  # no write on discovery
    from agent_runtime.launcher_app_functions import always_loaded_app_function_tools

    return (_NEVER_DEFER_TOOLS | always_loaded_app_function_tools() |
            frozenset(config.never_defer or ()))


logger = logging.getLogger("tools.deferral")


#: The running turn's per-persona defer extension (lane h-prompt-tools S1). The chat lane
#: re-assembles its agent's eager list with these names deferred
#: (``agent_runtime.chat_tools.chat_lane_defer``); the bridge's reads — the search catalog, the
#: ``tool_call`` resolve and scope checks — load their config through
#: ``tools.deferral.load_config_readonly``, which unions this set in, so a tool the
#: persona deferred is found and callable through the bridge exactly as a curated one is.
#: The assembly loader (``load_config``) never reads it: ``get_tool_definitions`` memoizes
#: its assembled list per toolset selection, and a persona's set must not reach that memo.
_TURN_DEFER_TOOLS: ContextVar[frozenset] = ContextVar("eternia_turn_defer_tools", default=frozenset())


@contextmanager
def scoped_turn_defer(names: Iterable[str] | None) -> Iterator[None]:
    """Bind ``names`` as this turn's defer extension for the bridge's config reads."""
    token = _TURN_DEFER_TOOLS.set(frozenset(str(n) for n in (names or ()) if str(n).strip()))
    try:
        yield
    finally:
        _TURN_DEFER_TOOLS.reset(token)


def with_turn_defer(config):
    """``config`` with the bound turn's defer extension unioned into ``defer_tools``.

    Deferring is never a grant: a name only matters if the session's own toolsets
    produced its definition, and the bridge's scope checks still require that."""
    extra = _TURN_DEFER_TOOLS.get()
    if not extra:
        return config
    return replace(config, defer_tools=frozenset(config.effective_defer_tools) | extra)


@dataclass(frozen=True)
class UnmatchedNeverDefer:
    """A never-defer name that matches NO registered tool, so it un-hides nothing.

    ``source`` is ``"hardcoded"`` (this module's promotions) or ``"config"``
    (``tools.deferral.never_defer``); ``registered_as`` is the one registered name whose
    MCP tail equals it — the bare-verb spelling that hid the launcher_qa promotion for a day.
    """

    name: str
    source: str
    registered_as: Optional[str] = None

    def message(self) -> str:
        hint = (f"; the registry spells it {self.registered_as!r} — list that name"
                if self.registered_as else "")
        return (f"tool_search never_defer ({self.source}) name {self.name!r} matches no "
                f"registered tool, so it keeps nothing eager{hint}")


def _registered_spelling(name: str, registered: frozenset) -> Optional[str]:
    """The single registered MCP name whose ``__<tool>`` tail is ``name``, else None."""
    tail = "__" + sanitize_mcp_name_component(name)
    hits = sorted(r for r in registered if r.endswith(tail))
    return hits[0] if len(hits) == 1 else None


def unmatched_never_defer(registry=None, config=None) -> tuple[UnmatchedNeverDefer, ...]:
    """Every never-defer name that matches no registered tool, after registration.

    A hardcoded MCP promotion is checked only once its server registered SOMETHING in this
    process (a run that never admitted ``launcher_qa`` owes none of its names); a config name
    is always checked. The hardcoded built-in names are held by
    ``tests/agent_runtime/chat_tools/test_tool_search_downstream.py`` against the registration fixture instead:
    whether a plugin tool exists at runtime is the plugin's business, not a defect here.
    """
    if registry is None:
        from tools.registry import registry
    if config is None:
        from tools.deferral import load_config_readonly

        config = load_config_readonly()
    registered = frozenset(registry.get_all_tool_names())
    found: list[UnmatchedNeverDefer] = []
    for server, promoted in sorted(_MCP_NEVER_DEFER.items()):
        if registry.get_tool_names_for_toolset(f"mcp-{server}"):
            found += [UnmatchedNeverDefer(n, "hardcoded", _registered_spelling(n, registered))
                      for n in sorted(promoted - registered)]
    found += [UnmatchedNeverDefer(n, "config", _registered_spelling(n, registered))
              for n in config.never_defer if n not in registered]
    return tuple(found)


_unmatched_warned: set = set()


def warn_unmatched_never_defer(registry=None, config=None) -> tuple[UnmatchedNeverDefer, ...]:
    """Log each :class:`UnmatchedNeverDefer` once per process at WARNING; returns all of them.
    Runs on every tool-definitions recomputation, i.e. after each MCP registration change."""
    found = unmatched_never_defer(registry, config)
    for item in found:
        if item not in _unmatched_warned:
            _unmatched_warned.add(item)
            logger.warning(item.message())
    return found


#: The ``tool_call`` shape restated where the agent first holds several names: a
#: ``tool_describe`` result. The bridge's own ``tool_call`` schema says it too, but an
#: agent handed three names by describe still sent all three in one call (owner
#: screenshot 2026-10-01, ``events.81417412.jsonl`` line 17549) and lost a round trip.
LOCAL_CALL_RULE = "A tool already in your tool list is called by name, not through tool_call."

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

    resolve_underlying_call.__doc__ = (upstream.__doc__ or "") + "\n\nFork: a registered eager name is admitted, not refused (tool_search_downstream)."
    return resolve_underlying_call


def admit_direct_in_scope(upstream):
    """``scoped_deferrable_names`` widened to the names the bridge may reach: deferred OR eager, in scope.

    Both scope checks — ``tools.calls._dispatch_bridge_tool`` and the executor's unwrap —
    read this one function, so the eager admission and the deferred admission cannot drift.
    """

    def scoped_deferrable_names(tool_defs):
        return frozenset(upstream(tool_defs)) | directly_available_names(tool_defs)

    scoped_deferrable_names.__doc__ = (upstream.__doc__ or "") + "\n\nFork: eager names in scope are included (tool_search_downstream)."
    return scoped_deferrable_names


def direct_describe_defs(current_tool_defs):
    """name -> function schema for every tool in the session's defs, deferrable or not.

    v0.22.2's ``dispatch_tool_describe`` indexes the deferrable subset only, so an in-session
    direct tool answered "directly-listed, not deferred" and lost its full manual; the fork's
    ``tool_describe`` serves it (tests/agent_runtime/test_launcher_app_function_discovery.py).
    """
    out = {}
    for td in current_tool_defs or ():
        fn = td.get("function") if isinstance(td, dict) else None
        name = fn.get("name") if isinstance(fn, dict) else None
        if name:
            out[name] = fn
    return out


def _query_tokens(query: str) -> list[str]:
    """``query`` in upstream's index tokens (lowercased, Snowball-stemmed), read through the
    PUBLIC ``build_catalog``: a def named ``_`` (no name words; no registry toolset, so no
    source label) whose description is the query indexes exactly the query's tokens. The
    stemmer stays upstream's, so an upstream tokenizer change cannot split the fork's tie
    path from upstream's admission (W0-G6: no ``_tokenize`` reach)."""
    from tools.tool_search_catalog import build_catalog

    entries = build_catalog([{"type": "function", "function": {"name": "_", "description": query}}])
    return list(entries[0]._tokens) if entries else []


def _bm25_corpus_stats(catalog) -> tuple[list[int], float, dict[str, int], int]:
    """The BM25 statistics ``search_catalog(corpus_stats=...)`` takes: doc lengths, average
    length, document frequency, document count. Fork-owned twin of upstream's private
    ``_corpus_stats`` (W0-G6); parity pinned in ``tests/agent_runtime/chat_tools/test_tool_search_downstream.py``."""
    doc_lengths = [len(entry._tokens) for entry in catalog]
    avg_dl = sum(doc_lengths) / max(len(doc_lengths), 1)
    doc_freq: dict[str, int] = {}
    for entry in catalog:
        for token in set(entry._tokens):
            doc_freq[token] = doc_freq.get(token, 0) + 1
    return doc_lengths, avg_dl, doc_freq, len(catalog)


def _bm25(query_tokens, doc_tokens, doc_lengths, avg_dl, doc_freq, n_docs, k1=1.5, b=0.75) -> float:
    """Standard BM25 of one document, the constants upstream's search ranks with. Fork-owned
    twin of upstream's private ``_bm25_score`` (W0-G6); parity pinned in
    ``tests/agent_runtime/chat_tools/test_tool_search_downstream.py``."""
    import math
    from collections import Counter

    score = 0.0
    dl = len(doc_tokens)
    doc_tf = Counter(doc_tokens)
    for q in query_tokens:
        df, tf = doc_freq.get(q, 0), doc_tf.get(q, 0)
        if df and tf:
            idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / max(avg_dl, 1.0)))
    return score


def keep_tied_intent_words(upstream):
    """``search_catalog`` that keeps every tool carrying ANY of the query's tied rarest words.

    Upstream admits only the tools carrying the query's single rarest word
    (``tools.tool_search_catalog._gate_token``); ``max`` keeps the first word of a rarity tie
    and drops, rather than ranks, the tools matching only the other. Since 6a44a81915 moved
    ``todo_list`` onto the direct list, ``owned`` and ``echo`` each sit in one tool, and
    "owned echo" returned ``process_manage`` ("subagent-owned") and never the editor's
    ``echo``: an agent could not find a tool it had (red-fix pass 2026-11-21, owner: "Fix the
    tie-break in the search itself, fork-side first").

    On a tie this runs upstream once per tied word with that word made the only rarest one
    (the other tied words' document frequency raised by a half, so they rank just below it,
    and upstream's admission and coverage rules apply unchanged), unions what the runs admit,
    and ranks the union by upstream's BM25 over the real statistics, the exact name first. A
    query with one rarest word, or whose rarest word no tool carries, is upstream's answer.
    """

    @functools.wraps(upstream)
    def search_catalog(catalog, query, limit=5, *, corpus_stats=None):
        query_tokens = _query_tokens(query) if catalog and limit > 0 else []
        stats = (corpus_stats or _bm25_corpus_stats(catalog)) if query_tokens else None
        doc_freq = stats[2] if stats else {}
        rarest = min((doc_freq.get(t, 0) for t in query_tokens), default=0)
        tied = sorted({t for t in query_tokens if doc_freq.get(t, 0) == rarest})
        if rarest == 0 or len(tied) < 2:
            return upstream(catalog, query, limit, corpus_stats=corpus_stats)
        admitted: set[int] = set()
        for word in tied:
            nudged = {**doc_freq, **{t: doc_freq[t] + 0.5 for t in tied if t != word}}
            run = upstream(catalog, query, len(catalog), corpus_stats=(stats[0], stats[1], nudged, stats[3]))
            admitted.update(id(entry) for entry in run)
        exact_name = query.strip().lower()

        def _rank(entry) -> float:
            if entry.name.lower() == exact_name:
                return float("inf")
            return _bm25(query_tokens, entry._tokens, *stats)

        pool = [entry for entry in catalog if id(entry) in admitted]
        pool.sort(key=_rank, reverse=True)
        return pool[:limit]

    search_catalog.__doc__ = (upstream.__doc__ or "") + (
        "\n\nFork: a rarity tie keeps every tied word's tools (tool_search_downstream.keep_tied_intent_words).")
    return search_catalog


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
        from tools.deferral import search_catalog  # the tie-keeping rebind, as the deferred search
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

    dispatch_tool_search.__doc__ = (upstream.__doc__ or "") + "\n\nFork: eager hits are reported as directly_available (tool_search_downstream)."
    return dispatch_tool_search


def tool_describe_schema() -> dict[str, Any]:
    """Return the fixed, always-available ``tool_describe`` schema.

    Injected into every resolved lane by ``model_tools`` independent of
    tool-search deferral so the model can always pull a brief-trimmed tool's
    full documentation. Bridge dispatch in ``model_tools.handle_function_call``
    routes it (``is_bridge_tool`` already recognizes the name), and
    ``dispatch_tool_describe`` serves the full registry-held docs + live
    parameter schema.
    """
    return {
        "type": "function",
        "function": {
            "name": TOOL_DESCRIBE_NAME,
            "description": (
                "Load a tool's full documentation and parameter reference by "
                "name. Tool descriptions in this list are brief; call "
                "tool_describe before the first use of an unfamiliar tool. "
                + LOCAL_CALL_RULE
            ),
            # Upstream's describe argument (the bridge's ``names``; a single string is one name), so
            # ``dispatch_tool_describe`` answers it through upstream's own list door (RESOLVER 7c,
            # recorded-parallels sheet; the fork's single ``name`` spelling is gone).
            "parameters": {
                "type": "object",
                "properties": {
                    "names": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Exact tool names to describe. A single string is accepted and treated as one name.",
                    },
                },
                "required": ["names"],
            },
        },
    }


def ensure_tool_describe_present(tool_defs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure ``tool_describe`` is in the model-facing tool list.

    No-op when it is already present (e.g. tool-search deferral already injected
    the full bridge trio, which includes ``tool_describe``). Otherwise appends
    the fixed standalone schema. Returns a new list; never mutates the input.
    """
    for td in tool_defs:
        if (td.get("function") or {}).get("name") == TOOL_DESCRIBE_NAME:
            return tool_defs
    return list(tool_defs) + [tool_describe_schema()]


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
