"""The mission-chat turn's observability row: ``mission_chat_prompt_observability``.

Separate because it is the chat lane's one entry point into this package and
composes every store and policy module below it. The row is built by
:class:`MissionChatObservability`, one method per section of the row it writes.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from .agent_files import WorkspaceFiles
from .context_files import (
    _attach_context_file_prompt_contributions,
    _mission_chat_identity_prompt_chars,
    _mission_chat_identity_prompt_content,
    _mission_chat_operative_rules_chars,
    _mission_chat_operative_rules_content,
    _profile_context_files,
    _soul_overlay_prompt_chars,
)
from .safe_views import (
    _chat_history_context,
)
from .skills_context import _chat_metadata, _skill_profile_context, available_skills_context
from .skills_resolver import (
    _SkillObservabilityResolver,
    _accessible_skills_context,
    _installed_skill_catalog,
)
__layer__ = "lanes"
__all__ = [
    "MissionChatObservability",
    "mission_chat_prompt_observability",
]


def mission_chat_prompt_observability(**request: Any) -> dict[str, Any]:
    """Build redaction-safe prompt/context observability for Mission Control.

    This intentionally reports prompt layers and file provenance, not raw secret
    config values. Context files get hashes and short previews only when their
    filenames are known prompt/memory files. The keyword arguments are
    :class:`MissionChatObservability`'s fields.
    """

    return MissionChatObservability(**request).build()


def _safe_workspace_receipt(receipt: Any) -> dict[str, Any] | None:
    """A detached copy of the workspace receipt with every ``preview`` dropped, or None.

    The receipt builders already pop previews; this keeps the row from ever carrying
    file text even if a future receipt forgets (preview is operator content, never a field).
    """

    if not isinstance(receipt, dict):
        return None

    def scrub(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(k): scrub(v) for k, v in value.items() if k != "preview"}
        if isinstance(value, (list, tuple)):
            return [scrub(item) for item in value]
        return value

    return scrub(receipt)


def _mission_chat_memory_loaded(persona: Any) -> bool:
    """Whether the mission-chat lane loads this persona's bound-profile memory.

    Mirrors ``GPTPersonaRuntime.mission_chat_reply`` (skip_memory is gated on
    ``include_profile_memory``); kept here so the observability report reflects
    the real prompt flag instead of a hardcoded assumption."""
    return bool(getattr(persona, "include_profile_memory", False))


@dataclass
class MissionChatObservability:
    """One mission-chat turn's observability row, built in the phases of the row it writes.

    The init fields are :func:`mission_chat_prompt_observability`'s keyword
    arguments. :meth:`build` runs :meth:`bind` (identity, context id, the skill
    name lists), :meth:`skills` (the skill rows under the profile binding, with
    the Stage 6 sub-spans), :meth:`attribute_context_files` (the per-file
    in-prompt contribution) and then :meth:`row`; each phase fills the fields
    the next one reads.
    """

    persona: Any
    persona_instance_id: str | None = None
    session_id: str | None = None
    goal_id: str | None = None
    session_db: Any | None = None
    #: The assigned slots' and the workspace's files: the loaded ones are ``context_files`` rows, and the receipt says
    #: for every slot which file loaded and why the other did not (RT-SLOT-RECEIPTS-IN-PROMPT-CONTEXT).
    workspace: WorkspaceFiles = field(default_factory=WorkspaceFiles)
    situational_hud: dict[str, Any] | None = None
    instance_skill_overrides: Iterable[str] | None = None
    skill_resolver: _SkillObservabilityResolver | None = None

    # bind()
    persona_id: str = field(init=False)
    profile: str = field(init=False)
    context_id: str = field(init=False)
    history: list[Any] = field(init=False)
    chat: dict[str, Any] = field(init=False)
    override_names: set[str] = field(init=False)
    # skills()
    accessible_skills: Any = field(init=False)
    available_skills: Any = field(init=False)
    skill_manifest_hash: str = field(init=False)
    # attribute_context_files()
    context_files: list[dict[str, Any]] = field(init=False)
    soul_prompt_chars: int | None = field(init=False)
    memory_loaded: bool = field(init=False)

    def build(self) -> dict[str, Any]:
        self.bind()
        self.skills()
        self.attribute_context_files()
        return self.row()

    def bind(self) -> None:
        persona = self.persona
        self.persona_id = _safe_persona_id(getattr(persona, "id", None))
        self.profile = safe_assignment_token(getattr(persona, "hermes_profile", None)) or self.persona_id
        self.context_id = "ctx_" + hashlib.sha256(
            "|".join(
                str(item or "")
                for item in (
                    self.persona_id,
                    self.persona_instance_id,
                    self.session_id,
                    self.goal_id,
                    *(row.get("sha256") for row in self.workspace.loaded),
                )
            ).encode("utf-8", errors="replace")
        ).hexdigest()[:16]
        self.history = _chat_history_context(session_db=self.session_db, session_id=self.session_id)
        self.chat = _chat_metadata(session_db=self.session_db, session_id=self.session_id)
        from agent_runtime.skills import skill_pointers

        # The names the instance's override pointers name (the rows are keyed by skill name).
        self.override_names = {pointer.skill for pointer in skill_pointers(self.instance_skill_overrides)}

    def skills(self) -> None:
        skill_profile_context = _skill_profile_context(self.persona)
        self.skill_resolver = self.skill_resolver or _SkillObservabilityResolver()
        from agent_runtime.skills import skill_pointer_scope, skill_pointers

        with skill_profile_context, skill_pointer_scope(skill_pointers(getattr(self.persona, "skills", None))):
            self._skill_rows()
        self.skill_manifest_hash = hashlib.sha256(
            json.dumps(
                {
                    "assigned": self.accessible_skills,
                    "available": self.available_skills,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

    def _skill_rows(self) -> None:
        persona, skill_resolver = self.persona, self.skill_resolver
        assert skill_resolver is not None
        skill_cache_key = (
            self.profile,
            self.persona_id,
            tuple(str(item) for item in (getattr(persona, "skills", None) or [])),
            tuple(sorted(self.override_names)),
        )
        cached_skill_rows = skill_resolver.skill_context(skill_cache_key)
        if cached_skill_rows is not None:
            self.accessible_skills, self.available_skills = cached_skill_rows
            return
        installed_names = [
            safe_assignment_token(item.get("name"))
            for item in _installed_skill_catalog()
            if isinstance(item, dict) and safe_assignment_token(item.get("name"))
        ]
        # The installed catalog's names, resolved by root search; the persona's pointers resolve in their own
        # folders (``_accessible_skills_context``).
        skill_resolver.resolve(installed_names)
        self.accessible_skills = _accessible_skills_context(
            persona,
            self.profile,
            instance_override_names=self.override_names,
            skill_resolver=skill_resolver,
        )
        self.available_skills = available_skills_context(
            accessible_skills=self.accessible_skills,
            skill_resolver=skill_resolver,
        )
        skill_resolver.remember_skill_context(
            skill_cache_key,
            accessible_skills=self.accessible_skills,
            available_skills=self.available_skills,
        )

    def attribute_context_files(self) -> None:
        # Per-item in-prompt attribution — the parts reachable at THIS pre-turn
        # seam. Runtime identity and operator-channel rules are separate typed
        # layers; soul/memory continue to ride their provenance file rows so token
        # accounting has one owner and never double-counts.
        # SOUL.md gets its pasted-part chars (a workspace file's row has its own); config.yaml
        # gets a deliberate 0. .skills_prompt_snapshot.json is attached post-turn.
        self.soul_prompt_chars = _soul_overlay_prompt_chars(self.persona)
        self.memory_loaded = _mission_chat_memory_loaded(self.persona)
        self.context_files = _profile_context_files(self.profile)
        _attach_context_file_prompt_contributions(
            self.context_files,
            soul_chars=self.soul_prompt_chars,
            memory_loaded=self.memory_loaded,
        )
        self.context_files += [row for row in self.workspace.loaded if row.get("path")]

    @property
    def soul_loaded(self) -> bool:
        return self.soul_prompt_chars is not None

    @property
    def display_name(self) -> str:
        return safe_assignment_text(getattr(self.persona, "display_name", None), limit=120) or self.persona_id

    @property
    def hud_loaded(self) -> bool:
        return bool(isinstance(self.situational_hud, dict) and self.situational_hud)

    def row(self) -> dict[str, Any]:
        return {
            **self._identity_fields(),
            "prompt_layers": [
                *self._core_layers(),
                *self._persona_layers(),
                *self._session_layers(),
                *self._context_layers(),
            ],
            **self._skill_fields(),
            **self._turn_fields(),
        }

    def _identity_fields(self) -> dict[str, Any]:
        chat, situational_hud = self.chat, self.situational_hud
        return {
            "context_id": self.context_id,
            "prompt_mode": "normal_hermes_profile_chat",
            "persona_id": self.persona_id,
            "persona_instance_id": safe_assignment_token(self.persona_instance_id),
            "profile": self.profile,
            "display_name": self.display_name,
            "role": safe_assignment_token(getattr(self.persona, "role", None)) or "agent",
            "session_id": safe_assignment_text(self.session_id, limit=200),
            "chat_id": chat.get("id"),
            "chat_title": chat.get("title"),
            "chat_name": chat.get("name"),
            "chat": chat,
            "goal_id": safe_assignment_token(self.goal_id),
            # The full runtime situational HUD (runtime · scope · mission · lane ·
            # roster · mission_hud) — the single projection the operator's runtime
            # HUD strip and the agent's mission-chat turn both render, so operator
            # and agent share one view. Empty until threaded (snapshot path); the
            # chat lane feeds the same projection into the model. See runtime_hud.py.
            "situational_hud": situational_hud if isinstance(situational_hud, dict) else {},
            "prompt_stack_schema_version": 2,
        }

    def _core_layers(self) -> list[dict[str, Any]]:
        runtime_identity_content = _mission_chat_identity_prompt_content(self.persona)
        runtime_identity_chars = _mission_chat_identity_prompt_chars(self.persona)
        return [
            {
                "name": "Hermes core prompt",
                "kind": "system_core",
                "status": "loaded_by_profile_runner",
                "summary": "Universal Hermes identity fallback, tool guidance, skills index, environment guidance, and model/session metadata.",
                "owner": "hermes",
                "group": "hermes_core",
                "order": 10,
                "injection_location": "system_stable",
                "included": True,
                "token_attribution": "residual",
            },
            {
                "name": "Runtime identity",
                "kind": "runtime_identity",
                "status": "loaded",
                "summary": f"Identifies this channel as {self.display_name}, names its Mission Control persona id, and prevents self-relay.",
                "owner": "mission_control",
                "group": "mission_control_persona",
                "order": 20,
                "injection_location": "system_context",
                "included": True,
                "token_attribution": "direct",
                **(
                    {"content": runtime_identity_content}
                    if runtime_identity_content is not None
                    else {}
                ),
                **(
                    {
                        "chars": runtime_identity_chars,
                        "token_estimate": runtime_identity_chars // 4,
                    }
                    if runtime_identity_chars is not None
                    else {}
                ),
            },
        ]

    def _persona_layers(self) -> list[dict[str, Any]]:
        profile, soul_loaded, soul_prompt_chars = self.profile, self.soul_loaded, self.soul_prompt_chars
        soul_row = next((row for row in self.context_files if row.get("name") == "SOUL.md"), None)
        operator_rules_content = _mission_chat_operative_rules_content()
        operator_rules_chars = _mission_chat_operative_rules_chars()
        return [
            {
                "name": "Profile SOUL",
                "kind": "profile_soul",
                "status": "loaded" if soul_loaded else "not_configured",
                "summary": (
                    f"Durable identity and voice from the {profile} Hermes profile."
                    if soul_loaded
                    else f"No SOUL overlay resolved for the {profile} Hermes profile."
                ),
                "owner": "profile",
                "group": "mission_control_persona",
                "order": 30,
                "injection_location": "system_context",
                "included": soul_loaded,
                "token_attribution": "context_file",
                "source_context_file": "SOUL.md",
                **(
                    {
                        "source_path": soul_row.get("path"),
                        "source_sha256": soul_row.get("sha256"),
                        "source_prompt_token_estimate": soul_prompt_chars // 4,
                    }
                    if soul_loaded and soul_prompt_chars is not None and isinstance(soul_row, dict)
                    else {}
                ),
            },
            {
                "name": "Operator-channel rules",
                "kind": "operator_channel_rules",
                "status": "loaded",
                "summary": "Mission Control behavior for real tool use, permissions, clarification, goals, agent threads, and anti-fabrication.",
                "owner": "mission_control",
                "group": "mission_control_persona",
                "order": 40,
                "injection_location": "system_context",
                "included": True,
                "token_attribution": "direct",
                **(
                    {"content": operator_rules_content}
                    if operator_rules_content is not None
                    else {}
                ),
                **(
                    {
                        "chars": operator_rules_chars,
                        "token_estimate": operator_rules_chars // 4,
                    }
                    if operator_rules_chars is not None
                    else {}
                ),
            },
        ]

    def _session_layers(self) -> list[dict[str, Any]]:
        return [
            *(
                {
                    "name": f"Workspace instructions: {row['label']}",
                    "kind": "workspace_context",
                    "status": row.get("status", "unknown"),
                    "summary": "Loaded from the agent's folders and its workspace.",
                    "owner": "workspace",
                    "group": "session_context",
                    "order": 50,
                    "injection_location": "system_context",
                    "included": row["prompt_included"],
                    # A file's size is its context-file row's; the workspace's guidance has no file.
                    **({"token_attribution": "context_file", "source_context_file": row["name"],
                        "source_path": row["path"], "source_sha256": row.get("sha256")} if row.get("path") else
                       {"token_attribution": "direct", "chars": row["prompt_chars"],
                        "token_estimate": row["prompt_token_estimate"]}),
                }
                for row in self.workspace.loaded
            ),
        ]

    def _context_layers(self) -> list[dict[str, Any]]:
        memory_loaded, history, hud_loaded = self.memory_loaded, self.history, self.hud_loaded
        return [
            {
                "name": "Profile memory",
                "kind": "profile_context",
                "status": "loaded" if memory_loaded else "skipped",
                "summary": (
                    "Profile MEMORY.md / USER.md loaded (persona opts in via include_profile_memory)."
                    if memory_loaded
                    else "Profile memory skipped; this persona does not opt into its bound profile's memory."
                ),
                "owner": "profile",
                "group": "profile_context",
                "order": 70,
                "injection_location": "system_volatile",
                "included": memory_loaded,
                "token_attribution": "context_file",
                # Its bytes are attributed via the MEMORY.md / USER.md context-file
                # rows; no per-layer estimate here so the launcher never double-counts.
            },
            {
                "name": "Chat history context",
                "kind": "conversation",
                "status": "loaded" if history else "empty",
                "summary": f"{len(history)} prior redaction-safe chat message(s) supplied before this turn.",
                "owner": "conversation",
                "group": "runtime_context",
                "order": 80,
                "injection_location": "conversation_history",
                "included": bool(history),
                "token_attribution": "history_rows",
            },
            {
                "name": "Runtime Situation HUD",
                "kind": "situational_hud",
                "status": "loaded" if hud_loaded else "empty",
                "summary": (
                    "Live runtime, scope, mission, lane, and roster state added to the operator's user turn."
                    if hud_loaded
                    else "No runtime situation resolved for this turn."
                ),
                "owner": "mission_control",
                "group": "runtime_context",
                "order": 90,
                "injection_location": "user_turn",
                "included": hud_loaded,
                "token_attribution": "final_model_input",
                # Its bytes ride in the operator user-turn message
                # (``final_model_input`` messages), so this layer carries no
                # per-layer token estimate — the launcher already counts them via
                # that message and would otherwise double-count the HUD.
            },
        ]

    def _skill_fields(self) -> dict[str, Any]:
        return {
            "context_files": self.context_files,
            # The Context peek shows which slot file loaded and why.
            "workspace_context_receipt": _safe_workspace_receipt(self.workspace.receipt),
            "used_skills": [],
            "skill_manifest_hash": self.skill_manifest_hash,
            # C1 RECORD-ONCE (2026-07-17): the built row carries ONE copy of each
            # fact — the pre-C1 alias keys (``skills_catalog`` ≡ available_skills,
            # ``skills`` ≡ accessible_skills) are DELETED, no compat emission
            # (ruling 0). Readers were audited and retargeted to the canonical two;
            # an old row's alias keys are not read.
            "accessible_skills": self.accessible_skills,
            "available_skills": self.available_skills,
            "chat_history_context": self.history,
        }

    def _turn_fields(self) -> dict[str, Any]:
        persona = self.persona
        return {
            "prompt_flags": {
                "skip_context_files": not bool(getattr(persona, "include_core_context_files", False)),
                "skip_memory": not _mission_chat_memory_loaded(persona),
                # Legacy profile-runner flag: this lane does not ask Hermes core to
                # substitute SOUL as its base identity. The independently assembled
                # profile_soul layer below is the authoritative overlay signal.
                "load_soul_identity": False,
                "soul_overlay_loaded": self.soul_loaded,
                "profile_memory_loaded": self.memory_loaded,
                "surface_prompt_blank": True,
                "workspace_agents_injected": bool(self.workspace.loaded),
            },
            "redaction": {
                "status": "safe",
                "notes": [
                    "Prompt observability shows file provenance, hashes, and short redaction-safe previews.",
                    "Secrets and raw provider credentials are not included.",
                ],
            },
        }


def _safe_persona_id(value: Any) -> str:
    raw = str(value or "").strip()
    return safe_assignment_token(raw) or "unknown"
