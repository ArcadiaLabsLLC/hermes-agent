"""The serve's method tables: what a paired install, a channel credential and a device with Allow access off may
call, and the verbs only this install's own console may run. Membership tests, so a verb joins only by an edit with
its reason."""

from __future__ import annotations

__layer__ = "models"

__all__ = ["ACCESS_OFF_ANSWERS", "CHANNEL_METHOD_ALLOWLIST", "LOCAL_CONSOLE_METHODS", "PEER_METHOD_ALLOWLIST"]


#: **Exactly what a paired install may call on this one.** The
#: shortness is the design: Stage 6 proved an edge exists (``peer.ping``,
#: which answers "are you there" and touches nothing), Stage 7 lets that edge
#: carry ONE thing (``peer.agent_chat.execute``, a chat turn), Stage P4 lets it
#: carry the PICTURES that turn's own reply declared, and S2/S2b/S2c let it
#: carry what an operator can already see on the far machine — who is there
#: (``peer.roster.list``), what one thread said (``peer.thread.read``), and what
#: changed (``peer.announce``). Nothing on this list mutates a level, and
#: nothing on it writes a credential.
#:
#: **The third entry is Stage P4's widening (ruling R-P3) and this is its
#: reason.** ``peer.media.get`` is read-only, it takes a ``sha256:<64 hex>``
#: handle and nothing else, and its scope is this install's ordinary media scope
#: — the artifacts declared by chats a caller of this install may already read.
#: So it hands a paired install exactly what that install's own agent's reply
#: already told it about: B ran the turn, B's reply named the picture, and this
#: is B answering for the bytes behind a name B minted. Nothing new becomes
#: reachable; what changes is that the pointer resolves.
#:
#: What it deliberately is NOT: a browse. There is no ``peer.media.index``, so a
#: peer cannot enumerate this install's artifacts — it can only spend a handle
#: it was given, and a guessed one is ``unknown_handle`` like any other. That
#: asymmetry is the same one Stage 8 built the whole family on (the reference
#: travels out, never in), applied one boundary further: a peer never learns a
#: path and never learns what else exists.
#:
#: **The second entry is a deliberate widening and this comment is its reason.**
#: Canon 06's remote-connector table draws the line in a sentence — *agents
#: never mint or retire agents on another install; a remote OPERATOR does* — and
#: a chat turn is on the permitted side of it: install B runs one of its own
#: agents, in its own chat store, under its own admission rules, and the
#: operator at B sees the turn like any other inbound agent message. What stays
#: excluded is the whole of the level: no create, no retire, no office write, no
#: subscribe. Widening this set is one line in a diff on purpose, and this is
#: what that line is supposed to cost — a stated reason and a citation.
#:
#: An ALLOWLIST and not a tier, and the difference is what it does when the
#: registry grows. A tier comparison admits every future verb that happens to
#: declare the same word — so the day somebody registers a new ``read`` method,
#: every paired install on the LAN can call it, and nobody decided that. A
#: membership test admits nothing it was not edited to admit, which makes
#: widening the peer surface a visible line in a diff with a reason attached.
#:
#: The canon's exclusion therefore holds BY CONSTRUCTION rather than by a rule
#: about two names: ``runtime.agent.create`` and ``runtime.agent.retire`` are
#: not absent from this set because someone remembered to leave them out, they
#: are absent because everything is absent unless it is here. 06's table says
#: agents never mint or retire agents on another install; a test iterates the
#: whole registry against this set rather than naming those two, because a rule
#: pinned by two literals stops being pinned the moment a third verb arrives.
#: **The fourth entry is S2c's widening (R-IP12) and this comment is its
#: reason.** ``peer.announce`` is the only name here that WRITES, and what it
#: writes is the caller's own row in ``peers_cache.json`` — a file that gates
#: nothing, authenticates nobody, and is by construction unreachable from
#: ``verify_peer_proof``. It exists because the alternative to being TOLD is
#: polling: before it, a rename, a moved address, a rotated certificate and a
#: revocation on the far side were all discovered as the next call's failure,
#: by an agent that had already written the message.
#:
#: Three properties keep it from being a write into this install's trust. The
#: row is addressed by ``context.caller.peer_install_id`` and there is no
#: parameter that could name another install. Nothing it sets is consulted by
#: any credential path — an announced fingerprint becomes a rotation NOTICE
#: beside the pin, never the pin. And ``revoked_you`` is ONE-WAY: an announce
#: may set it, and only a trust write (a re-pair) clears it, so no install can
#: announce itself back into an edge this operator cut.
#:
#: **The fifth and sixth are S2b's, and they are reads** (R-IP9).
#: ``peer.roster.list`` answers "who is addressable on you", projected by B's
#: own workspace rules — so A never guesses at a scope only B can resolve. And
#: ``peer.thread.read`` answers with the tail of ONE thread the caller was
#: already handed the session id for: it is the read half of a pointer this
#: install's own dispatch delivery has been printing since Stage 7, which until
#: now resolved to nothing on the machine that received it.
#:
#: Both are narrow in the same way ``peer.media.get`` is: no enumeration, no
#: browse, nothing reachable that the caller was not already told about. A
#: roster is scoped to one workspace; a thread read requires the ``target`` as
#: well as the ``session_id`` and applies the SAME lane guard the local
#: ``agent_chat_open`` applies, so a session id that is not part of that
#: teammate's chat lane is ``foreign_session`` here exactly as it is there.
#:
#: **The seventh is D1.07's** (``peer.agent_chat.cancel``): the execute's Stop.
#: It reaches only a turn the CALLER's own execute started — the receipt scope
#: carries the install the transport proved — so it widens nothing an execute
#: did not already grant.
PEER_METHOD_ALLOWLIST: frozenset[str] = frozenset(
    {
        "peer.ping",
        "peer.agent_chat.execute",
        "peer.agent_chat.cancel",
        "peer.media.get",
        "peer.announce",
        "peer.roster.list",
        "peer.thread.read",
    }
)

#: **Verbs whose authority is a KIND and not a strength** — the machine owner at
#: this install's own console, and nobody else, however strong their credential
#: (plan WS4 / ruling R-W1, ``archive/instant-workspace-switching.md``).
#:
#: Why a set and not a tier. The two scope-pointer verbs
#: (``runtime.workspace.use`` / ``runtime.realm.use``) park THIS install's
#: active realm/workspace — the two scalars every local surface reads to decide
#: what it is looking at. R-B's sentence is that a remote cockpit holds its own
#: scope and cannot park the harness, and the tier vocabulary cannot say that:
#: there are two words, the verb is plainly a level-adjacent write so it declares
#: ``console``, and :func:`authorize_call`'s device arm is an EQUALITY — so a
#: device paired at ``console`` (which R11 explicitly contemplates: "a paired
#: console device may chat") would compare equal and be allowed to move the
#: desktop operator's scope out from under them mid-session. The tier is right
#: about STRENGTH and silent about KIND, and this is the kind.
#:
#: **The plan's own sentence was imprecise here and this comment is the
#: correction** (recorded 2026-09-01, WS4 field notes): the survey wrote that
#: the device arm's equality alone refuses a device caller. It refuses a ``read``
#: device; it does not refuse a ``console`` one. Enforcing R-B needed this set.
#:
#: A membership test for the same reason :data:`PEER_METHOD_ALLOWLIST` is one:
#: it admits — here, RESTRICTS — nothing it was not edited to name, so a future
#: ``console`` verb does not silently join, and widening or narrowing this door
#: is a visible line in a diff with a reason attached.
#: **S2d adds three, and they are a different KIND of fact from the first two.**
#: The scope pointers are refused to a remote caller because parking THIS
#: install's scope is the desktop operator's move; the peer-directory verbs are
#: refused because the directory is the operator's own MAP OF THEIR NETWORK —
#: which machines they have paired, what those machines are called, and the
#: addresses they answer at. A console-tier phone is a real caller with a real
#: credential and has no business with that map, and the tier vocabulary cannot
#: say so: two words, both about strength, and this is about kind.
#:
#: ``runtime.gateway.peers.roster`` is here for a second reason as well: it
#: DIALS another machine on the caller's behalf, so admitting a remote caller
#: would let a paired device spend this install's peer credential.
LOCAL_CONSOLE_METHODS: frozenset[str] = frozenset(
    {
        "runtime.workspace.use",
        "runtime.realm.use",
        # What this computer's account may publish, as its own Eternia read it: a device or a peer that could say it
        # would grant itself the right.
        "runtime.realm.rights.set",
        "runtime.realm.rights.get",
        "runtime.gateway.peers.subscribe",
        "runtime.gateway.peers.list",
        "runtime.gateway.peers.roster",
        # Repo slots (build plan §3.4): verbs that write THIS machine's fill —
        # its checkout paths, its environment, its own accounting row. A paired console
        # device may read a workspace's slots; it never binds the operator's disk.
        "runtime.workspace.slot.bind",
        "runtime.workspace.slot.unbind",
        "runtime.workspace.slot.env.set",
        "runtime.workspace.slots.report",
        # Phase B (row H11): Clone and a recipe command step SPAWN on this machine.
        "runtime.workspace.slot.clone",
        "runtime.workspace.recipe.run_step",
        # MC-PHONE-FILES-A-PHONE-KEEPS-PROJECT-FOLDERS-IN-ITS-NAMESPACE: Create makes a folder on THIS machine.
        "runtime.workspace.slot.create",
        # MC-PHONE-FILES-GIT-STATUS-AND-DIFF-ON-A-PHONE-PROJECT-FOLDER: git status and a diff on a folder named by its
        # path on THIS device — the device's own Eternia only; a paired caller never names this disk.
        "runtime.files.status",
        "runtime.files.diff",
        "runtime.files.keys",
        # a platform bot token is a secret of THIS runtime; a paired device
        # on this account may let people in, never write or clear the token.
        "runtime.messaging.token.set",
        "runtime.messaging.token.clear",
        "runtime.messaging.bot.remove",  # it clears the token
        # RT-EVERY-ACTION-ETERNIA-SENDS-HAS-A-TYPED-CALL-ON-THE-RUNNING-HERMES: the typed twins of the argv
        # verbs Eternia ran as a local child are no wider than that child. Archive and delete remove a
        # workspace the desktop operator may be standing in (Eternia marks them localOnly).
        "runtime.workspace.archive",
        "runtime.workspace.delete",
        # This machine's own LAN listen address and port: the desktop operator's network, never a
        # paired device's (the peer-directory verbs above are refused for the same reason).
        "runtime.gateway.listen.set",
        "runtime.gateway.listen.subscribe",
        # "Allow access" (RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-…): whether your devices may use
        # this machine is this machine's own Eternia's decision; a device that could set it could let itself in.
        "runtime.gateway.access.set",
        # RT-PETS-PAIRING-GATEWAY-ID-AND-UNPAIR-HAVE-THEIR-OWN-CALLS-ON-THE-RUNNING-HERMES (review w1118a.77): pairing
        # and unpairing write the operator's network map (its paired devices included), and ``gateway id``'s answer
        # carries the store root path.
        # A tier alone would let a paired console-tier device pair or unpair this install.
        # ``attach`` starts this root's session owner and mints a host ticket for it: the machine owner's alone.
        "runtime.gateway.attach",
        "runtime.gateway.stop_other",
        # Names places on this machine's disk.
        "runtime.engines.in_use",
        # Which code this machine's programs hold: its own profiler's, nobody's from outside.
        "runtime.loaded_code",
        "runtime.jobs.record",
        # Mints the token a turn's shell acts with: only this machine's own session owner asks for one.
        "runtime.gateway.turn_chat",
        "runtime.gateway.turn_token",
        # Its answer is the local model server's address and key: only this machine's own session owner asks.
        "runtime.local_llama.lend",
        "runtime.gateway.devices.list",
        "runtime.gateway.devices.remove",
        "runtime.gateway.id",
        "runtime.gateway.introduce",
        "runtime.gateway.peers.join",
        # A desktop repair that rewrites this machine's installed skill copies, and the operator's own
        # agent map (Eternia marks both localOnly).
        "runtime.harness.skills.sync",
        # They write, or settle a difference of, the skills of whoever sits at this machine.
        "runtime.realm.skills.settle",
        "runtime.realm.skills.put_back",
        # "I looked, this is no password or key", said of a file on this machine that is about to leave it.
        "runtime.realm.files.looked",
        "runtime.flow.apply",
        # The offers, accepts and grants between a phone and a computer: only this install's owner reads them.
        "runtime.gateway.reverse.lanes",
        # The grant (MC-PHONE-DRIVEN-A-PHONE-LETS-…): the phone's owner grants and revokes, the
        # computer's Eternia accepts and declines. ``offer``, ``withdraw`` (the phone's switch off,
        # RT-FU-A-PHONES-REVOKE-TELLS-THE-COMPUTER-SO-IT-DROPS-ITS-ACCEPT) and ``held`` (what the computer
        # holds from that phone, RT-FU-YOUR-PHONE-OFFERS-AGAIN-TO-A-COMPUTER-THAT-NO-LONGER-HOLDS-ITS-GRANT)
        # are NOT here: a paired device sends them, read tier, answered only as that authenticated device.
        # ``reoffer`` (the phone re-sends its grant when the computer lost it) is the phone owner's, like ``grant``.
        "runtime.gateway.reverse.grant",
        "runtime.gateway.reverse.reoffer",
        "runtime.gateway.reverse.revoke",
        "runtime.gateway.reverse.accept",
        "runtime.gateway.reverse.decline",
        # Two phones of one account: the one lets the other in by a code, the other shows it.
        "runtime.gateway.reverse.introduce",
        "runtime.gateway.reverse.join",
        # The call between this engine and one of your other devices' (hermes row
        # RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST): only this
        # install's owner dials, hangs up or reads it; the dial carries its own credential on the far device.
        "runtime.gateway.call.dial",
        "runtime.gateway.call.hangup",
        "runtime.gateway.call.calls",
        # The phone's listener for the call (RT-ACCOUNT-ONLY-YOUR-COMPUTER-CAN-OPEN-THE-CALL-TO-YOUR-PHONE-WHILE-
        # ETERNIA-IS-IN-FRONT): only the phone's own Eternia opens or closes it, never a device it admits.
        "runtime.gateway.call.listen",
        "runtime.gateway.call.unlisten",
        # This device's own agents and chats, packed for its owner's computer and taken back: whole chats leave, and
        # agents are written, so only its own Eternia asks.
        "runtime.device_copy.pack",
        "runtime.device_copy.give",
        "runtime.device_copy.take",
        "runtime.device_copy.bring_back",
        "runtime.device_copy.clear",
    }
)

#: **What a device or peer is still answered while "Allow access" is off** (hermes row
#: ``RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-STAYS-REACHABLE-BUT-LETS-NONE-OF-YOUR-DEVICES-USE-IT``,
#: owner 2026-11-23 "discovery and allowing pairing are different things though"). Off refuses USE, never
#: reach: a phone still offers and withdraws its own agents to this computer and asks what it holds of
#: them (``held``: only that phone's own grant ids; they are the phone's, and read nothing else here), and a peer still learns this install is there and what it is called. Every other
#: verb is refused ``access_off`` by :func:`_access_arm`. A membership test: a verb joins only by an edit.
ACCESS_OFF_ANSWERS: frozenset[str] = frozenset(
    {
        "runtime.gateway.reverse.offer",
        "runtime.gateway.reverse.withdraw",
        "runtime.gateway.reverse.held",
        "peer.ping",
        "peer.announce",
    }
)


#: **Exactly what a ``channel`` credential may call** — the chat verbs, and nothing else: no
#: read verb either (a bot has no business with the office core, another instance's history or
#: the subscribe lanes), so the arm sits before the read-tier opening for the peer arm's reason.
#: A membership test: a future verb joins only by an edit here.
CHANNEL_METHOD_ALLOWLIST: frozenset[str] = frozenset(
    {
        "runtime.channel.message",
    }
)
