"""The profiles part of the agents feature: each agent's Hermes profile and what that profile allows.

- ``instance_busy.py``: whether a persona instance is in flight, the typed reason that blocks a rebind or a retire.
- ``persona_profile_binding.py``: the persona to Hermes-profile binding, the one door that moves it.
- ``profile_rebind_report.py``: what a binding resolves to: its files and the realm artifacts a rebind moves.
- ``persona_profiles.py``: persona and profile resolution that reads: the bound profile's toolset declaration and the profile to persona promotion.
- ``profile_avatar.py``: profile artwork assets: bounded reads and one compare-and-replace writer.
- ``profile_context.py``: the active profile and the persona profile context a call runs under.
- ``profile_model.py``: an agent's model, held once by its profile's ``config.yaml``: read, the profile tier a chat's cascade folds, every persisted agent's model, the cascade without a chat override, and the write.
- ``profile_persona_discovery.py``: idempotent, local-only promotion of named Hermes profiles to personas.
- ``agent_settings_summary.py``: an agent's safe settings: the short, fixed list of fields a device driving this engine may read.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
