"""A chat's stored rows are scrubbed and parsed once, not again on every read.

RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT: a chat opened in
Eternia is read through ``runtime.persona.chat.history``, which curates the whole chat; on the
owner's Neko chat (878 rows, 2026-11-23) that read took 4.8 s, 1.9 s of it the secret scrubber
over rows it had scrubbed on the read before, and 1.8 s re-parsing the turn journal once per
turn with no record. Measured on a copy: 0.6 s once the chat has been read.
"""

from __future__ import annotations

from agent.redact import clear_vault_redaction_values, register_vault_redaction_value
from agent_runtime.vocabulary import redaction

def test_a_vault_value_registered_after_the_first_scrub_is_hidden_on_the_next():
    """MUTATION (red recorded 2026-11-23): return the kept answer unpassed in
    ``_MaskMemo.mask`` -> the vault value shows on the second read."""

    redaction._MASK_MEMO.clear()
    secret = "correct-horse-battery-staple"
    text = f"The vault answer is {secret}."
    try:
        assert secret in redaction.mask_known_key_shapes(text)
        register_vault_redaction_value(secret)
        assert secret not in redaction.mask_known_key_shapes(text)
    finally:
        clear_vault_redaction_values()
