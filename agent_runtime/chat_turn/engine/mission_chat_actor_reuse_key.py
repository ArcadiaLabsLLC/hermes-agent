"""The resident actor's reuse key: one turn's identity inputs composed once, then folded into one digest.

Holds :data:`PROMPT_CONTRACT_REVISION`, :func:`mission_chat_runtime_signature_components` (the flat
composition), :func:`mission_chat_runtime_signature_from_components` (the one fold),
:func:`mission_chat_runtime_signature_digests` (one digest per component) and
:func:`mission_chat_runtime_signature` (the composite, public for the prewarm).

Pinned semantics (do not "tidy" these)
--------------------------------------
* **The reuse key is a function of actor IDENTITY, never of row liveness — and
  never of ambient process state.** :func:`mission_chat_runtime_signature` folds
  the persona, the instance, the permission answer and the runtime config
  through explicit field allowlists (:data:`identity.PERSONA_IDENTITY_FIELDS`,
  :data:`identity.INSTANCE_IDENTITY_FIELDS`, :data:`_ACTOR_PERMISSION_FIELDS`,
  :data:`identity.ACTOR_CONFIG_IDENTITY_FIELDS`) rather than hashing the whole record or
  the whole document. See those constants for the live receipt that forced each.
  It is PUBLIC because
  :mod:`agent_runtime.chat_turn.warmup.persona_chat_actor_prewarm` must compute the SAME key
  (not an equal one) when it builds a chat's resident actor ahead of the first
  turn — see its docstring.
* **A rebuild NAMES the input that moved.** The signature is composed once as a
  flat dict (:func:`mission_chat_runtime_signature_components`) and folded two
  ways: ``sha256`` of the whole thing is the reuse key, and one digest per
  component (:func:`mission_chat_runtime_signature_digests`) rides with it to
  ``PersonaChatRuntimeRegistry.acquire``. A key that refuses to match therefore
  reports ``resident_rebuild_component_<name>`` per moved component instead of
  only ``resident_rebuild_runtime_signature_changed``. NAMES only — the digests
  are one-way and no value is ever emitted, because the components include
  prompt- and policy-adjacent material (``surface_prompt_sha256``, the tool
  contract) and "which one moved" is the whole diagnostic.
"""

from __future__ import annotations

import hashlib
from typing import Any, Mapping

from agent_runtime.chats import persona_chat_identity as identity
from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers

__layer__ = "lanes"

__all__ = [
    "PROMPT_CONTRACT_REVISION",
    "mission_chat_runtime_signature",
    "mission_chat_runtime_signature_components",
    "mission_chat_runtime_signature_digests",
    "mission_chat_runtime_signature_from_components",
]

#: The prompt-contract revision folded into the runtime signature. A resident
#: actor is reusable only while every prompt/provider/tool input is identical,
#: and this constant is how a deliberate change to the CONTRACT (rather than to
#: any one input) invalidates every resident actor at once.
PROMPT_CONTRACT_REVISION = "mc-chat-continuity-v1"


def mission_chat_runtime_signature_components(
    *,
    persona: Any,
    instance: Any,
    config: Any,
    session_id: str,
    session_model_config: dict[str, Any],
    model_selection: dict[str, Any],
    workspace_agents_receipt: dict[str, Any] | None,
    surface_prompt: str,
    resolvers: MissionChatTurnResolvers,
) -> dict[str, Any]:
    """The reuse key's COMPONENTS, before they are folded into one digest.

    Public for the same reason ``chat_lane_bundle.chat_lane_bundle_key_material``
    is: a digest is unreadable evidence. When ``acquire`` refuses to reuse an
    actor, the only useful question is WHICH input moved, and that cannot be
    answered from the composite. :func:`mission_chat_runtime_signature` is
    exactly ``sha256(this)``; :func:`mission_chat_runtime_signature_digests`
    turns it into the per-component map a rebuild diffs.

    Every value here is either an id, a bounded scalar, or already a hash —
    config objects are HASHED before inclusion rather than embedded, so neither
    this dict nor the digests taken from it can become an observability channel
    for prompt/config text.
    """

    return {
        "persona_revision": identity.identity_revision(persona, identity.PERSONA_IDENTITY_FIELDS),
        "instance_revision": identity.identity_revision(instance, identity.INSTANCE_IDENTITY_FIELDS),
        "root": session_id,
        "root_model_config_revision": identity.identity_revision(
            session_model_config, identity.SESSION_MODEL_CONFIG_IDENTITY_FIELDS
        ),
        "provider": model_selection.get("effective_provider"),
        "model": model_selection.get("effective_model"),
        "api_mode": model_selection.get("effective_api_mode")
        or getattr(persona, "api_mode", None),
        "reasoning_effort": model_selection.get("effective_reasoning_effort"),
        "profile": getattr(persona, "hermes_profile", None),
        # STAYS, and may not be dropped: the actor is CONSTRUCTED from these two
        # lists (``operator_turn_runtime._enabled_toolsets_for_run`` /
        # ``_blocked_tool_names_for_run``) and
        # ``_prepare_resident_persona_chat_agent`` does not re-apply them on
        # reuse — it refreshes callbacks, the cache scope and the iteration cap
        # and nothing else. A resident actor whose tool surface moved is stale,
        # so a rebuild here is correct behaviour, not churn.
        "tool_contract": resolvers.tool_contract(persona, session_id=session_id),
        "permissions": identity.actor_permission_identity(
            resolvers.permission_state(persona, session_id=session_id)
        ),
        # The config's ACTOR-IDENTITY projection, never the loaded document: the
        # document is ambient (another thread's profile binding decides which
        # file it is) and everything in it that reaches a constructed actor is
        # already stated, resolved, by a component above. See
        # ``identity.ACTOR_CONFIG_IDENTITY_FIELDS`` and the 2026-08-23T21:38:29Z receipt.
        "relevant_config_revision": identity.identity_revision(
            config, identity.ACTOR_CONFIG_IDENTITY_FIELDS
        ),
        "workspace_agents": workspace_agents_receipt,
        "surface_prompt_sha256": hashlib.sha256(
            str(surface_prompt or "").encode("utf-8")
        ).hexdigest(),
        "runtime_root": resolvers.store_root(),
        "chat_head": resolvers.chat_head(instance),
        "prompt_contract_revision": PROMPT_CONTRACT_REVISION,
    }


def mission_chat_runtime_signature_from_components(
    components: Mapping[str, Any],
) -> str:
    """Fold composed components into the composite reuse key.

    The ONE fold. Both callers that need the key compose the components first
    (the turn builder, so it can keep the digests; the prewarm, for the same
    reason) and would otherwise each spell the hash themselves — which is the
    drift :func:`mission_chat_runtime_signature` already exists to prevent, one
    level down.
    """

    return identity.revision_hash(dict(components))


def mission_chat_runtime_signature_digests(
    components: Mapping[str, Any],
) -> dict[str, str]:
    """One digest per component — the map a rebuild diffs to NAME what moved.

    Names only ever leave this map as names: the digests are one-way, and the
    receipt that consumes them (``PersonaChatRuntimeRegistry.acquire``) emits
    component NAMES and never values. ``surface_prompt_sha256`` and the tool
    contract are prompt- and policy-adjacent, and "which component moved" is the
    whole diagnostic — "what it moved to" is not.
    """

    return {str(name): identity.revision_hash(value) for name, value in components.items()}


def mission_chat_runtime_signature(
    *,
    persona: Any,
    instance: Any,
    config: Any,
    session_id: str,
    session_model_config: dict[str, Any],
    model_selection: dict[str, Any],
    workspace_agents_receipt: dict[str, Any] | None,
    surface_prompt: str,
    resolvers: MissionChatTurnResolvers,
) -> str:
    """Reuse key for a resident actor: identical inputs ⇒ reusable actor.

    Config objects are HASHED before inclusion rather than embedded, so the
    signature can never become an observability channel for prompt/config text.

    The persona and instance contribute their ACTOR-IDENTITY projection, not
    their whole row — see :data:`identity.PERSONA_IDENTITY_FIELDS` /
    :data:`identity.INSTANCE_IDENTITY_FIELDS` and the 2026-08-23T14:45:14Z receipt
    recorded there. The chat permission answer contributes the same way — see
    :data:`_ACTOR_PERMISSION_FIELDS` and the 2026-08-23T19:03Z receipt. So does
    the runtime config — see :data:`identity.ACTOR_CONFIG_IDENTITY_FIELDS` and the
    2026-08-23T21:38:29Z receipt.

    PUBLIC because a second caller now needs the SAME key rather than an equal
    one: :mod:`agent_runtime.chat_turn.warmup.persona_chat_actor_prewarm` builds a chat's
    resident actor before its first turn arrives, and a pre-built actor whose
    signature does not BYTE-MATCH the next turn's is discarded by
    ``PersonaChatRuntimeRegistry.acquire`` — which would make the prewarm pure
    cost. Re-deriving the composition there (rather than calling this) is
    exactly the drift this export exists to make impossible; the prewarm's job
    is only to reproduce the INPUTS.
    """

    return mission_chat_runtime_signature_from_components(
        mission_chat_runtime_signature_components(
            persona=persona,
            instance=instance,
            config=config,
            session_id=session_id,
            session_model_config=session_model_config,
            model_selection=model_selection,
            workspace_agents_receipt=workspace_agents_receipt,
            surface_prompt=surface_prompt,
            resolvers=resolvers,
        )
    )
