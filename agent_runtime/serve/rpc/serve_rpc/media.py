"""``runtime.media.index`` / ``runtime.media.get`` — the media handle verbs and the
chunk frame they share with the peer lane.
"""

from __future__ import annotations

import base64
from typing import Any

from agent_runtime.serve.authorization.decision import authorize_call
from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import artifact_reader
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    DEFERRED,
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    RpcContext,
    defer_or_inline,
    deferred_reply,
    err,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method, method_tier, publish_params
from agent_runtime.serve.rpc.serve_rpc.params import (
    ParamRefused,
    _correlation_id_param,
)

__layer__ = "lanes"

__all__ = [
    "CONTEXT_FILE_WRITE_METHOD",
    "MEDIA_CONTRACT",
    "MEDIA_METHOD_PARAMS",
    "_media_get_frame",
    "_runtime_media_context_file_write",
    "_runtime_media_get",
    "_runtime_media_index",
    "media_block",
    "media_refused",
]


# ── runtime.media.index / runtime.media.get ──────────────────────────────────
#
# Gateway Stage 8, the ``fetch`` family §3.3 named. TWO verbs and not one, and
# the second is not a convenience: a chat image reaches a client as a
# ``MEDIA:<absolute path>`` line inside a message body, so the only pointer the
# client holds is a PATH — and a path is the one thing this lane will not
# accept. Something has to carry the client from what it holds to a handle it
# may spend, and the two candidates are (a) rewrite every stream frame's text
# server-side, which moves the stream contract for every client on every lane to
# solve a problem only a remote one has, or (b) let a client ask, once, what is
# in scope and join on the reference it already has. ``index`` is (b).
#
# The reference travels OUT and never IN. That asymmetry is the entire security
# story of this family: what comes back is a string the caller already rendered
# from a message it was already allowed to read, so it discloses nothing new;
# what goes in is `sha256:<64 hex>` and is refused by a regex before this
# process constructs a ``Path``. See ``agent_runtime/devices/media_handles/``.


def _context_frames(reader) -> list[Any]:
    """The prompt-context frames, newest first, for the agent files a device may open; none when unreadable."""

    from agent_runtime.prompt_observability import load_latest_prompt_observability_contexts

    try:
        return list(load_latest_prompt_observability_contexts(admits=reader.admits))
    except Exception:
        return []


def _chat_admits(rid: Any, params: dict) -> tuple[Any, dict | None]:
    """The asking account's owner rule over a chat's session id, for the scope to narrow by; ``None``
    for an unscoped caller (this install's own credential naming no account), every chat.

    The account is the dispatcher's checked ``client_scope`` (a paired device is held to the one it
    paired with); the rule is the one every chat read takes
    (``persona_chat_history.messages.chat_owner_refusal``): the account's own chats and untagged
    ones admit, another account's do not (row
    ``RT-PKG-A-CHATS-PICTURES-AND-FILES-BY-HANDLE-CHECK-WHICH-ACCOUNT-ASKS``)."""

    from agent_runtime.chats import ConversationOwnerError, request_client_scope
    from agent_runtime.chats import chat_owner_refusal

    try:
        asker = request_client_scope(params)
    except ConversationOwnerError as exc:
        return None, err(rid, ERR_INVALID_PARAMS, "Invalid conversation owner.", {"reason": exc.reason})
    if asker is None:
        return None, None
    return (lambda session_id: chat_owner_refusal(session_id, asker) is None), None


def _caller_may_write_context_files(context: RpcContext | None) -> bool:
    """Would the dispatcher let this caller run ``runtime.media.context_file.write``? Its own gate, asked.

    The verb's declared tier, read off its ``@method`` line through the registry, handed to
    :func:`authorize_call` exactly as ``dispatch`` hands it — no tier or grant table here,
    so a later change to the write verb's declaration moves the index's ``writable`` with it.
    """

    caller = context.caller if context is not None else None
    # MUTATION: answer True here and test_serve_rpc_media's read-tier index marks SOUL.md writable.
    return authorize_call(method_tier(CONTEXT_FILE_WRITE_METHOD), caller, method=CONTEXT_FILE_WRITE_METHOD).ok


def _index_row(artifact: Any, may_write: bool) -> dict[str, Any]:
    """One index row with ``writable`` STATED (false on images, diffs, the skills snapshot, remote rows)."""

    from agent_runtime.chat_media import MediaArtifact

    row = artifact.describe()
    row["writable"] = may_write and isinstance(artifact, MediaArtifact) and artifact.fetchable and artifact.writable
    return row


#: The media lane's own shape number, beside ``PEER_PING_CONTRACT`` and for its
#: reason: it describes these two RESULTS and nothing else, so a later stage
#: that grows the family can move it without telling every ``runtime.office.*``
#: client that something changed.
MEDIA_CONTRACT = 1


@method("runtime.media.index", tier=TIER_CONSOLE)
def _runtime_media_index(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """What media this install can hand over, and under what name.

    Params: ``correlation_id`` (optional, echoed); ``client_scope`` (an account: only the pictures
    its own and untagged chats declare are listed, :func:`_chat_admits`). Deliberately NOTHING else —
    no path, no directory, no filter, no chat id. A verb whose scope a caller
    could narrow is a verb whose scope a caller could WIDEN if the narrowing
    argument were ever mis-parsed, and there is no measured need: the whole live
    corpus on this machine is 46 mirrors and 17 declarations.

    Result::

        {contract: 1, cap_bytes, truncated, artifacts: [
            {handle, resource_id?, reference, kind, media_type, size_bytes, fetchable, remote, writable}, …],
         scanned: {logs, declarations}, correlation_id?}

    ``kind`` is ``image`` (a chat's declared picture), ``diff`` (a patch call's diff artifact) or
    ``context_file`` (SOUL, the instruction file or the skills snapshot a turn loaded) —
    RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE, enumerated
    by ``agent_file_handles``; ``reference`` is the path the chat's trace or prompt-context frame
    already shows, the join key, and ``config.yaml`` is never a row. All three kinds are served at
    this verb's ``console`` tier, the tier a chat's own history is read at.

    ``writable`` is stated per artifact and per CALLER: true only on a local SOUL.md or AGENTS.md row
    (``agent_file_handles.context_file_writable``, the predicate the write verb refuses by) for a caller
    the dispatcher would let run ``runtime.media.context_file.write``, so a client offers Save only
    where a save can land.

    ``fetchable`` is stated per artifact so a client never spends a round trip
    to be told the cap; :func:`_runtime_media_get` refuses the same artifact
    with the cap named anyway, because a client is free to ignore an index it
    did not read.

    **``truncated`` is not decoration.** It is the difference between "there is
    no handle for that picture" and "the scan stopped before it reached it", and
    a client that could not tell those apart would retry forever on one and never
    on the other.

    A project context file requires current workspace membership. The transport
    worker handles the backend check and file hashing off the reader loop.
    """

    return defer_or_inline(rid, "runtime.media.index", context, lambda: _index_answer(rid, params, context))


def _remote_completions() -> list[dict[str, Any]]:
    """Stored cross-install completions carrying a media map, newest first: the remote half of a device's scope.

    Total by construction: a scope derivation that raised would turn a store hiccup into a refused fetch of a
    LOCAL picture, and the honest failure direction is "no remote pictures", never "no pictures".
    """

    from agent_runtime.devices import MAX_REMOTE_COMPLETIONS

    try:
        from agent_runtime.running_work import remote_media_completions

        return remote_media_completions(limit=MAX_REMOTE_COMPLETIONS)
    except Exception:  # pragma: no cover - defensive
        return []


def _index_answer(rid, params, context):
    from agent_runtime.chat_media import MAX_FETCH_BYTES
    from agent_runtime.devices import build_media_scope

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as refused:
        return refused.frame(rid)

    chat_admits, refused = _chat_admits(rid, params)
    if refused is not None:
        return refused
    reader = artifact_reader(params, context)
    scope = build_media_scope(agent_files=True, reader=reader, context_frames=_context_frames(reader),
                              chat_admits=chat_admits, remote_completions=_remote_completions())
    may_write = _caller_may_write_context_files(context)
    result: dict[str, Any] = {
        "contract": MEDIA_CONTRACT,
        "cap_bytes": MAX_FETCH_BYTES,
        "truncated": scope.truncated,
        # Both halves, one ordering. A remote row (Stage P4) describes itself as
        # ``remote: true`` with the peer that holds it and NO path — because
        # there is no file here to name, and a row that claimed one would send
        # a client to a `File(path)` that cannot exist.
        # ``writable``: may THIS caller save the row back through ``runtime.media.context_file.write``
        # (RT-FU-THE-FILE-LIST-SAYS-WHICH-CONTEXT-FILES-THE-CALLER-CAN-SAVE-BACK). A display fact: the
        # write keeps every refusal it has and never reads it.
        "artifacts": [_index_row(artifact, may_write) for artifact in scope.rows()],
        "scanned": {
            "logs": scope.logs_scanned,
            "declarations": scope.declarations_seen,
            # Stage P4's second source, counted beside the first for the same
            # reason ``truncated`` exists: a client that sees zero completions
            # scanned knows the remote half was never derived, rather than
            # inferring it from an absence of remote rows.
            "completions": scope.completions_scanned,
        },
    }
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)


def _proxied_media_get(rid: Any, resolved: Any, correlation_id: Any, context: RpcContext | None) -> dict:
    """``runtime.media.get``'s proxy arm (Stage P4): a paired install's artifact, fetched off the reader."""

    # The client asked THIS install and this install
    # answers — it simply has to spend a peer edge to do it. Nothing about
    # the reply's shape changes, which is the point: a device cannot tell a
    # proxied artifact from a local one and has nothing to do differently
    # if it could.
    from agent_runtime.devices import fetch_remote_artifact

    def _proxied() -> dict:
        return _media_get_frame(
            rid,
            resolved,
            fetch_remote_artifact(resolved),
            correlation_id,
        )

    # …and the DIAL is the transport's to wait on, not the reader's. The
    # frame built above is the one built below; only the thread that builds
    # it moves. A transport with no worker lane falls through and answers
    # here, which is what every direct-call test does.
    spawn = None if context is None else context.spawn_reply
    if spawn is not None and spawn(
        deferred_reply(rid, "runtime.media.get", _proxied)
    ):
        return DEFERRED
    return _proxied()


@method("runtime.media.get", tier=TIER_CONSOLE)
def _runtime_media_get(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Hand over ONE artifact's bytes, named by handle and by nothing else.

    Params: ``handle`` (required, ``sha256:<64 hex>``); ``correlation_id``
    (optional, echoed); ``client_scope`` (an account: a picture only another account's chats
    declare is refused ``conversation_owner_changed``, 4090).

    Result::

        {contract: 1, handle, media_type, size_bytes, encoding: "base64",
         data, correlation_id?}

    Refusals, all ``-32000`` with ``data.reason`` as the branch point:
    ``handle_invalid`` (not the grammar — where a path-shaped argument lands),
    ``unknown_handle`` (well-formed, in no scope), ``artifact_too_large``
    (carrying ``cap_bytes`` and ``size_bytes``), ``artifact_unreadable``.

    **``base64`` and the key that says so.** JSON carries no bytes, so there is
    exactly one honest choice and the ``encoding`` key states it rather than
    leaving a client to assume — a reply that silently changed encoding would be
    an image that decoded to noise. The cost is stated too: 5 MiB of artifact is
    ~6.99 MB on one NDJSON line, which is a size this lane can carry in ONE
    frame because the direction matters. ``serve_socket.MAX_LINE_BYTES`` (1 MiB)
    bounds what a CLIENT sends; this request is ~200 bytes. Nothing about this
    reply touches that bound, and the launcher's reader splits lines without one.
    No ranging is built, and the reason is measured rather than assumed — see
    ``media_handles``' cap argument.

    **The tier is ``console``, and this is the row where the one-line rule
    ("a level MUTATION is console, everything else is read") does not decide
    it.** Handing a caller the raw BYTES of a file on this machine is not a read
    of the level, it is an egress; and the read tier is deliberately open to
    ``unknown`` — a caller the transport authenticated but could not place —
    which is precisely the caller who must not be able to pull files off the
    disk. ``console`` is also what a ``read``-tier device gets refused with:
    "viewer" is an operator saying *look at my level*, not *stream me every
    proof screenshot on the machine*.

    **A peer is still refused THIS verb, and Stage P4 did not change that.**
    ``PEER_METHOD_ALLOWLIST`` admits nothing it was not edited to admit, and
    what P4 edited it to admit is :func:`_peer_media_get` — a narrower verb that
    resolves LOCAL rows only. A peer calling ``runtime.media.get`` would be
    asking this install to proxy on its behalf, i.e. to spend a third install's
    edge for a caller that never approved it; the arm below is for the DEVICE
    lane, whose caller is an operator holding a screen on the install that owns
    the peer edge.

    **The proxy arm (Stage P4, ruling R-P3).** A handle that resolves to a
    :class:`~agent_runtime.chat_media.artifacts.RemoteMediaArtifact` — an artifact a
    paired install minted for a cross-install reply forged into this install's
    chat — is fetched through ``agent_runtime.devices.media_proxy``: one dial, the bytes
    verified against the handle, cached by content address, served in a reply
    shaped exactly like a local one. The client cannot tell, and has nothing it
    would do differently if it could.

    **The dial is NOT on the reader loop, and that is the one thing about this
    arm that moved after P4.** P4 shipped it inline and filed the cost: a remote
    handle whose peer is switched off parked the loop for the proxy's own
    timeouts — up to ``PEER_DIAL_TIMEOUT_SECONDS`` to give up dialling, up to
    ``PEER_READ_TIMEOUT_SECONDS`` more if the far install accepted and then went
    quiet — and every other request from that client waited behind a machine
    that was not even on. The fetch now goes to the transport's worker lane
    through ``RpcContext.spawn_reply`` and the finished frame is emitted there,
    on this same ``id``. Three things deliberately did NOT move: the frame (byte
    for byte, refusals included), the bound (``media_proxy``'s two timeouts are
    still the only clock — a watchdog on the reader would be a second one, and
    a second clock is how the long-run lane learned not to bound work anywhere
    but at its source), and the LOCAL arm, which never dialled and still answers
    on the reader. What moved is arrival ORDER: a client correlates on ``id``,
    which JSON-RPC 2.0 §6 already requires of it and which this lane's own
    clients (``media_proxy._ask``) already do.
    """

    reader = artifact_reader(params, context)
    # A scoped context file may need a backend membership decision. Resolve
    # and fetch on the same worker, including any subsequent peer dial.
    if reader.scope:
        return defer_or_inline(rid, "runtime.media.get", context, lambda: _get_answer(rid, params, reader, None))
    return _get_answer(rid, params, reader, context)


def _get_answer(rid, params, reader, context):
    from agent_runtime.chat_media import MediaRefusal, REASON_HANDLE_INVALID, RemoteMediaArtifact
    from agent_runtime.devices import read_artifact_bytes, resolve_media_handle

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as refused:
        return refused.frame(rid)
    raw = params.get("handle")
    if raw is None:
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: handle is required",
            {"reason": REASON_HANDLE_INVALID},
        )

    chat_admits, refused = _chat_admits(rid, params)
    if refused is not None:
        return refused
    resolved = resolve_media_handle(raw, reader=reader, context_frames=_context_frames(reader),
                                    resource_id=params.get("resource_id"), chat_admits=chat_admits,
                                    remote_completions=_remote_completions())
    if isinstance(resolved, MediaRefusal):
        return media_refused(rid, "runtime.media.get", resolved)
    if isinstance(resolved, RemoteMediaArtifact):
        return _proxied_media_get(rid, resolved, correlation_id, context)
    return _media_get_frame(rid, resolved, read_artifact_bytes(resolved), correlation_id)


CONTEXT_FILE_WRITE_METHOD = "runtime.media.context_file.write"
MEDIA_METHOD_PARAMS = {
    "runtime.media.index": ("client_scope", "correlation_id"),
    "runtime.media.get": ("client_scope", "correlation_id", "handle", "resource_id"),
}
publish_params(MEDIA_METHOD_PARAMS)


@method(CONTEXT_FILE_WRITE_METHOD, tier=TIER_CONSOLE)
def _runtime_media_context_file_write(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Save a person's edit to a context file a device opened by handle: SOUL.md or AGENTS.md only.

    Row RT-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICE-IS-SAVED-BACK-THROUGH-THIS-ENGINE-BY-HANDLE
    (Eternia MC-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICES-ENGINE-CAN-BE-EDITED-AND-SAVED-BACK-THROUGH-IT).

    Params: ``resource_id`` (required, opaque index identity), ``handle`` (required SHA-256 revision);
    ``text`` (required, the whole new file); ``correlation_id`` (optional, echoed).

    Result: ``{contract, handle, previous_handle, size_bytes, correlation_id?}`` — ``handle`` is the
    saved file's new handle, so the device's next save is not stale.

    The stale check, what may be written and how are ``devices.save_context_file``'s.

    Console tier is necessary. Profile changes require the local operator.
    Scoped project saves require the originating chat and live read and
    publish permissions. No caller supplies a path.
    """

    return defer_or_inline(rid, CONTEXT_FILE_WRITE_METHOD, context,
                           lambda: _context_file_write_answer(rid, params, context))


def _context_file_write_answer(rid, params, context):
    from agent_runtime.agents import agent_file_handles
    from agent_runtime.chat_media import HANDLE_RE, REASON_HANDLE_INVALID
    from agent_runtime.devices import ContextFileRefusal, save_context_file

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as refused:
        return refused.frame(rid)

    raw = params.get("handle")
    if not isinstance(raw, str) or not HANDLE_RE.match(raw.strip()):
        return err(rid, ERR_INVALID_PARAMS,
                   f"invalid params: {CONTEXT_FILE_WRITE_METHOD} names a file by handle (sha256:<64 hex>); "
                   "it does not accept a path",
                   {"reason": REASON_HANDLE_INVALID})
    text = params.get("text")
    if not isinstance(text, str):
        return err(rid, ERR_INVALID_PARAMS, "invalid params: text is required and is the whole file",
                   {"reason": agent_file_handles.REASON_CONTEXT_FILE_TEXT_INVALID})

    reader = artifact_reader(params, context)
    from agent_runtime.agents import AgentEditRefused, authorize_definition_file
    try:
        saved = save_context_file(raw, text, resource_id=params.get("resource_id"), reader=reader,
                                  context_frames=lambda: _context_frames(reader), params=params, authorize=authorize_definition_file,
                                  authority=getattr(context, "authority", None))
    except AgentEditRefused as exc:
        return err(rid, exc.code, "Agent definition change refused.", exc.data)
    if isinstance(saved, ContextFileRefusal):
        return err(rid, ERR_HANDLER_FAILED, f"{CONTEXT_FILE_WRITE_METHOD} refused: {saved.message}",
                   {"reason": saved.reason, **(saved.detail or {})})
    result: dict[str, Any] = {
        "contract": MEDIA_CONTRACT,
        "handle": saved.handle,
        "resource_id": params["resource_id"],
        "previous_handle": saved.previous_handle,
        "size_bytes": saved.size_bytes,
    }
    if saved.identity is not None:
        result["identity"] = saved.identity
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)


def _media_get_frame(
    rid: Any,
    resolved: Any,
    data: Any,
    correlation_id: str | None,
) -> dict:
    """The bytes (or the refusal) behind a resolved handle → ONE reply frame.

    Lifted out of :func:`_runtime_media_get` so the proxy arm can build its
    answer on a pool worker and the local arm can build it on the reader, from
    the same six lines. A second copy is how "a client cannot tell a proxied
    artifact from a local one" would quietly stop being true.
    """

    from agent_runtime.chat_media import MediaRefusal

    if isinstance(data, MediaRefusal):
        return media_refused(rid, "runtime.media.get", data)

    result = media_block(resolved.handle, resolved.media_type, data)
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)


def media_block(handle: str, media_type: str, data: bytes) -> dict[str, Any]:
    """The one inline-pixels shape: ``runtime.media.get``'s result, and the
    ``media`` / ``sheet_media`` blocks the ``runtime.characters.*`` twins carry."""

    return {
        "contract": MEDIA_CONTRACT,
        "handle": handle,
        "media_type": media_type,
        "size_bytes": len(data),
        "encoding": "base64",
        "data": base64.b64encode(data).decode("ascii"),
    }


def media_refused(rid: Any, verb: str, refusal: Any) -> dict:
    """A media handle's refusal as ONE error frame, the same words on the device and the peer verb.

    ``handle_invalid`` says what a handle is, because the caller sent a path or junk; every
    other reason is ``<verb> refused: <reason>`` with the refusal's own data.
    """

    from agent_runtime.chat_media import REASON_CONVERSATION_OWNER_CHANGED, REASON_HANDLE_INVALID

    if refusal.reason == REASON_CONVERSATION_OWNER_CHANGED:
        return err(rid, ERR_CONFLICT, "This picture belongs to another account's conversation.",
                   refusal.refusal_data())
    if refusal.reason == REASON_HANDLE_INVALID:
        return err(
            rid,
            ERR_HANDLER_FAILED,
            f"{verb} names an artifact by handle (sha256:<64 hex>); it does not accept a path",
            {"reason": REASON_HANDLE_INVALID},
        )
    return err(rid, ERR_HANDLER_FAILED, f"{verb} refused: {refusal.reason}", refusal.refusal_data())
