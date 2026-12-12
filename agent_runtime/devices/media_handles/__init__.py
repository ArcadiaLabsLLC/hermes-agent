"""Chat media as CONTENT HANDLES, so a remote client stops needing our paths.

The part of the fork feature ``devices`` that names chat media by content. Its modules, by job:

- ``grammar``: the handle grammar, the image and operator-file type tables, the refusal reasons.
- ``artifacts``: a local artifact, a paired install's artifact, a refusal, and a scope of them.
- ``declarations``: which ``MEDIA:`` / ``FILE:`` lines in a message body declare a file.
- ``digests``: the per-file digest memo, keyed on the stat triple.
- ``mint``: one declared path to an artifact, and the handles one reply mints.
- ``log_scan``: the declarations in one chat live-log mirror file.
- ``remote``: stored cross-install completions to the remote half of a scope.
- ``scope``: deriving the scope, resolving a handle against it, reading the bytes.
- ``save``: saving a person's edit to a context file back by the handle it was read at.

Other features reach these names only through ``agent_runtime.devices``; this ``__init__`` exports nothing.

Gateway Stage 8. Everything a paired device can already read about a chat turn
it can read except one thing: the pictures. An image reaches an operator as a
``MEDIA:<absolute path>`` line inside the message TEXT — there is no media field
on any chat record, no blob store under the runtime root, and no content address
for a binary file anywhere in this repo (the one CAS,
``prompt_observability_catalogs``, is JSON text). So the launcher renders a
message from a runtime on another machine, reaches for ``File(path)``, and
paints *"Not on this machine"*. This module is the other end of the fix.

The handle namespace, and why it is the whole design
----------------------------------------------------

A remote caller names an artifact by ``sha256:<64 hex>`` and by nothing else.
It never sends a path and :func:`resolve_handle` never accepts one — not
"sanitizes one", *accepts*: a path-shaped argument does not match
:data:`HANDLE_RE` and is refused :data:`REASON_HANDLE_INVALID` before any
filesystem call is made. There is therefore no traversal surface to get wrong,
because there is no step anywhere that turns caller input into a path. The
server turns a handle into a path only by LOOKING IT UP in a set it enumerated
itself (:func:`build_media_scope`), which can only ever answer with something
that was already in scope.

Content addressing buys the second property for free: a handle names BYTES, so a
client cache keyed on it is trivially immutable and needs no invalidation
protocol. That is why the digest is over the content and not over the path, and
it is also the reason the mint has to happen here rather than at the client —
the client holds the path and cannot know the bytes.

Where the scope comes from: DERIVED, never registered
------------------------------------------------------

There is no handle registry. A registry is a second copy of a fact, and a second
copy drifts — an artifact deleted, a log rotated, a message edited, and the
registry still promises bytes nobody can produce. So the scope is DERIVED at
read time from the store that already knows the artifacts: the chat live-log
mirror (``agent_runtime/chats/live_log/chat_live_log/``,
``<head-home>/chat_live_logs/<session>.jsonl``), which exists precisely because
somebody needed a greppable projection of the transcripts. Re-derivation is the
whole cache-invalidation story: the scope is rebuilt from the mirror, and the
per-file digest memo is keyed on ``(path, size, mtime_ns)`` so a file that
CHANGED gets a new handle rather than serving the old one's bytes.

**This is the reachability rule the authorization model already states**, one
layer out: a caller may fetch only artifacts reachable from data its tier
already lets it read. A console device may read chats; a chat's declared media
is therefore in scope; a file that appears in no transcript is in no scope and is
refused :data:`REASON_UNKNOWN_HANDLE` — which is also, and not by coincidence,
the answer a probing caller gets for a digest it guessed.

Two bounds that are not the reachability rule, and are still enforced
--------------------------------------------------------------------

**Images only.** ``MEDIA:`` is a line the MODEL writes, so the reachability rule
alone would make "whatever the model typed" fetchable, and a model that typed
``MEDIA:~/.ssh/id_rsa`` would have written an exfiltration primitive. The
extension allowlist (:data:`IMAGE_EXTENSIONS`, the set
``gateway/platforms/api_server.py`` already delivers inline) is what makes that
unrepresentable: a handle only ever exists for a file whose extension is in the
set, so the namespace cannot contain a credential. It is deliberately NOT the
gateway's ``validate_media_delivery_path`` — that validator's recency window
(600 s) and cache-root allowlist are right for its question (an agent handing an
unvetted path to an upload) and wrong for this one, where yesterday's Stage-C
proof under an artifact directory is exactly what the caller is asking for and
would be refused. The consequence is recorded rather than hidden: non-image
media — video, PDF, archives — is NOT in the handle namespace at all. The
largest ``MEDIA:``-delivered artifact on this machine is a 1.1 GB MP4, which is
the strongest argument available that this is a decision and not an omission.

**A size cap, and it is not a new number.** :data:`MAX_FETCH_BYTES` is 5 MiB,
which is ``gateway/platforms/api_server.py``'s ``_MEDIA_DATA_URL_MAX_BYTES``
reused rather than re-decided — that constant answers *the same question about
the same protocol* (inline a ``MEDIA:`` file, base64, for a client that cannot
read local paths), and a second number would be a second policy on one lane.
Measured on this machine before it was adopted: 428 Stage-C screenshots, median
351,423 B, largest 2,146,781 B; the whole 175-file image corpus under the hermes
homes tops out at 2,722,628 B. So 5 MiB clears every real image with room, and
refuses the video — which is the refusal being right, not the cap being small.
No ranging is built, because nothing this machine has produced needs it; a
client is told the cap by name (:data:`REASON_ARTIFACT_TOO_LARGE` carries
``cap_bytes`` and ``size_bytes``) rather than left to infer it.

Cross-install media: a SECOND row kind, and only one of them has a path
---------------------------------------------------------------------

Stage P4 (ruling R-P3). A cross-install dispatch's reply is forged into install
A's chat carrying a ``MEDIA:`` line that names a path on install **B**. A holds
no bytes for it and can never hash it, so A cannot mint that handle — B does, at
reply time (:func:`mint_reply_media`), and the ``reference → handle`` map rides
the dispatch completion home (``dispatch_store.record_completion``'s ``media``
argument). What lands in A's scope is therefore a :class:`RemoteMediaArtifact`:
the handle B minted, the reference the transcript already shows, the peer that
holds the bytes, and **no path** — because there is no file on this disk to name
and a nullable path field would be an invitation to open one.

Two dataclasses rather than one with ``path: Path | None`` is that argument
expressed in the type: :func:`read_artifact_bytes` takes the local kind and only
the local kind, so "read the bytes of a row that has none" is not a branch
anybody can forget — it does not typecheck. A remote row is served by
``serve_rpc``'s proxy arm instead, which dials the peer, verifies the returned
bytes against the handle (free, because the handle IS the digest) and caches
them here by content address (:func:`write_cached_bytes`). The cache needs no
invalidation protocol for the same reason the handle needs no version: it names
BYTES.

**Local wins on a collision.** The same file on both installs mints the same
handle — that is what content addressing means — and :meth:`MediaScope.get`
answers with the local row, so a fetch this disk can answer never spends a peer
dial.

**Both bounds apply on both hops, unchanged.** The extension allowlist is
enforced by B when it mints and again by A when it folds a stored map into its
scope, because A must never take B's word for what kind of file a handle names;
the 5 MiB cap is checked by B's ``runtime``-side read, by A's fold, and by the
proxy against the bytes that actually arrive.
"""

__layer__ = "stores"
