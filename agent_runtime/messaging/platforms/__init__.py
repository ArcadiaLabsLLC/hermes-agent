"""The platforms part of the messaging feature: an agent's own bot on a chat app, on upstream's gateway.

- ``models.py``: the apps a bot can be on and every refusal, as enums.
- ``bots.py``: a bot's record: whose it is, whether it answers and who may write to it, failing closed.
- ``guard.py``: the guard in the chat owner, without which no bot is connected.
- ``apps.py``: each app's package and keys, and which this Hermes can run.
- ``telegram_gate.py``, ``discord_gate.py``, ``slack_gate.py``: the gate at the app's own intake.
- ``chats.py``: a chat a bot opened becomes its agent's and its account's.
- ``verbs.py``: the messaging verbs the serve's ``runtime.messaging.*`` methods run, with each verb's tier.

Outside code imports ``agent_runtime.messaging``, never this folder.
"""

__layer__ = "models"
