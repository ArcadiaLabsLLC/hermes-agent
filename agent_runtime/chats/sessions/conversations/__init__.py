"""Independent native conversations on the authenticated Hermes service.

- ``model``: the conversation lane's refusals.
- ``prompt``: the file and media limits a chat's attachments are held to, one table for the server and Eternia.
- ``worker_skills``: binds the read-only skills service into a native session and handles the worker half of
  lending a skill.
- ``worker_subagents``: registers the subagent read, steer and command contracts on the native gateway.
"""

__layer__ = "models"
