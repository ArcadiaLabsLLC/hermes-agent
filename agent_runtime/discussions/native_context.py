"""Host-selected runtime and Mission Control participant resolution."""
from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from agent_runtime.install_roots import resolve_runtime, runtime_resolution_scope
from agent_runtime.vocabulary import NotFound
from hermes_constants import set_hermes_home_override, reset_hermes_home_override
from agent_runtime.install_roots import record_hermes_head_home_if_unset, reset_hermes_head_home, get_hermes_head_home
from .definitions import ParticipantRef
from .run_values import DiscussionError
from .app_functions import DiscussionAppFunctions

__layer__ = "lanes"  # runs a member's turn through the chat-turn door (a lane)


def owner_reader(owner, own):
    """The workspace rule's reader for a discussion's records: the account that owns them, never the operator. A
    discussion sits in a workspace (read intent; run intent to place or run it) and is its owner's, not the
    workspace's own content. *own* is the asking request's proof that this is the namespace's own account
    (``AccessReader.own``)."""
    from agent_runtime.workspace_access import AccessReader
    return AccessReader(owner, False, own)


def run_reader(owner):
    """:func:`owner_reader` for work an admitted run does later (a turn, an invitation), with no caller left to prove
    anything: its owner is the namespace's own account while the devices introduced here still name that account. Never
    a request's reader: a device paired with a typed code may state the same account unproven."""
    from agent_runtime.devices import namespace_account
    return owner_reader(owner, bool(owner) and namespace_account() == owner)


def _placement_visible(instance, workspace, visible):
    from agent_runtime.agents import effective_workspace_id
    return effective_workspace_id(instance, active_workspace_id=workspace) in visible


class NativeContext:
    """Captured by the socket-owning serve, never from client parameters."""
    def __init__(self, root: Path, home: Path, install_id: str,
                 *, invoke: Callable[[Any], int] | None = None) -> None:
        self.root, self.home, self.install_id = root.resolve(), home.resolve(), install_id
        self.resolution = resolve_runtime({"HERMES_AGENT_RUNTIME_ROOT": str(self.root), "HERMES_HOME": str(self.home)})
        self.invoke = invoke or _invoke_native
        self.launcher = DiscussionAppFunctions()

    @contextmanager
    def scope(self) -> Iterator[None]:
        home_token = set_hermes_home_override(self.home)
        head_token = record_hermes_head_home_if_unset(self.home)
        try:
            if get_hermes_head_home().resolve() != self.home:
                raise DiscussionError("runtime_home_mismatch")
            with runtime_resolution_scope(self.resolution):
                yield
        finally:
            reset_hermes_head_home(head_token)
            reset_hermes_home_override(home_token)

    def authorized_workspaces(self, reader, *, intent=None, workspace_id=None):
        """The workspaces *reader* may read, or run in (*intent* ``Intent.RUN``), by THE rule (``workspace_access.access``)."""
        from agent_runtime.workspace_access import Intent, WorkspaceAccessUnknown, account_workspaces
        with self.scope():
            try:
                rows = account_workspaces(reader, intent=intent or Intent.READ, workspace_id=workspace_id)
            except WorkspaceAccessUnknown as exc:
                # The rule could not check membership: never read as "not yours" (owner ruling 2026-12-18).
                raise DiscussionError("membership_unavailable") from exc
            if len(rows) > 10000:
                raise DiscussionError("workspace_catalog_limit")
            return rows

    def agent_writable(self, reader, workspace_id):
        """Whether *reader* may change an agent placed in *workspace_id* (``None``: nowhere): THE rule, write intent."""
        from agent_runtime.workspace_access import Access, AccessCheck, Intent
        with self.scope():
            answer = AccessCheck(reader, intent=Intent.WRITE).placed(workspace_id)
        if answer is Access.UNKNOWN:
            raise DiscussionError("membership_unavailable")
        return answer is Access.ALLOWED

    def workspace_current(self, reviewed, *, write):
        with self.scope():
            return reviewed.current(write=write)

    def workspace(self, workspace_id: str):
        from agent_runtime.store import WorkspaceStore
        with self.scope():
            try:
                workspace = WorkspaceStore().get(workspace_id)
            except (KeyError, FileNotFoundError, NotFound) as exc:
                raise DiscussionError("workspace_not_found") from exc
            if workspace.archived:
                raise DiscussionError("workspace_archived")
            return workspace

    def resolve(self, ref: ParticipantRef, workspace_id: str, *,
                require_placement: bool = True, require_ready: bool = True,
                visible=None) -> dict[str, Any]:
        """One member's live binding at admission or execution."""
        from agent_runtime.agents import PersonaInstanceStore
        if ref.install_id != self.install_id:
            raise DiscussionError("remote_members_not_supported")
        with self.scope():
            self.workspace(workspace_id)
            store = PersonaInstanceStore()
            try:
                instance = store.get(ref.instance_id)
            except (KeyError, FileNotFoundError, NotFound) as exc:
                raise DiscussionError("instance_not_found", instance_id=ref.instance_id) from exc
            if visible is not None and not _placement_visible(instance, workspace_id, visible):
                raise DiscussionError("scope_denied")
            return self._resolve_binding(store, instance, ref, workspace_id, self._personas(),
                                         require_placement=require_placement, require_ready=require_ready)

    @staticmethod
    def _resolve_binding(store, instance, ref, workspace_id, personas, *, require_placement, require_ready):
        from agent_runtime.install_roots import resolve_persona_profile
        from agent_runtime.install_roots import active_profile_name
        from agent_runtime.agents import effective_workspace_id
        from agent_runtime.agents import is_runtime_persona

        if instance.id != ref.instance_id:
            raise DiscussionError("instance_not_found", field="instance_id")
        if require_placement and effective_workspace_id(instance, active_workspace_id=workspace_id) != workspace_id:
            raise DiscussionError("foreign_workspace", field="instance_id")
        if store.retired_instance_archive_path(ref.instance_id, persona_id=instance.persona_id) is not None:
            raise DiscussionError("instance_retired", instance_id=ref.instance_id)
        persona = personas.get(instance.persona_id)
        if persona is None or not is_runtime_persona(persona):
            raise DiscussionError("persona_not_found", instance_id=ref.instance_id)
        binding = resolve_persona_profile(persona)
        if require_ready and binding.readiness != "ready":
            raise DiscussionError("profile_unavailable", field="instance_id")
        return {**ref.to_dict(), "profile_ready": binding.readiness == "ready", "persona_id": instance.persona_id,
                "profile": binding.hermes_profile or active_profile_name(),
                "display_name": instance.display_name}

    def member_home(self, member: Mapping[str, Any]) -> Path:
        """The profile home the member's turns run in."""
        from agent_runtime.install_roots import resolve_persona_profile
        with self.scope():
            persona = self._personas().get(member["persona_id"])
            home = resolve_persona_profile(persona).profile_home if persona is not None else None
        if home is None:
            raise DiscussionError("profile_unavailable", instance_id=member["instance_id"])
        return home

    def room_resolver(self, reader):
        visible = {k: w for k, w in self.authorized_workspaces(reader).items() if not w.archived}

        def resolve(ref, workspace_id):
            return self.resolve_room(ref, workspace_id, visible=visible)
        return resolve

    def resolve_room(self, ref: ParticipantRef, workspace_id: str, *, visible=None) -> dict[str, Any]:
        """Explicit room membership does not move an agent or require its profile online."""
        return self.resolve(ref, workspace_id, require_placement=False, require_ready=False, visible=visible)

    def resolve_member(self, run: Mapping[str, Any], member: Mapping[str, Any]) -> dict[str, Any]:
        return self.resolve(ParticipantRef(member["install_id"], member["instance_id"]),
                            run["workspace_id"], require_placement=run["table_id"] is not None)

    @staticmethod
    def _personas() -> dict[str, Any]:
        from agent_runtime.runtime_config import load_agent_runtime_config
        from agent_runtime.agents import ensure_persisted_personas

        return {p.id: p for p in ensure_persisted_personas(load_agent_runtime_config())}

    def roster(self, workspace_id: str, *, purpose: str, claimed: set[tuple[str, str]], visible) -> list[dict[str, Any]]:
        """Joining an independent room neither moves an agent nor reserves a table seat."""
        from agent_runtime.agents import PersonaInstanceStore
        with self.scope():
            self.workspace(workspace_id)
            store = PersonaInstanceStore()
            personas = self._personas()
            scan = store.scan_all()
            if scan.unreadable:
                raise DiscussionError("roster_unreadable", count=scan.unreadable)
            if len(scan.instances) > 1024:
                raise DiscussionError("roster_limit", count=len(scan.instances))
            table = purpose == "table"
            result = []
            for instance in scan.instances:
                if not _placement_visible(instance, workspace_id, visible):
                    continue
                ref = ParticipantRef(self.install_id, instance.id)
                try:
                    row = self._resolve_binding(store, instance, ref, workspace_id, personas,
                                                require_placement=table, require_ready=table)
                    reason = "instance_busy" if table and (ref.install_id, ref.instance_id) in claimed else None
                except DiscussionError as exc:
                    if exc.reason in {"foreign_workspace", "instance_retired", "instance_not_found"}:
                        continue
                    reason = exc.reason
                    row = {**ref.to_dict(), "display_name": instance.display_name,
                           "persona_id": instance.persona_id,
                           "profile": getattr(personas.get(instance.persona_id), "hermes_profile", None),
                           "profile_ready": False}
                result.append(dict(row, available=reason is None, reason=reason, seat=None, role=None))
            return result

    def ensure_session(self, run: Mapping[str, Any], member: Mapping[str, Any]) -> None:
        """Write the member's room session where its turn reads it.

        The chat-turn guard (``chat_turn_message``: ``unknown_chat_session``) opens
        the store ``resolve_conversation_chat_scope`` names — the member's OWN
        profile home for a ``per_profile`` record, which every agent
        ``runtime.agent.create`` places has. Writing into the head home's
        ``state.db`` here left every such member's turn refused
        (RT-GROUP-CHAT-OF-AGENTS-WITH-THEIR-OWN-PROFILE-REFUSES-EVERY-TURN), so the
        same resolution picks the store; a process record keeps the head home. The
        writer is this call's own (never a request owner's lease), so it closes here.
        """
        from agent_runtime.chats import ChatHeadSource, ChatSessionScope
        from agent_runtime.chats import resolve_conversation_chat_scope
        from agent_runtime.chats import SessionDbAccess, open_chat_session_db
        from agent_runtime.upstream_doors import session_store
        from agent_runtime.chats import ensure_persona_chat_session
        with self.scope():
            chat = resolve_conversation_chat_scope(session_id=member["session_id"],
                                                   persona_instance_id=member["instance_id"],
                                                   persona_id=member["persona_id"])
            if not chat.per_profile:
                chat = ChatSessionScope(self.home, ChatHeadSource.RELAY_CONTEXT)
            db = open_chat_session_db(chat, access=SessionDbAccess.WRITE)
            if db is None:
                raise DiscussionError("profile_unavailable", instance_id=member["instance_id"])
            try:
                existing = session_record_row(db, member["session_id"])
                if existing is not None:
                    import json
                    config = existing.get("model_config") or {}
                    if isinstance(config, str):
                        config = json.loads(config)
                    if (config.get("persona_instance_id"), config.get("persona_id")) != (member["instance_id"], member["persona_id"]):
                        raise DiscussionError("session_owner_conflict")
                ensure_persona_chat_session(session_db=db, session_id=member["session_id"],
                    persona_id=member["persona_id"], title=f"Discussion {run['run_id'][-8:]} · {member['handle']}",
                    required=True, client_scope=run["owner_scope"])
                session_store(db).sessions.set_hidden(member["session_id"], True)
            finally:
                db.close()

    def journal(self, session_id: str, native_id: str) -> dict[str, Any] | None:
        from agent_runtime.chat_turn import mission_chat_turn_record
        with self.scope():
            return mission_chat_turn_record(session_id=session_id, client_message_id=native_id)


def _invoke_native(args: Any) -> int:
    """One turn through the mission-chat door (ruling Q10) — never the CLI
    namespace. The door installs its own sink, so the last payload is handed
    on to the worker's."""
    from agent_runtime.chat_turn import TurnRequest, run_mission_chat_turn
    sink = args.payload_sink
    # The discussion worker runs its turns under no serve request.
    code, payload = run_mission_chat_turn(args, request=TurnRequest.unserved())
    if payload is not None:
        sink(payload)
    return code
