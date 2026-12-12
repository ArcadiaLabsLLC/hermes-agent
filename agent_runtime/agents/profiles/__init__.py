"""The profiles part of the agents feature: each agent's Hermes profile and what that profile allows.

- ``instance_busy.py``: whether a persona instance is in flight, the typed reason that blocks a rebind or a retire.
- ``persona_profile_binding.py``: the persona to Hermes-profile binding, the one door that moves it.
- ``profile_binding_index.py``: which profile each persona is actually bound to, config against store.
- ``profile_rebind_report.py``: what a binding resolves to: its files and the realm artifacts a rebind moves.
- ``persona_profiles.py``: persona and profile resolution that reads: the bound profile's toolset declaration and the profile to persona promotion.
- ``profile_avatar.py``: profile artwork assets: bounded reads and one compare-and-replace writer.
- ``profile_context.py``: the active profile and the persona profile context a call runs under.
- ``profile_persona_discovery.py``: idempotent, local-only promotion of named Hermes profiles to personas.
- ``profile_readiness.py``: whether a profile is ready to run: its provider, packages and MCP servers.
- ``agent_file_handles.py``: which files an agent wrote this engine names to a device driving it: diffs and context files.
- ``agent_settings_summary.py``: an agent's safe settings: the short, fixed list of fields a device driving this engine may read.

Outside code imports ``agent_runtime.agents``, never this folder.
"""

__layer__ = "models"
