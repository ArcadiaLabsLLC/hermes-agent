from __future__ import annotations

from pathlib import Path
from typing import overload

from .namespace import assert_namespace_isolation
from agent_runtime.install_roots.runtime_resolution import assert_probe_isolation, resolve_runtime

__layer__ = "models"


def store_root() -> Path:
    resolution = resolve_runtime()
    # Probe-isolation gate: a no-op unless HERMES_REQUIRE_ISOLATED_ROOT is set, in which
    # case a run that would resolve the live/default root fails fast before any store I/O.
    assert_probe_isolation(resolution)
    # Namespace gate (RT-NAMESPACE-ROOT): a no-op unless HERMES_NAMESPACE names a namespace, in which
    # case a store/home outside that namespace (the base root, another namespace) fails fast.
    assert_namespace_isolation(resolution)
    return resolution.store_root


def runs_dir() -> Path:
    return store_root() / "runs"


def persona_instances_dir() -> Path:
    return store_root() / "persona_instances"


def persona_instances_archive_dir() -> Path:
    return store_root() / "persona_instances_archive"


def persona_instance_aliases_path() -> Path:
    """Durable legacy-id -> canonical-id registry written by the reconciler.

    Emitted as ``identity_map`` on the snapshot/stream so consumers can
    collapse rows persisted under retired id schemes without heuristics.
    """
    return store_root() / "persona_instance_aliases.json"


def persona_chat_moves_path() -> Path:
    """Saved chats moved to another instance of their agent: session id -> holding instance.

    Written only by ``persona_assignments.chat_moves.record_chat_move``.
    """
    return store_root() / "persona_chat_moves.json"


def persona_chat_mint_receipts_dir() -> Path:
    """Durable idempotency receipts for server-minted persona chat roots."""
    return store_root() / "persona_chat_mint_receipts"


def persona_chat_mint_receipt_path(key_digest: str) -> Path:
    return persona_chat_mint_receipts_dir() / f"{safe_path_token(key_digest)}.json"


def agent_create_reservations_dir() -> Path:
    """Recorded-progress receipts for ``runtime.agent.create``.

    A sibling of ``persona_chat_mint_receipts`` rather than a directory inside
    it: the two ledgers answer different questions (one write vs. a two-store
    sequence) and share no reader, and nesting them would make a sweep of one
    silently sweep the other.
    """
    return store_root() / "agent_create_reservations"


def agent_create_reservation_path(key_digest: str) -> Path:
    return agent_create_reservations_dir() / f"{safe_path_token(key_digest)}.json"


def chat_turn_reservations_dir() -> Path:
    """ACCEPT receipts for ``runtime.chat.message`` / ``runtime.chat.steer``.

    A sibling of ``agent_create_reservations`` for its reason and NOT for the
    obvious one: these receipts do not record a turn's progress. The mission
    chat turn journal already owns that, keyed on the same ``client_message_id``
    these receipts key on (see ``chat_turn_reservations`` module docstring), and
    a second progress ledger over one fact is the duplicate-authority shape this
    lane keeps retiring. What lives here is strictly the SPAWN decision — "this
    runtime already handed this id to a worker" — which the journal provably
    cannot answer because the journal's first write happens inside the chat-root
    lease, after the worker is already running.
    """
    return store_root() / CHAT_TURN_RESERVATIONS_DIRNAME


def chat_turn_reservation_path(key_digest: str) -> Path:
    return chat_turn_reservations_dir() / f"{safe_path_token(key_digest)}.json"


def chat_turn_settles_dir() -> Path:
    """Settle-push records: one per settled chat turn, until the launcher acks it.

    Not a turn-outcome authority (the journal is): a delivery outbox for the
    serve's ``turn_settled`` push (``chat_turn_settles``).
    """
    return store_root() / CHAT_TURN_SETTLES_DIRNAME


def chat_turn_settle_path(settle_id: str) -> Path:
    return chat_turn_settles_dir() / f"{safe_path_token(settle_id)}.json"


def chat_root_send_queue_dir() -> Path:
    """Operator sends accepted while their chat root was busy, waiting to run.

    One sub-directory per chat root, one JSON entry per ``client_message_id``
    (``chat_root_send_queue``). Not a turn-outcome authority (the journal is):
    the entry is deleted once its turn has run and its settle is recorded.
    """
    return store_root() / "chat_root_send_queue"


def chat_goal_bindings_dir() -> Path:
    """Which Work run owns a chat root's goal (``chat_goal.GoalBinding``), one JSON file per root.

    The goal itself lives in upstream's SessionDB (``hermes_cli.goals.save_goal``); this records only
    the run it belongs to, so the after-turn hook can continue or settle it after a restart.
    """
    return store_root() / "chat_goal_bindings"


def chat_goal_binding_path(root_session_id: str) -> Path:
    return chat_goal_bindings_dir() / f"{safe_path_token(root_session_id)}.json"


def chat_goal_parks_dir() -> Path:
    """The chat goals no Work run owns that the judge parked on ``wait`` (``chat_goal.ChatGoalPark``).

    One JSON file per root: the settled turn's arguments the serve's waker forges the continuation from.
    """
    return store_root() / "chat_goal_parks"


def chat_goal_park_path(root_session_id: str) -> Path:
    return chat_goal_parks_dir() / f"{safe_path_token(root_session_id)}.json"


#: Parent of every chat's scratch folder (naming-map ruling 5,
#: ``docs/agent-runtime-harness/archive/chat-folder-in-namespace-2026-10-26.md`` §2.1).
CHAT_FOLDERS_DIRNAME = "chat_folders"

#: Owner segment for a native route no persona instance has adopted yet
#: (``chat_folders/profile-<profile>/<route_id>``).
NATIVE_ROUTE_CHAT_FOLDER_PREFIX = "profile-"


def chat_folder(instance_id: str, session_id: str, *, root: Path | None = None) -> Path:
    """``<store_root>/chat_folders/<persona_instance_id>/<chat_session_id>`` — a path, never created here.

    ``root`` is a store root the caller already holds (the conversation service's); ``None`` resolves it.
    A native route with no persona instance passes ``native_route_chat_folder_owner(profile)`` as the owner.
    """

    base = store_root() if root is None else Path(root)
    return base / CHAT_FOLDERS_DIRNAME / safe_path_token(instance_id) / safe_path_token(session_id)


def native_route_chat_folder_owner(profile: str) -> str:
    return NATIVE_ROUTE_CHAT_FOLDER_PREFIX + safe_path_token(profile)


def workspaces_dir() -> Path:
    return store_root() / "workspaces"


def realms_dir() -> Path:
    return store_root() / "realms"


def boards_root() -> Path:
    return store_root() / "boards"


def board_dir(board_id: str) -> Path:
    return boards_root() / safe_path_token(board_id)


def board_def_path(board_id: str) -> Path:
    return board_dir(board_id) / "board.json"


def board_realm_held_path(board_id: str) -> Path:
    # which ``archived_card_ids`` the REALM put here, not this machine's own
    # deletes (``agent_runtime.realm_held``); never published (publish walks
    # ``board.json`` and ``cards/``)
    return board_dir(board_id) / "realm_archived.json"


def board_cards_dir(board_id: str) -> Path:
    return board_dir(board_id) / "cards"


def board_card_path(board_id: str, card_id: str) -> Path:
    return board_cards_dir(board_id) / f"{safe_path_token(card_id)}.json"


def board_archive_dir(board_id: str) -> Path:
    # archive-never-delete; NOT published to realms
    return board_dir(board_id) / "archive"


def board_archived_card_path(board_id: str, card_id: str) -> Path:
    return board_archive_dir(board_id) / f"{safe_path_token(card_id)}.json"


def board_conflicts_dir(board_id: str) -> Path:
    # per-card sync conflict sidecars; NOT published to realms
    return board_dir(board_id) / "conflicts"


def board_conflict_path(board_id: str, card_id: str) -> Path:
    return board_conflicts_dir(board_id) / f"{safe_path_token(card_id)}.json"


def board_idempotency_dir(board_id: str) -> Path:
    return board_dir(board_id) / "idempotency"


def board_idempotency_path(board_id: str, key: str) -> Path:
    return board_idempotency_dir(board_id) / f"{safe_path_token(key)}.json"


#: The realm-sync tree's top-level directory name, under the store root.
#:
#: Promoted out of the four baseline helpers' bodies (and
#: ``realm_sync._sync_repo_path``'s) for the reason
#: :data:`DELETED_ARCHIVE_DIRNAME` and :data:`OFFICE_ARCHIVE_DIRNAME` were, and
#: under the same rule: the read-model cache's fingerprint now keys a NESTED
#: exclusion on this name (``core_cache._EXCLUDED_NESTED_STORE_NAMES`` — skip an
#: entry literally called ``.git`` anywhere below it), so a second module's
#: correctness depends on agreeing with this one, and a name in that position is
#: IMPORTED there rather than re-typed.
#:
#: **TWO DIFFERENT KEYS LIVE UNDER IT, and confusing them inverts the argument.**
#: ``realm_sync._sync_repo_path`` keys a synced WORKTREE by the realm's SERVER
#: token; the four baseline helpers below key their sidecars by the REALM ID.
#: Both land as children of this one directory. That is why the cache's nested
#: exclusion keys on the literal child name ``.git`` and never on a realm or
#: server token: a token-keyed skip would be wrong in both directions, and
#: ``board_baseline.json`` / ``office_baseline.json`` ARE projection inputs
#: (``snapshot.py`` reads both) that must stay inside the fingerprint.
REALM_SYNC_DIRNAME = "realm_sync"


def realm_sync_root() -> Path:
    """The store root's realm-sync tree — worktrees and baseline sidecars alike."""

    return store_root() / REALM_SYNC_DIRNAME


#: Each realm's own sync clone lives at ``realm_sync/_clones/<realm>`` (RT-REALM-SYNC-ONE-CLONE-PER-REALM).
#: Not ``realm_sync/<realm>``: that is already the realm's baseline folder (the helpers below), and git
#: refuses to clone into a folder that holds files. The leading ``_`` is the namespace guarantee:
#: ``safe_path_token`` strips it, so no realm or server token can ever be named this.
REALM_SYNC_CLONES_DIRNAME = "_clones"
#: The ONE clone every server-less realm shared before clones were per realm (``realm_sync/local``); a
#: server's realms shared ``realm_sync/<server>``. Read only to carry an old install's work over.
REALM_SYNC_LEGACY_LOCAL_CLONE = "local"


def realm_sync_clone_dir(realm_id: str) -> Path:
    """The realm's own sync clone (one per realm, server realms and local realms alike)."""

    return realm_sync_root() / REALM_SYNC_CLONES_DIRNAME / safe_path_token(realm_id)


#: Each realm's PUBLISHING clone (``agent_runtime.realm_publishing``, RT-REALM-PUBLISHING-PUSHES-A-FOLDER): the
#: repository a realm publishes a site from, a second one beside its sync clone, so it never shares that clone's
#: history or working tree. ``_``-led like ``_clones`` for the same reason: no realm token can be named this.
REALM_PUBLISHING_CLONES_DIRNAME = "_publishing"


def realm_publishing_clone_dir(realm_id: str) -> Path:
    """The realm's own publishing clone (one per realm, never the realm id at the realm-sync root)."""

    return realm_sync_root() / REALM_PUBLISHING_CLONES_DIRNAME / safe_path_token(realm_id)


#: Git course checkouts (realm-course-subject-authoring plan §2): one clone per course per machine, never a
#: slot and never a realm. Named here so the core cache's exclusion list imports it — a course's tree and
#: its ``.git`` are no projection input, and a commit there must not cold the read model.
COURSES_DIRNAME = "courses"

#: The chat lane's ACCEPT receipts and settle-push outbox, and Work's
#: machine-local tree. Named so the core cache's exclusion sets import them
#: (RT-CORE-CACHE-INPUT-FAMILIES): the first two are rewritten on every turn and
#: read by no projection section; under the third only git's own ``.git``
#: bookkeeping is excluded.
CHAT_TURN_RESERVATIONS_DIRNAME = "chat_turn_reservations"
CHAT_TURN_SETTLES_DIRNAME = "chat_turn_settles"
WORK_DIRNAME = "work"
#: The chat lane's per-root lease files (``persona_chat_continuity.lease``) and live-turn steer
#: inboxes (``mission_chat_steer``): rewritten on every operator turn and read by no projection
#: section, so the core cache's exclusion set imports both (RT-CORE-CACHE-CONVERGENCE-CENSUS).
PERSONA_CHAT_LEASES_DIRNAME = "persona_chat_leases"
MISSION_CHAT_STEER_DIRNAME = "mission_chat_steer"


def course_dir(course_public_id: str) -> Path:
    return store_root() / COURSES_DIRNAME / safe_path_token(course_public_id)


def course_checkout_dir(course_public_id: str) -> Path:
    """``<store_root>/courses/<token>/repo`` — the course's clone at its default branch."""

    return course_dir(course_public_id) / "repo"


def course_worktrees_dir(course_public_id: str) -> Path:
    """Beside the clone: one worktree per authoring branch (``course_authoring.commit``)."""

    return course_dir(course_public_id) / "worktrees"


def board_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar; NEVER synced, NEVER published
    return realm_sync_root() / safe_path_token(realm_id) / "board_baseline.json"


def office_root() -> Path:
    return store_root() / "office"


def office_dir(workspace_id: str) -> Path:
    return office_root() / safe_path_token(workspace_id)


def office_surface_path(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "office.json"


def office_realm_held_path(workspace_id: str) -> Path:
    # which ``archived_actor_keys`` the REALM put here, not this machine's own
    # deletes; never published (publish walks ``office.json`` and ``actors/``)
    return office_dir(workspace_id) / "realm_archived.json"


def office_actors_dir(workspace_id: str) -> Path:
    return office_dir(workspace_id) / "actors"


def office_actor_path(workspace_id: str, actor_key: str) -> Path:
    from agent_runtime.office_models import actor_file_token  # filename authority (plan §4.3)

    return office_actors_dir(workspace_id) / f"{actor_file_token(actor_key)}.json"


def office_archive_dir(workspace_id: str) -> Path:
    # archive-never-delete; NOT published to realms
    return office_dir(workspace_id) / "archive"


def office_archived_actor_path(workspace_id: str, actor_key: str) -> Path:
    from agent_runtime.office_models import actor_file_token

    return office_archive_dir(workspace_id) / f"{actor_file_token(actor_key)}.json"


def office_conflicts_dir(workspace_id: str) -> Path:
    # per-actor sync conflict sidecars; NOT published to realms
    return office_dir(workspace_id) / "conflicts"


def office_conflict_path(workspace_id: str, actor_key: str) -> Path:
    from agent_runtime.office_models import actor_file_token

    return office_conflicts_dir(workspace_id) / f"{actor_file_token(actor_key)}.json"


#: The ORPHANED-SURFACE graveyard's top-level directory name.
#:
#: Promoted out of :func:`office_surface_archive_root`'s body for exactly the
#: reason :data:`DELETED_ARCHIVE_DIRNAME` was, and under the same rule: the
#: read-model cache's fingerprint denylist
#: (``core_cache._EXCLUDED_STORE_ENTRIES``) excludes this tree from the store-root
#: walk, so a second module's correctness now depends on agreeing with this one,
#: and a name in that position is IMPORTED there rather than re-typed.
#:
#: **Do not confuse it with :func:`office_archive_dir`**, whose name is one
#: underscore away and whose tree is a different thing entirely: that one is
#: ``office/<ws>/archive/``, per-workspace, holding archived ACTOR placements,
#: and it is READ by ``OfficeStore`` (``read_actor_dir`` on the actor-listing
#: seam, ``office_archived_actor_path`` on the archived-actor lookups). It is a
#: projection INPUT and stays inside the fingerprint. This constant names only the
#: store-root sibling below.
OFFICE_ARCHIVE_DIRNAME = "office_archive"


def office_surface_archive_root() -> Path:
    """Archive-never-delete for a whole ORPHANED office surface.

    A SIBLING of :func:`office_root`, not a child, and that is load-bearing:
    ``OfficeStore.list_workspaces()`` enumerates ``office_root()``'s children by
    the presence of ``office.json``, so an archive nested under it would still be
    projected and still raise its ``orphaned_office`` parity warning — i.e.
    archiving would clear nothing. NOT published to realms.
    """

    return store_root() / OFFICE_ARCHIVE_DIRNAME


def office_archived_surface_dir(workspace_id: str) -> Path:
    return office_surface_archive_root() / safe_path_token(workspace_id)


def office_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar; NEVER synced, NEVER published
    return realm_sync_root() / safe_path_token(realm_id) / "office_baseline.json"


def persona_config_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar; NEVER synced, NEVER published
    return realm_sync_root() / safe_path_token(realm_id) / "persona_config_baseline.json"


def persona_instance_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the replicated persona-INSTANCE family;
    # NEVER synced, NEVER published. Keyed off the REMOTE hash at mint time so a
    # fresh replica reads ZERO drift immediately — without that, the very next
    # `realm sync status` reports the replica as an unpublished local addition
    # and the revert lane offers to archive correct state.
    return realm_sync_root() / safe_path_token(realm_id) / "persona_instance_baseline.json"


def persona_instance_dropped_steering_path(realm_id: str) -> Path:
    # The heal ledger for steering edges phase two DROPPED because the parent
    # they named was absent; NEVER synced, NEVER published, beside the baseline
    # it is always read with. It exists because a dropped edge leaves the local
    # body differing from the remote body while the baseline holds the REMOTE
    # hash — so every later pull reads the row as local drift (``kept_local``)
    # and phase two never re-runs for it. The parent the edge named, plus the
    # remote hash it was dropped against, are the facts that tell that apart
    # from an operator's own re-steer, and nothing else on disk records them.
    return (
        realm_sync_root() / safe_path_token(realm_id) / "persona_instance_dropped_steering.json"
    )


#: The workspace LEVEL family's store directory name.
#:
#: A level is the ENVIRONMENT a workspace stands in — the launcher's own ruling
#: R7 ("a level is the ENVIRONMENT; agents and desks are CONTENTS placed on it,
#: stored separately; the two documents never merge"), which is why this is a
#: sibling of :func:`office_root` and never a file inside it.
LEVELS_DIRNAME = "levels"


def levels_root() -> Path:
    return store_root() / LEVELS_DIRNAME


def level_path(workspace_id: str) -> Path:
    """One workspace's level document, keyed by the workspace's path token.

    Keyed by the TOKEN and not by an id read out of the file, because hermes
    does not parse this document: the bytes are the launcher's ``SceneSerializer``
    output verbatim and hermes reads exactly two facts from them (it is JSON, it
    carries a ``version``). The office can key on an id inside ``office.json``
    because the office schema is hermes's; this one is not, so the ADDRESS has to
    live in the filename. The token is a pure function of the workspace id, so
    the publish's realm filter tokenizes the ids it holds rather than trying to
    recover an id from a name.
    """

    return levels_root() / f"{safe_path_token(workspace_id)}.json"


def level_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the workspace LEVEL family; NEVER synced,
    # NEVER published. Under the realm-sync root rather than beside the levels it
    # describes, for the same construction reason the canvas baseline below is:
    # the publish walk that ships ``store/levels/`` must not be able to pick it up.
    return realm_sync_root() / safe_path_token(realm_id) / "level_baseline.json"


def level_conflict_path(realm_id: str, workspace_token: str) -> Path:
    # Where a HELD level's remote bytes are parked. Two publishers, two
    # environments, one workspace has no natural three-way resolution at
    # whole-document granularity, so the pull holds — and a hold that leaves no
    # copy of what it refused to adopt makes the operator's only exit "pull again
    # and hope". Keyed by the same token the store file is.
    return (
        realm_sync_root()
        / safe_path_token(realm_id)
        / "level_conflicts"
        / f"{safe_path_token(workspace_token)}.json"
    )


#: The MAP CATALOGUE family's store directory name.
#:
#: Sibling of :data:`LEVELS_DIRNAME`, and the distinction is the whole point of
#: the family: ``store/levels/<workspace>.json`` answers "what environment is
#: THIS workspace standing in", while ``store/maps/<map>.json`` answers "what
#: named scenes does this realm know about at all". A workspace's level is a
#: COPY of a catalogue map's document and stays one — the launcher resolves the
#: caption's display name from the sidecar's ``SavedMapId`` against the
#: catalogue, which is precisely the resolution that answered ``unnamed`` on a
#: second machine while the catalogue was machine-local SharedPreferences.
MAPS_DIRNAME = "maps"


def maps_root() -> Path:
    return store_root() / MAPS_DIRNAME


def map_path(map_id: str) -> Path:
    """One catalogue map's document, keyed by the map id's path token.

    Keyed by the TOKEN for :func:`level_path`'s reason and one more of its own:
    the map id is minted by the launcher (``SavedMapId``) and is the key the
    sidecar stores, so hermes must not re-key the document on anything it reads
    out of the bytes. The id is the address; the ``name`` inside is a label that
    an operator is free to change without moving the file.
    """

    return maps_root() / f"{safe_path_token(map_id)}.json"


#: A profile's USER PREFAB shelf -- saved group fragments, beside the map
#: catalogue (owner ruling 2026-09-30, ``EterniaLauncher/docs/spatial/planned/
#: SPATIAL_QUEUE_RULINGS_2026-09-30.md``). One directory per launcher profile key,
#: because the launcher's shelf is per signed-in profile and two accounts on one
#: machine keep separate shelves.
PREFABS_DIRNAME = "prefabs"


def prefab_shelves_root() -> Path:
    """Every profile's shelf: ``store/prefabs/<profile>/`` — the prefab realm-sync
    family's store root (its token is ``<profile>/<prefab>``)."""

    return store_root() / PREFABS_DIRNAME


def prefabs_root(profile: str) -> Path:
    return prefab_shelves_root() / safe_path_token(profile)


def prefab_path(profile: str, prefab_id: str) -> Path:
    """One user prefab's document, keyed by the launcher-minted id's path token."""

    return prefabs_root(profile) / f"{safe_path_token(prefab_id)}.json"


#: The Lens RECIPE shelf: what each workspace SHARES of its Lens monitors (plan
#: ``docs/agent-runtime-harness/planned/lens-shared-recipes-2026-11-15.md`` §2). One folder per
#: workspace token, one document per shared monitor. It is not the Lens store (``<head
#: home>/lens/``, what this PC runs): nothing here is ever polled.
LENS_RECIPES_DIRNAME = "lens_recipes"


def lens_recipes_root() -> Path:
    """Every workspace's shelf: ``store/lens_recipes/<workspace>/`` — the recipe family's store
    root (its token is ``<workspace>/<recipe>``)."""

    return store_root() / LENS_RECIPES_DIRNAME


def lens_recipe_path(workspace_id: str, recipe_id: str) -> Path:
    """One shared recipe's document, keyed by the workspace's and the monitor id's path tokens."""

    return lens_recipes_root() / safe_path_token(workspace_id) / f"{safe_path_token(recipe_id)}.json"


def lens_recipe_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the LENS RECIPE family; NEVER synced, NEVER published
    # (``map_baseline_path``'s reason).
    return realm_sync_root() / safe_path_token(realm_id) / "lens_recipe_baseline.json"


def lens_recipe_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / safe_path_token(realm_id) / "recipe_conflicts"


def lens_recipe_conflict_path(realm_id: str, workspace_id: str, recipe_id: str) -> Path:
    # Where a HELD recipe's remote bytes are parked, nested by workspace like the shelf.
    return (lens_recipe_conflicts_root(realm_id) / safe_path_token(workspace_id)
            / f"{safe_path_token(recipe_id)}.json")


def map_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the MAP CATALOGUE family; NEVER synced,
    # NEVER published — under the realm-sync root rather than beside the maps it
    # describes, so the publish walk that ships ``store/maps/`` cannot pick it up.
    return realm_sync_root() / safe_path_token(realm_id) / "map_baseline.json"


def map_conflict_path(realm_id: str, map_token: str) -> Path:
    # Where a HELD map's remote bytes are parked, for the reason
    # ``level_conflict_path`` states: two authors, one map id, no natural
    # three-way resolution at whole-document granularity — and a hold that left
    # no copy of what it refused would make "pull again and hope" the operator's
    # only exit.
    return (
        realm_sync_root()
        / safe_path_token(realm_id)
        / "map_conflicts"
        / f"{safe_path_token(map_token)}.json"
    )


def prefab_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the USER PREFAB family; NEVER synced, NEVER
    # published — under the realm-sync root so the walk that ships
    # ``store/prefabs/`` cannot pick it up (``map_baseline_path``'s reason).
    return realm_sync_root() / safe_path_token(realm_id) / "prefab_baseline.json"


def prefab_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / safe_path_token(realm_id) / "prefab_conflicts"


def prefab_conflict_path(realm_id: str, profile: str, prefab_id: str) -> Path:
    # Where a HELD prefab's remote bytes are parked (``map_conflict_path``'s
    # reason), nested by profile like the shelf it belongs to.
    return prefab_conflicts_root(realm_id) / safe_path_token(profile) / f"{safe_path_token(prefab_id)}.json"


def record_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the WORKSPACE and REALM records (``realm_sync.record_merge``);
    # NEVER synced, NEVER published: the copy of each record this machine last published or adopted.
    return realm_sync_root() / safe_path_token(realm_id) / "record_baseline.json"


def record_conflicts_root(realm_id: str) -> Path:
    return realm_sync_root() / safe_path_token(realm_id) / "record_conflicts"


def record_conflict_path(realm_id: str, kind: str, record_id: str) -> Path:
    # Where a HELD workspace or realm record's two values of each field it holds are parked.
    return record_conflicts_root(realm_id) / f"{safe_path_token(kind)}_{safe_path_token(record_id)}.json"


def flow_graph_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the replicated CANVAS family; NEVER synced,
    # NEVER published. Under the realm-sync root rather than beside the graphs it
    # describes, so the publish walk that ships ``flow_graphs/`` cannot pick it
    # up — the same construction that keeps the persona-instance baseline two
    # entries up out of its own family's publish.
    return realm_sync_root() / safe_path_token(realm_id) / "flow_graph_baseline.json"


def flow_graph_conflict_path(realm_id: str, graph_id: str) -> Path:
    # Where a HELD canvas's remote body is parked. Two operators, two drawings,
    # one graph id has no natural three-way resolution, so the pull holds — and a
    # hold that leaves no copy of what it refused to adopt makes the operator's
    # only exit "pull again and hope".
    return (
        realm_sync_root()
        / safe_path_token(realm_id)
        / "flow_graph_conflicts"
        / f"{safe_path_token(graph_id)}.json"
    )


def profile_artifact_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the per-profile FILE family (MEMORY.md,
    # core-context files, persona prompts); NEVER synced, NEVER published.
    return realm_sync_root() / safe_path_token(realm_id) / "profile_artifact_baseline.json"


def skill_baseline_path(realm_id: str) -> Path:
    # realm-sync baseline sidecar for the SKILL PACKAGE family; NEVER synced,
    # NEVER published. Added 2026-09-12, when the skill family joined the
    # three-way pull model. Until then it was the only synced family with no
    # baseline, so "I edited it" and "they edited it" were the same verdict
    # (``hold_divergent``) and the sheet could only offer "adopt theirs" — see
    # ``EterniaLauncher/docs/archive/mission_control/held-skill-publish-direction.md``
    # section 4.2.
    return realm_sync_root() / safe_path_token(realm_id) / "skill_baseline.json"


def agents_dir() -> Path:
    return store_root() / "agents"


def incidents_dir() -> Path:
    return store_root() / "incidents"


# S54 removed ``stagec_artifacts_dir``. S43 KEPT it (its ``_task_dir`` leaf went
# then); by S54 the directory helper itself had no production reader. See the
# inverted S43/S23 pins.

def events_path() -> Path:
    """The pristine/base live event-log file.

    Semantics (C6a event-log rotation): before any rotation this IS the live
    file the log appends to; after the first rotation it becomes the sealed
    base-offset (``[0, …)``) slice while appends move to a fresh live file under
    :func:`events_archive_dir`. The current live file and the ordered slice set
    are resolved through ``agent_runtime.store.event_rotation`` (manifest-backed), so
    prefer those helpers over reading this path directly when you need the whole
    log. This path stays the manifest's canonical base-0 slice name.
    """
    return store_root() / "events.jsonl"


def events_manifest_path() -> Path:
    """Slice manifest for the rotated event log (C6a).

    Absent until the first rotation — its absence is the "pristine, single live
    file" state, in which ``events_path()`` is the whole log at logical offset 0.
    """
    return store_root() / "events_manifest.json"


def events_journal_path() -> Path:
    """This store's journal id (``agent_runtime/store/event_cursor.py``): minted once, so a
    ``runtime.events.after`` cursor from another store is never read as an offset into this one."""
    return store_root() / "events_journal.json"


def launcher_supervision_state_path() -> Path:
    """The harness's supervision record of its launcher (``agent_runtime/launcher_supervision/``):
    the relaunch budget, so a harness restart does not reset it, and the last beat it acted on."""
    return store_root() / "launcher_supervision" / "state.json"


def launcher_supervision_games_dir() -> Path:
    """One record per game the harness watched for its launcher
    (``agent_runtime/launcher_supervision/game_watch.py``), kept until the play-session handback."""
    return store_root() / "launcher_supervision" / "games"


def events_archive_dir() -> Path:
    """Rotated event-log slices (C6a): archive-never-delete, offset-load-bearing.

    Distinct from :func:`deleted_archive_dir` (per-task compaction batches).
    """
    return store_root() / "events_archive"


def lock_dir() -> Path:
    return store_root() / "locks"


def snapshot_path() -> Path:
    return store_root() / "snapshot.json"


#: The per-task compaction graveyard's top-level directory name.
#:
#: Promoted out of :func:`deleted_archive_dir`'s body because another module has
#: to NAME it: the read-model cache's fingerprint denylist
#: (``core_cache._EXCLUDED_STORE_ENTRIES``) excludes this tree from the store-root
#: walk, and that set's governing rule is that a name its owner spells as a
#: constant is IMPORTED there, never re-typed. That rule is not style: the set
#: shipped with a hand-typed ``"drain_state.json"`` against a writer that said
#: ``dispatch_delivery_drain.json``, so the exclusion named a file that had never
#: existed while the real one sat inside the key.
#:
#: It was the FIRST of this module's inline names to be promoted and was for one
#: stage the only one; :data:`OFFICE_ARCHIVE_DIRNAME` followed it out for the same
#: reason and by this same rule, so the criterion below is what to read, not the
#: count.
#:
#: The siblings here (``locks``, ``snapshot.json``, …) stay inline deliberately:
#: promoting a constant is worth it when a second module's correctness depends on
#: agreeing with this one, and is otherwise noise. Anything that gains a
#: cross-module reader should follow this one out.
DELETED_ARCHIVE_DIRNAME = "deleted_archive"


def deleted_archive_dir() -> Path:
    return store_root() / DELETED_ARCHIVE_DIRNAME


#: Derived, machine-local caches that let a NEW process skip work an earlier
#: process already did (D1.05 CF-2: ``skill_frontmatter.json``, the parsed
#: SKILL.md frontmatter keyed by file signature). Beside the core cache
#: (owner ruling 2026-10-10), and imported by name -- never re-typed -- by the
#: two denylists that must agree with it: the core cache's store-root
#: fingerprint (``core_cache._EXCLUDED_STORE_ENTRIES``; the idle flush would
#: otherwise flip the key every boot) and realm sync's
#: ``HARD_EXCLUDED_PATH_PARTS`` (a derived cache never travels).
DERIVED_CACHE_DIRNAME = "derived_cache"


def derived_cache_dir() -> Path:
    return store_root() / DERIVED_CACHE_DIRNAME


def prompt_observability_dir() -> Path:
    return store_root() / "prompt_observability"


def prompt_observability_catalogs_dir() -> Path:
    """C1 content-addressed skills-catalog store: one ``<hash>.json`` per
    distinct skill list, written iff absent at persist time (a content hash is
    immutable). Persisted ctx rows carry ``*_ref`` hashes into this store."""
    return store_root() / "prompt_observability_catalogs"


def prompt_observability_archive_dir() -> Path:
    """C2 retention target: rows evicted from the live observability dir MOVE
    here (archive-never-delete); ``harness prompt-context show`` still resolves
    them."""
    return store_root() / "prompt_observability_archive"


def prompt_observability_index_path() -> Path:
    """C2 latest-pointer index: (instance, session) -> newest context ids.
    A CACHE, never authority — the persist chokepoint is its only writer; a
    missing/corrupt index falls back to the directory scan."""
    return store_root() / "prompt_observability_index.json"


def patch_diffs_dir() -> Path:
    """The unified diff a patch tool call produced, one ``.diff`` file per call.

    Written at the agent_runtime trace boundary (never by the tools layer, which
    is upstream-shared and runs in contexts with no store). The TRACE carries
    only this file's PATH — the diff body never rides a frame, so the operator's
    viewer reads it locally at view time and nothing is shipped anywhere."""
    return store_root() / "patch_diffs"


def patch_diffs_archive_dir() -> Path:
    """Retention target for :func:`patch_diffs_dir`: diffs evicted from the live
    dir MOVE here, same archive-never-delete discipline as
    :func:`prompt_observability_archive_dir` and with the same unbounded archive
    side. A trace row whose diff was archived renders its viewer affordance
    disabled (the path no longer resolves) — honest by construction."""
    return store_root() / "patch_diffs_archive"


# S44 removed the eight role_envelope* / role_checklist* path helpers that lived
# here. They addressed the two store directories archived aside as writer-less on
# 2026-07-30; their last readers were the deleted stores and the two checkpoint
# EntityClass rows retired in the same commit. Same rule as S23's writer-less
# path sweep.


def persona_instance_path(persona_instance_id: str) -> Path:
    return persona_instances_dir() / f"{safe_path_token(persona_instance_id)}.json"




# S57 removed ``repo_bundle_path`` with ``RepoBundleStore.get``. Round 2 then
# removed the caller-less historical promotion-record reader and the two
# directory helpers that survived solely to address its retired tree.


# DC-RUNTIME-INSTANCES-DIR-RESIDUE removed ``runtime_instances_dir`` / ``runtime_instance_path``:
# the directory has had no writer since S53 and no reader since its store module went.


def workspace_path(workspace_id: str) -> Path:
    return workspaces_dir() / f"{safe_path_token(workspace_id)}.json"


def workspace_slots_dir() -> Path:
    """The repo-slot documents (build plan §3.1): beside the workspace records, never inside them."""

    return store_root() / "workspace_slots"


def workspace_slots_path(workspace_id: str) -> Path:
    """One workspace's slot document, keyed by the workspace's path token (the WORKSPACE_SLOTS family)."""

    return workspace_slots_dir() / f"{safe_path_token(workspace_id)}.json"


def workspace_chat_exports_dir() -> Path:
    """Every workspace's shared-chat export cursors (RT-WS-ABSORB-CONTENT-DOC): machine-local, never synced."""

    return store_root() / "workspace_chat_exports"


def workspace_chat_export_path(workspace_id: str, session_id: str) -> Path:
    """One chat's export cursor into a workspace's chats folder."""

    return workspace_chat_exports_dir() / safe_path_token(workspace_id) / f"{safe_path_token(session_id)}.json"


def workspace_chat_store_home(workspace_id: str) -> Path:
    """The folder holding a workspace's SHARED chat store, shaped like a Hermes profile home so upstream's
    store door opens its ``state.db`` unchanged: never a chat head."""

    return store_root() / "workspace_chats" / safe_path_token(workspace_id)


def workspace_chat_store_path(workspace_id: str) -> Path:
    """A workspace's SHARED chat store file, folded from its chats folder: never a chat head."""

    return workspace_chat_store_home(workspace_id) / "state.db"


def workspace_chat_fold_path(workspace_id: str) -> Path:
    """The fold's per-file byte offsets for one workspace's chats folder (machine-local, never synced)."""

    return store_root() / "workspace_chat_fold" / f"{safe_path_token(workspace_id)}.json"


def slot_worktrees_path(workspace_id: str, slot: str) -> Path:
    """The git worktrees seen cut from one repo slot's folder on THIS machine (RT-WORKTREE-RECORDED-ON-SLOT).

    ``workspace_id`` is the workspace whose slot document declares the slot. Machine-local like the slot fill it
    describes: never synced.
    """

    return store_root() / "slot_worktrees" / safe_path_token(workspace_id) / f"{safe_path_token(slot)}.json"


def work_dir() -> Path:
    """Work's machine-local state (plan ``work-on-markdown-2026-10-18.md`` §4): never synced."""

    return store_root() / WORK_DIRNAME


def work_workspace_dir(workspace_id: str) -> Path:
    return work_dir() / safe_path_token(workspace_id)


def default_brain_dir(workspace_id: str) -> Path:
    """The auto-created default brain of a workspace that binds no repo with a brain (§4)."""

    return work_workspace_dir(workspace_id) / "brain"


def work_worktrees_dir(workspace_id: str) -> Path:
    return work_workspace_dir(workspace_id) / "worktrees"


def work_worktree_dir(workspace_id: str, slot: str, checkout_token: str) -> Path:
    """Hermes's own worktree of a slot's checkout (§5), keyed by the CHECKOUT it is cut from.

    ``<slot>-<checkout_token>`` (``work_store.writer.checkout_token``): two boards over one checkout
    share it, two checkouts never collide (plan work-slot-roots-per-workspace-2026-10-21 §2).
    """

    return work_worktrees_dir(workspace_id) / f"{safe_path_token(slot)}-{safe_path_token(checkout_token)}"


def work_runs_dir(workspace_id: str) -> Path:
    return work_workspace_dir(workspace_id) / "runs"


def schedules_dir() -> Path:
    """Armed schedules (dispatcher plan §2.3, B4): one JSON file per key, ``next_fire`` written on every advance."""

    return store_root() / "schedules"


def realm_path(realm_id: str) -> Path:
    return realms_dir() / f"{safe_path_token(realm_id)}.json"


def active_workspace_path() -> Path:
    return store_root() / "active_workspace.json"


def active_realm_path() -> Path:
    return store_root() / "active_realm.json"


def default_realm_path() -> Path:
    """The account's default-realm pointer (RT-ACCOUNT-DEFAULT-REALM)."""
    return store_root() / "default_realm.json"


def run_path(run_id: str) -> Path:
    return runs_dir() / f"{run_id}.json"


def agent_path(persona_id: str) -> Path:
    return agents_dir() / f"{persona_id}.json"


def incident_path(incident_id: str) -> Path:
    return incidents_dir() / f"{incident_id}.json"


@overload
def safe_path_token(value: object) -> str: ...
@overload
def safe_path_token(value: object, *, fallback: str) -> str: ...
@overload
def safe_path_token(value: object, *, fallback: None) -> str | None: ...
def safe_path_token(value: object, *, fallback: str | None = "item") -> str | None:
    """Sanitize an id/token into ONE filesystem-safe path segment.

    The single authority for spelling an id as a file or folder name: a
    directory written by one feature and read by another agrees on the
    spelling. Idempotent for already-safe tokens. ``fallback`` names what an
    id that sanitizes away entirely becomes (``None`` lets the caller tell
    "no id" apart).
    """

    text = "".join(ch if ch.isalnum() or ch in "_.-" else "_" for ch in str(value or "").strip())
    return text.strip("._")[:120] or fallback


# Windows reserved device basenames. A path component whose STEM (the text
# before the first ``.``, case-insensitive, trailing dots/spaces stripped)
# resolves to one of these names is illegal as a directory/file on Windows —
# ``con``, ``con.md``, ``NUL`` etc. all address the device, not a path — so a
# realm publishing a package named after one would crash the inbox mirror on
# Windows (a pull DoS). Rejected here in :func:`_validate_slug` (so it can never
# be promoted) and skipped by the pull mirror (``_mirror_realm_skill_inbox``)
# before any write is attempted, on every platform for deterministic behaviour.
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)


def is_windows_reserved_component(component: str) -> bool:
    """True when a single path component maps to a Windows reserved device name.

    Windows resolves ``con``, ``con.txt``, ``CON``, ``nul``, ``com1`` … to the
    device regardless of extension or case, and strips trailing dots/spaces, so
    the check is on the lower-cased stem (text before the first ``.``, trimmed).
    """

    stem = str(component or "").split(".", 1)[0].strip().rstrip(".").lower()
    return stem in _WINDOWS_RESERVED_NAMES


def unlink_quietly(path: Path) -> None:
    """Best-effort delete. A file that is already gone is the goal state.

    ONE authority: chat_live_log and mission_chat_steer each carried a
    byte-identical private copy.
    """

    try:
        path.unlink()
    except OSError:
        pass


def safe_mtime(path: Path) -> float:
    """Modification time, or ``0.0`` for anything that cannot be stat'd.

    ONE authority: ``repo_context`` carried this as ``_safe_mtime`` and gateway
    Stage 8's media derivation needed the same "newest first, and a path that
    vanished mid-sort must not raise" ordering key. ``0.0`` sorts oldest, which
    is the honest answer for a file that is not there: whatever it was, it is
    not the newest.
    """

    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def path_exists_safe(path: Path) -> bool:
    """``path.exists()``, but an ``OSError`` while probing reads as "absent".

    ONE owner (god-file program §5, the 09-21 ``_exists`` row): the mirror's
    claim / publish / rotate probes must never raise out of a best-effort lane.
    Lane 2B-B created it and folded ``chat_live_log``'s copy.
    """

    try:
        return path.exists()
    except OSError:  # pragma: no cover - defensive
        return False


#: Lives beside the other per-root runtime state, under ``<store_root>``. The
#: DIRECTORY (not just the file) is the unit: Stage 1 adds ``devices.json`` and
#: Stage 6 ``peers.json`` beside this record.
GATEWAY_DIRNAME = "gateway"
INSTALL_RECORD_FILENAME = "install.json"


def gateway_dir(store_root: Path | str) -> Path:
    return Path(store_root) / GATEWAY_DIRNAME


def install_record_path(store_root: Path | str) -> Path:
    return gateway_dir(store_root) / INSTALL_RECORD_FILENAME


#: Lives beside the other per-root runtime state, under ``<store_root>``.
#:
#: MUST NOT be added to any freshness fingerprint (serve's
#: ``_FINGERPRINT_ROOT_FILES``/``_FINGERPRINT_STORE_DIRS``, or
#: ``stream._scope_fingerprint``): the file APPEARS at first boot, which inside
#: a fingerprint would cold the read-model cache exactly when a fresh runtime
#: is warming up. Same rationale as ``dispatch_delivery.DRAIN_STATE_FILENAME``
#: and the per-session turn store's documented exclusion.
SERVE_AUTH_TOKEN_FILENAME = "serve_auth_token"


#: The serve's per-root daemon files, named here so the core cache's exclusion list can
#: name them without importing the daemon shell (``serve_registry`` / ``serve_socket``),
#: which the phone wheel does not ship.
SERVE_INSTANCES_DIRNAME = "serve_instances"
SOCKET_LOCK_FILENAME = "serve_socket.lock"
SOCKET_OWNER_FILENAME = "serve_socket.owner.json"


def messaging_dir() -> Path:
    """Messaging platforms' machine-local state (p10-messaging §2.3): bindings and operators, never a session."""

    return store_root() / "messaging"


def messaging_bindings_dir() -> Path:
    """One JSON file per platform chat/thread: the persona instance it POINTS AT (``messaging/bindings.py``)."""

    return messaging_dir() / "bindings"


def messaging_operators_dir() -> Path:
    """One JSON file per platform user allowed to talk to the runtime (``messaging/operators.py``)."""

    return messaging_dir() / "operators"


def messaging_refused_dir() -> Path:
    """One JSON file per platform: the last refused senders, so the console can offer Allow (``messaging/refused.py``)."""

    return messaging_dir() / "refused"
