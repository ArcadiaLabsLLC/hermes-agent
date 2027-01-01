"""A reply's way from the model to whoever reads it along: each word is written once, by one writer.

The door of the fork feature ``reply-stream``: other fork features import only the names in ``__all__``. Its modules:

- ``one_writer``: takes every chat's events to its readers on the loop that owns their sockets.

What measures a stream is a listener of its own (``observability.stream_gap_receipt``) and costs while somebody records.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"  # holds no code and imports nothing at load; each name's own module carries its layer

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "one_writer_for_every_word": "agent_runtime.reply_stream.one_writer",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
