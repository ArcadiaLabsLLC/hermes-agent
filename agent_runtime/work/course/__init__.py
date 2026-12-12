"""The course part of the ``work`` feature: an agent authors a git course on a branch and opens its pull request.

- ``course_authoring``: agent authoring on a git course: the course's checkout, and commits on an authoring branch.
- ``course_tool``: ``course_checkout`` / ``course_commit`` / ``course_pull_request`` — a persona authors a git course.

Outside code imports ``agent_runtime.work``, never this folder.
"""

__layer__ = "models"
