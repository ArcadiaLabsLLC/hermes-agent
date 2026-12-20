"""The files part of the agents feature: an agent's files, as one tree and as the files a device driving it opens.

- ``agent_tree.py``: an agent's files as one confined tree: its assigned slots bound here as roots, with ``tree``,
  ``read`` and ``grep`` over them for remote readers (``runtime.agent.files.*``), on the project-files reader.
- ``agent_file_handles.py``: which files an agent wrote this engine names to a device driving it: diffs and context
  files, admitted through the agent's tree and its profile home.

It reads agent identity (the slot assignment) and agent profiles (a profile's home); neither reads it back.
Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
