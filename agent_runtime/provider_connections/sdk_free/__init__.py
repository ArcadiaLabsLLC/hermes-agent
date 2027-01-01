"""SDK-free provider clients: raw-httpx stand-ins for the openai and anthropic SDK clients, for builds that ship no provider SDK (the phone bundle).

- ``switch``: whether this build uses the provider SDKs, and the packages it then needs; loads no client.
- ``client``: the OpenAI-shaped chat client over raw ``httpx`` and server-sent events, and the errors every wire
  shares.
- ``anthropic``: the Anthropic messages wire without the ``anthropic`` SDK: create and stream a message.
- ``responses``: the Codex ``responses`` wire without the ``openai`` SDK.
- ``partial_json``: parses a streamed, unfinished tool-input JSON the way the ``anthropic`` SDK does, without
  ``jiter``.
- ``sdk_shapes``: generated typed fields of the provider-SDK response models the agent loop reads."""

__layer__ = "models"
