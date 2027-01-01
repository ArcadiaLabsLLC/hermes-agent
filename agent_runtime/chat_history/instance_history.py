"""Account-scoped pages over native persona-chat history, never a second catalog."""
from __future__ import annotations

import json
import logging
import math
from typing import Any

from agent_runtime.chat_binding import chat_heads
from agent_runtime.upstream_doors import session_chain_search_where, session_db_read_all, session_last_message_sql
from agent_runtime.chats import mark_lens_episodes
from agent_runtime.chats import ConversationOwnerError, request_client_scope, require_session_owner
from agent_runtime.agents import verify_instance_install, InstanceSelectionError
from agent_runtime.chats import instance_session_clause
from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.vocabulary import Refusal, chat_session_owner_instance_id, one_reading
from agent_runtime.agents import normalize_persona_or_template_id
from agent_runtime.chats import ChatNotFound, agent_chat_sql, chat_holder, open_chat, open_chat_stores, profile_at
from agent_runtime.chat_history.chat_list import chat_list_row
from agent_runtime.chat_history.history_rows import chat_facts, chat_history_row, _model_config
from agent_runtime.chat_history.live_chats import live_chats
from agent_runtime.agents import effective_workspace_id
from agent_runtime.workspaces import DEFAULT_WORKSPACE_ID
from agent_runtime.chat_tools import ChatToolPermissionStore, permission_options_for_subject

__layer__ = "lanes"

logger = logging.getLogger(__name__)


class InstanceHistoryRefused(Refusal, ValueError):
    @property
    def reason(self) -> str:
        return str(self)


#: The keys ``runtime.operator.conversation.list`` honours, published in the serve
#: manifest's ``params`` block (``serve_rpc.method_manifest.manifest``) so a client can tell
#: an honoured ``persona_instance_id`` / ``persona_id`` filter from a runtime that
#: would ignore it.
#: Pinned by ``tests/agent_runtime/serve_rpc_manifest.expected.json`` and
#: ``tests/agent_runtime/test_instance_history.py``. MUTATION: drop ``"query"`` and
#: ``test_serve_rpc_office.py``'s whole-manifest pins redden (a client would send a search an older
#: runtime ignores).
CONVERSATION_LIST_METHOD = "runtime.operator.conversation.list"
CONVERSATION_LIST_METHOD_PARAMS = (
    "all_accounts", "archived_only", "before", "client_scope", "include_archived", "install_id", "limit", "persona_id",
    "persona_instance_id", "query",
)

_INSTANCE_ID_LIMIT = 200
#: The most running or waiting chats added to a first page.
_LIVE_ROWS_MAX = 50
#: An account's chats are all read to tell which agents are its own: what tells it, never the stored prompt.
_OWN_CHATS_MAX = 100_000
_OWNER_COLUMNS = "s.id,source,model_config,parent_session_id"
# The same deliberate archive state as the saved-chat writer's receipt.
_USER_ARCHIVED_SQL = "(COALESCE(archived,0)<>0 AND COALESCE(auto_archived,0)=0)"
#: Upstream's stored ``session.list`` bound on ``query`` (``gateway/session_listing._QUERY_MAX_CHARS``).
_QUERY_MAX_CHARS = 200


def list_instance_conversations(params: dict) -> dict:
    if not params.get("install_id"):
        raise InstanceHistoryRefused("installation_required")
    try:
        verify_instance_install(params)
        owner = request_client_scope(params)
    except (ConversationOwnerError, InstanceSelectionError) as exc:
        raise InstanceHistoryRefused(str(exc)) from exc

    all_accounts = params.get("all_accounts", False)
    include_archived = params.get("include_archived", False)
    archived_only = params.get("archived_only", False)
    limit = params.get("limit", 50)
    if (type(all_accounts) is not bool or type(include_archived) is not bool
            or type(archived_only) is not bool or (include_archived and archived_only)
            or type(limit) is not int or not 1 <= limit <= 100):
        raise InstanceHistoryRefused("invalid_history_query")
    if owner is None and not all_accounts:
        raise InstanceHistoryRefused("client_scope_required")
    instance_id = params.get("persona_instance_id")
    if instance_id is not None and (not isinstance(instance_id, str) or not instance_id
                                    or len(instance_id) > _INSTANCE_ID_LIMIT):
        raise InstanceHistoryRefused("invalid_history_query")
    persona_id = _requested_persona(params.get("persona_id"))
    search = _requested_search(params.get("query"))
    # Optional filters join the cursor's scope only when asked. Each archive
    # mode and search pages only its own results.
    # MUTATION: leave ``query`` out of the scope and test_a_search_finds_a_chat_on_a_page_never_loaded reddens.
    scope = (params["install_id"], owner, all_accounts, instance_id, persona_id,
             *((True,) if include_archived else ()), *(("archived_only",) if archived_only else ()),
             *(("query", search) if search else ()))
    before = _history_position(params.get("before"), scope)
    live = live_chats()
    raw, rows = _account_page(
        params["install_id"], asker=owner, limit=limit, persona_id=persona_id,
        owner=None if all_accounts else owner, instance_id=instance_id, before=before,
        include_archived=include_archived, archived_only=archived_only, search=search, live=live)
    cursor = None
    if len(raw) > limit:
        last = raw[limit - 1][1]
        cursor = json.dumps([*scope, last["used_at"], last["id"]], separators=(",", ":"))
    if before is None and search is None and not archived_only:
        rows += _running_or_waiting(params["install_id"], {row["session_id"] for row in rows}, live, asker=owner,
                                    owner=None if all_accounts else owner, instance_id=instance_id,
                                    persona_id=persona_id, include_archived=include_archived)
    return {"conversations": rows, "next_cursor": cursor}


def read_instance_chats(instance_id, *, limit, before=None):
    """``(rows, the next page's position or None)``: one agent's chats, last used first, of EVERY account: none checked.
    For ``agent_chat_list`` alone, which leaves out what the asking agent may not read. The first page also has the ones
    that run or wait for an answer; a later page has them again."""

    live, page = live_chats(), {"asker": None, "owner": None, "instance_id": instance_id}
    raw, rows = _account_page(None, limit=limit, before=before, live=live, **page)
    if before is None:
        rows += _running_or_waiting(None, {row["session_id"] for row in rows}, live, **page)
    last = raw[limit - 1][1] if len(raw) > limit else None
    return rows, last and (last["used_at"], last["id"])


def newest_chat(reader, instance_id: str) -> str | None:
    """The agent's last used chat that *reader* may read. The operator naming no account reads every account's; an
    account its own; nobody none."""

    return _newest_chats(reader, 1, instance_id=instance_id).get(instance_id)


def chats_with(reader) -> dict[str, str]:
    """Every agent *reader* has a chat with, an archived one included: the last used one's id."""

    return _newest_chats(reader, _OWN_CHATS_MAX, include_archived=True)


def _newest_chats(reader, limit, **page) -> dict[str, str]:
    if not (reader.unbounded or reader.scope):
        return {}
    owner, found = None if reader.unbounded else reader.scope, {}
    with open_chat_stores(plain=True) as stores:
        pages = [(db, _history_page(db, owner=owner, limit=limit, columns=_OWNER_COLUMNS, **page))
                 for _, db in stores if db is not None]
    for _, row in _merged_pages(pages, limit):
        if (holder := chat_holder(row)) is not None:
            found.setdefault(holder, row["id"])
    return found


def _running_or_waiting(install_id, shown, live, **page):
    """The rows of the asker's chats with a turn in flight or a question waiting that the first page is too short for,
    the last used first; a later page has them again. The same reader and filters as the page's own rows."""

    # MUTATION: answer none and test_an_old_chat_that_runs_or_waits_is_on_the_first_page misses it.
    left = sorted(live.roots - shown)
    return _account_page(install_id, limit=_LIVE_ROWS_MAX, session_ids=left, live=live, **page)[1] if left else []


def read_persona_chat(session_id: str, *, client_scope: str | None = None) -> dict[str, Any] | None:
    """One chat by its id alone: its lean list row (``chat_list.chat_list_row``) plus the ``persona_id``,
    ``workspace_id`` and owning account (``client_scope``) it belongs to
    (row ``RT-PKG-ETERNIA-FINDS-A-CHATS-AGENT-FROM-ITS-CHAT-ID-ALONE``).

    ``None`` when no agent's chat has that id, or when *client_scope* (the account a paired device acts as) may not
    open it under the one owner rule: both answer alike, so a device learns nothing of another account's chats.
    ``workspace_id`` is the holding agent's placement, a retired holder's from the archive. ``profile`` names the store
    the chat is in, so a chat whose agent is gone can still be changed there; ``has_files`` says whether its own folder
    holds anything, for the question before it is deleted (``chat_files``)."""
    from agent_runtime.chat_turn import has_chat_files

    try:
        with open_chat(session_id) as (chat, db):
            chat.require_owner(client_scope)
            if not chat.is_root or chat.instance_id is None:
                return None
            rows = _projected([(db, dict(chat.row))], _live_instances(), None, asker=client_scope)
            if not rows:
                return None
            row, = rows
            home = chat.scope.head_home
    # MUTATION: skip ``require_owner`` and test_a_chat_is_found_by_its_id_alone's other-account read answers its row.
    except ConversationOwnerError as exc:
        if exc.reason == "membership_unavailable":  # asked again, it may be there
            raise
        return None
    except ChatNotFound as exc:
        if exc.reason == "session_not_found":
            return None
        raise InstanceHistoryRefused(exc.reason) from exc
    # The account that owns it, as the full list row says it: absent when none is recorded, never the asker's.
    # MUTATION: name *client_scope* and test_a_chat_is_found_by_its_id_alone's untagged chat has account B for owner.
    owner = {"client_scope": row["client_scope"]} if "client_scope" in row else {}
    return {**chat_list_row(row), **owner, "persona_id": row["persona_id"], "workspace_id": row["workspace_id"],
            "profile": profile_at(home), "has_files": has_chat_files(session_id)}


def _account_page(install_id, *, asker, limit, persona_id=None, live=None, **page):
    """``(raw, rows)``: every store's page merged (``limit + 1`` pairs) and the first ``limit`` projected.

    The one read behind the account list and :func:`read_account_chat_row`, so a create's row is the
    list's row by construction.
    """

    with one_reading(), open_chat_stores(plain=True) as stores:
        # The chat head's store is every account's older chats: a page without it would read as complete.
        if stores and stores[-1][1] is None:
            raise InstanceHistoryRefused("session_db_unavailable")
        instances = _live_instances()
        persona = None if persona_id is None else (persona_id, sorted(
            instance.id for instance in instances.values() if instance.persona_id == persona_id))
        # Every store paged with the same keyset, merged by that key. The chat head's is read first: a chat on its way
        # to its agent's own store is copied there before it leaves the head, so it is in one page or in both.
        # MUTATION: read the head last and test_a_chat_that_moves_while_the_list_is_read_stays_on_it misses chats.
        pages = [(db, _history_page(db, asker=asker, persona=persona, limit=limit, **page))
                 for _, db in reversed(stores) if db is not None]
        raw = _merged_pages(reversed(pages), limit)
        return raw, _projected(raw[:limit], instances, install_id, asker=asker, live=live)


def _live_instances():
    scan = PersonaInstanceStore().scan_all()
    if scan.unreadable:
        raise InstanceHistoryRefused("instance_roster_unreadable")
    return {instance.id: instance for instance in scan.instances}


def _projected(pairs, instances, install_id, *, asker, live=None):
    # The chat list's own read of the open clarify tickets, once per page: a chat waiting on
    # your answer carries its question's token, else None (never the question).
    live = live or (live_chats() if pairs else None)
    permissions, retired = ChatToolPermissionStore(), chat_heads.RetiredHolders()
    sources = {id(source): source for source, _ in pairs}
    facts = {key: chat_facts(source, [item["id"] for held, item in pairs if held is source])
             for key, source in sources.items()}
    rows = []
    for source, item in pairs:
        try:
            rows.append(_project_instance_history(source, item, instances, install_id, asker=asker,
                                                  facts=facts[id(source)], retired=retired, live=live,
                                                  permissions=permissions))
        # MUTATION: raise and test_a_chat_whose_record_does_not_read_leaves_the_others_listed loses the whole page.
        except (ConversationOwnerError, TypeError, ValueError, AttributeError):  # nobody can be shown to own it
            logger.warning("chat %s is left out of the list: its record does not read", item.get("id"), exc_info=True)
    return rows


def _merged_pages(pages, limit):
    """``(source, row)`` pairs from every store's page, the last used first, first copy of an id wins.

    Each page is already ``used_at DESC, id DESC`` before the same cursor, so
    the merged first ``limit + 1`` is the page one store would have answered.
    """

    seen, merged = set(), []
    for source, rows in pages:
        for row in rows:
            if row["id"] not in seen:
                seen.add(row["id"])
                merged.append((source, row))
    merged.sort(key=lambda pair: (pair[1]["used_at"], pair[1]["id"]), reverse=True)
    return merged[:limit + 1]


def _openable(raw, asker):
    """Whether the asking client may open this conversation: the open path's own check, unchanged.

    ``asker`` is the request's ``client_scope`` even on an ``all_accounts`` page, so a row
    another account owns says ``False`` (an untagged one ``True``) before the client offers an Open
    the runtime would refuse (RT-HISTORY-ROWS-SAY-WHETHER-THIS-CLIENT-MAY-OPEN-THEM).
    """

    try:
        require_session_owner(raw, asker)
    except ConversationOwnerError:
        return False
    return True


def _project_instance_history(db, raw, instances, install_id, *, asker, facts, retired=None, live, permissions):
    config = _model_config(raw["model_config"])
    instance_id = config.get("persona_instance_id") or chat_session_owner_instance_id(raw["id"])
    instance = instances.get(instance_id)
    # A holder that was retired through the first-class verb leaves its chat its AGENT's saved
    # chat (owner RULED 2026-11-21: "chat history is still a thing"): the row says so, so a client
    # opens it with ``open_chat``'s ``move: true`` onto an instance of that same agent (row
    # RT-FU-A-RETIRED-HOLDERS-CHAT-SAYS-SO-IN-THE-CHAT-DIRECTORY). The archive names the agent.
    archived = None if instance is not None else (retired or chat_heads.RetiredHolders()).row(instance_id)
    persona_id = config.get("persona_id") or (
        instance.persona_id if instance else archived.persona_id if archived else "unknown")
    row = chat_history_row(raw, persona_id=persona_id, instance_id=instance_id,
                       session_id=raw["id"], session_db=db, facts=facts)
    # MUTATION: leave ``bare`` out of the row and test_an_old_chat_on_a_bare_name's chat cannot be opened from the list.
    bare = instance is None and archived is None and PersonaInstanceStore.hidden_copy_agent(instance_id) == persona_id
    # A retired holder's row keeps the workspace and name its instance had, from the archive: a
    # client then lists it where the chat lived and under its name (read live 2026-11-22: with no
    # workspace a "This workspace" list hid it and showed a stale copy that could not open).
    # MUTATION: answer None for a retired holder here and
    # test_a_retired_holders_chat_says_so_in_the_directory reddens.
    holder = instance or archived
    row.update(install_id=install_id, persona_instance_id=instance_id,
               # An agent's bare name was never in a workspace: its chat goes on in the Default one (``current_chat``).
               workspace_id=effective_workspace_id(holder, active_workspace_id=None) if holder else
               DEFAULT_WORKSPACE_ID if bare else None,
               # MUTATION: answer None for a bare name and test_an_old_chat_on_a_bare_name's chat has no agent's name.
               display_name=(holder or AgentStore().get(persona_id)).display_name if holder or bare else None,
               available=instance is not None and instance.persona_id == persona_id,
               # MUTATION: answer False here and test_a_retired_holders_chat_says_so_in_the_directory reddens.
               holder_retired=bare or archived is not None and archived.persona_id == persona_id,
               openable=_openable(raw, asker),
               clarify_token=live.waiting.get(raw["id"]),
               # The chat's effective permission mode, the one resolution ``runtime.persona.permission.*`` reads.
               # MUTATION: stamp None here and test_a_chats_permission_change_tells_its_owner_and_moves_its_row reddens.
               permission_mode=permission_options_for_subject(
                   persona_id, session_id=raw["id"], store=permissions).permission_mode)
    live.mark_running(row)
    return row


def _requested_search(value):
    """The ``query`` text, lowered the way ``list_sessions_rich(search_query=)`` lowers it; None unasked."""

    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > _QUERY_MAX_CHARS:
        raise InstanceHistoryRefused("invalid_history_query")
    return value.strip().lower()


def _requested_persona(value):
    """The persona filter, canonical the way ``ensure_persona_chat_session`` stamps it."""

    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > _INSTANCE_ID_LIMIT:
        raise InstanceHistoryRefused("invalid_history_query")
    try:
        canonical = normalize_persona_or_template_id(value)
    except Exception as exc:
        raise InstanceHistoryRefused("invalid_history_query") from exc
    if not canonical:
        raise InstanceHistoryRefused("invalid_history_query")
    return canonical


def _history_position(value, scope):
    if value is None:
        return None
    try:
        if not isinstance(value, str) or len(value) > 1024:
            raise ValueError()
        row = json.loads(value)
        width = len(scope)
        if (not isinstance(row, list) or len(row) != width + 2 or tuple(row[:width]) != scope
                or type(row[width]) not in (int, float) or not math.isfinite(row[width])
                or not isinstance(row[width + 1], str) or not row[width + 1]):
            raise ValueError()
        return row[width], row[width + 1]
    except (ValueError, TypeError) as exc:
        raise InstanceHistoryRefused("invalid_history_cursor") from exc


def _history_page(db, *, owner, asker=None, instance_id=None, persona=None, before=None, limit,
                  include_archived=False, archived_only=False, search=None, session_ids=None, columns="s.*"):
    # SessionDB has no metadata predicate on list_sessions_rich. Use its pooled
    # read boundary; owner, instance AND persona filtering must precede the page
    # bound, not follow it. Both predicates mirror _project_instance_history: the
    # instance is the model_config's persona_instance_id, else the owner minted
    # into the id; the persona is the model_config's persona_id, else the persona
    # of that instance in the roster (``persona`` = (id, roster instance ids)).
    clauses = [agent_chat_sql("s"), "hidden=0", "(model_config IS NULL OR json_valid(model_config))",
               "COALESCE(json_extract(model_config,'$.mission_chat_root_id'),id)=id"]
    args = []
    if archived_only:
        clauses.append(_USER_ARCHIVED_SQL)
    elif not include_archived:
        # A chat a person archived (``runtime.persona.chat.archive``, RT-A-PERSONA-CHAT-CAN-BE-ARCHIVED-
        # FROM-ETERNIA) leaves the default page; the idle sweep's own archive (``auto_archived``) does not.
        clauses.append("NOT " + _USER_ARCHIVED_SQL)
    if owner is not None or asker is not None:
        clauses.append("json_type(model_config,'$.peer_install_id') IS NULL")
    if owner is not None:
        clauses.append("json_extract(model_config,'$.client_scope')=?")
        args.append(owner)
    elif asker is not None:
        # all_accounts can show other ordinary chats as closed rows. Episodes are private.
        clauses.append("(json_type(model_config,'$.lens_monitor_id') IS NULL "
                       "OR json_extract(model_config,'$.client_scope')=?)")
        args.append(asker)
    if session_ids is not None:
        clauses.append("id IN (SELECT value FROM json_each(?))")
        args.append(json.dumps(session_ids))
    if instance_id is not None:
        clause, values = instance_session_clause(instance_id)
        clauses.append(clause)
        args.extend(values)
    if persona is not None:
        persona_id, roster = persona
        fallback = [instance_session_clause(member) for member in roster]
        unstamped = ("(COALESCE(json_extract(model_config,'$.persona_id'),'')='' AND ("
                     + " OR ".join(clause for clause, _ in fallback) + "))") if fallback else None
        clauses.append("(json_extract(model_config,'$.persona_id')=?"
                       + (" OR " + unstamped if unstamped else "") + ")")
        args.append(persona_id)
        for _, values in fallback:
            args.extend(values)
    # ``used_at``: when the chat was last talked in, over the parts its compressions rotated it into (upstream's chain:
    # a child of a session that ended for compression, no branch, no helper), or when it was made. Neither opening a
    # chat nor leaving it moves it. The row says the same time (``history_rows.chat_facts``).
    # MUTATION: read ``s.started_at`` alone and test_a_chat_used_today_is_on_the_first_page_however_old loses it.
    cte = (f"WITH RECURSIVE listed AS (SELECT s.id FROM sessions s WHERE {' AND '.join(clauses)}), "
           "chain(root_id, cur_id) AS (SELECT id, id FROM listed "
           "UNION ALL SELECT c.root_id, child.id FROM chain c JOIN sessions parent ON parent.id=c.cur_id "
           "JOIN sessions child ON child.parent_session_id=c.cur_id WHERE parent.end_reason='compression' "
           "AND NOT EXISTS (SELECT 1 FROM json_each(CASE WHEN json_valid(child.model_config) THEN child.model_config "
           "ELSE '{}' END) WHERE key IN ('_branched_from','_delegate_from','_reset_from') AND value IS NOT NULL)), "
           f"used AS (SELECT root_id, MAX({session_last_message_sql('cur_id')}) AS said_at FROM chain "
           "GROUP BY root_id), "
           f"page AS (SELECT {columns}, COALESCE(said_at, s.started_at, 0) AS used_at "
           "FROM used JOIN sessions s ON s.id=root_id")
    if search:
        # Upstream's stored ``session.list`` ``query`` rule, its own predicate: a chat matches when its
        # title or id, or those of any session its compressions rotated it into, contain the text (also
        # punctuation-stripped).
        # MUTATION: drop this filter and test_a_search_finds_a_chat_on_a_page_never_loaded reddens.
        where, found = session_chain_search_where("", "", search)
        cte, args = f"{cte} {where}", [*args, *found]
    where = ""
    if before is not None:
        where, args = "WHERE (used_at,id)<(?,?) ", [*args, *before]
    rows = [dict(row) for row in session_db_read_all(
        db, f"{cte}) SELECT * FROM page {where}ORDER BY used_at DESC,id DESC LIMIT ?", [*args, limit + 1])]
    mark_lens_episodes(db, rows)  # an old owner-less Lens Episode reads operator-only (_openable)
    return rows
