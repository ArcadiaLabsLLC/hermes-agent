"""One log line per provider dispatch: the effort the request carried."""
import logging
from typing import Any

__layer__ = "policy"

logger = logging.getLogger(__name__)

#: One line per provider dispatch beside upstream's ``API call #N`` line, which names model and
#: provider but not the effort the request carried; ``chat_turn_effort`` is per run, this per call.
API_CALL_EFFORT_RECEIPT = "api_call_effort call=%s model=%s provider=%s effort=%s"


def log_call_effort(*, api_call_count: Any = None, provider: Any = None, model: Any = None, effort: Any = None) -> None:
    logger.info(API_CALL_EFFORT_RECEIPT, api_call_count, model or "-", provider or "-", effort)
