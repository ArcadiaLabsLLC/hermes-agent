"""Read the rendered skills index without resolving packages or consulting the store."""

import re

__layer__ = "policy"

_SKILLS_BLOCK = re.compile(r"^<available_skills>\n.*?^</available_skills>$", re.MULTILINE | re.DOTALL)


def skills_index_block(prompt: str) -> str:
    """The rendered index, including its discovery hint. Empty without an index."""
    block = ""
    for match in _SKILLS_BLOCK.finditer(prompt):
        block = match.group()
    return block
