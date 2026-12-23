"""Signs whose defaults an answer was, so a write made from another owner's answer is refused."""
import hashlib
import hmac
import json
import secrets

from agent_runtime.subagents.model import Refusal, SubagentError

__layer__ = "stores"


class References:
    def __init__(self):
        self._key = secrets.token_bytes(32)

    def generation(self, owner: tuple) -> str:
        return self._sign(owner)

    def require_generation(self, owner: tuple, expected: str | None) -> str:
        actual = self.generation(owner)
        if expected is not None and not hmac.compare_digest(expected, actual):
            raise SubagentError(Refusal.STALE)
        return actual

    def _sign(self, values) -> str:
        payload = json.dumps(values, ensure_ascii=True, separators=(",", ":")).encode()
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()


references = References()
