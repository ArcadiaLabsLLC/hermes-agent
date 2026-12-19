"""Every provider's usage lane, read for the command line's ``hermes harness usage``: ``table``
(``USAGE_LANES``, one detect and fetch strategy per provider), ``detect`` (which lanes the
operator is signed in to, and the failure reasons), ``fetch`` (every detected lane, fetched
concurrently and failure-isolated) and ``serialize`` (snapshot, lane and envelope dicts).

The names the command line uses are on the providers door (``agent_runtime/providers/__init__.py``).
"""

__layer__ = "policy"
