"""Free-form next-message generation via the manager-owned plugin LLM facade.

Context clipping and cleanup adapted from next-prompt 0.3.1, revision
c200200d6678dc6b093bab03c2e00a4f5a5043ed. See THIRD_PARTY_LICENSES/next-prompt.txt.
"""
from __future__ import annotations

from functools import partial

import agent_runtime.console.drafts.next_message as suggestions
from agent_runtime.console.drafts.plugin_llm import hold_plugin_context, plugin_context
from agent_runtime.console.drafts.settings import TASK, SuggestionRefused

__layer__ = "lanes"


def register_suggestion_task(ctx) -> None:
    ctx.register_auxiliary_task(TASK, display_name="Agent Console follow-up suggestions",
        description="Optional contextual drafts in Eternia Agent Console; off by default.")
    hold_plugin_context(ctx)


def generate_suggestion(messages: list[dict]) -> dict:
    ctx = plugin_context()
    if ctx is None:
        raise SuggestionRefused("plugin_unavailable")
    return suggestions.generate_suggestion(messages, partial(ctx.llm.complete,
        task=TASK, purpose="console_follow_up"))
