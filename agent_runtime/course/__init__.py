"""An agent's git course: the agent checks out a git course, commits on its own authoring branch and opens the pull
request.

The door of the fork feature ``course``: the serve's RPC methods (``runtime.course.*``), the persona tools'
registrar ``tools/course_tool.py`` and every other fork feature import only the names in ``__all__``; the modules
here import one another, never this door. Its modules:

- ``course_authoring.py``: agent authoring on a git course: the course's checkout, and commits on an authoring branch.
- ``course_tool.py``: ``course_checkout`` / ``course_commit`` / ``course_pull_request`` — a persona authors a git course.
- ``tools/course_tool.py``: registers the course persona tools (checkout, commit, pull request) as a builtin
  toolset, the handlers calling ``course_tool.py``.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

_LAZY_EXPORTS: dict[str, str] = {
    "checkout": "agent_runtime.course.course_authoring",
    "commit": "agent_runtime.course.course_authoring",
    "course_authoring": "agent_runtime.course.course_authoring",
    "course_tool": "agent_runtime.course.course_tool",
    "CourseRefusal": "agent_runtime.course.course_authoring",
    "CourseRefused": "agent_runtime.course.course_authoring",
    "course_grant": "agent_runtime.course.course_authoring",
    "parse_credential": "agent_runtime.course.course_authoring",
    "pull_request": "agent_runtime.course.course_authoring",
    "VERB_LOCK": "agent_runtime.course.course_authoring",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
