"""Packs a phone's own agents and chats into the copy its owner's computer keeps, and takes them back on a new phone.

The door of the fork feature ``phone-copies``, above every feature whose stores it reads: upstream code, the serve's RPC
methods and every other fork feature import only the names in ``__all__``; the modules here import one another, never
this door. The computer's side is ``devices.device_copies``, whose files and list this feature writes and reads. Its
modules:

- ``pieces``: the packed file, what was left out of a copy, and the refusal when this phone's own store is damaged.
- ``agents``: packs each agent, workspace and own skill, says which were deleted, and takes them back beside what is there.
- ``chats``: packs each chat whole, says which were deleted, and takes them back through the store's own import.
- ``chat_files``: packs the pictures and files the chats name, and puts them back where a chat looks for them.
- ``clean_chats``: which chats were found without a key, so that an unchanged one is not looked through again.
- ``packing``: one pack of everything, kept ready to send, and one bringing back, which can stop and go on.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "PhoneCopyRefused": "agent_runtime.phone_copies.pieces",
    "bring_back": "agent_runtime.phone_copies.packing",
    "pack": "agent_runtime.phone_copies.packing",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
