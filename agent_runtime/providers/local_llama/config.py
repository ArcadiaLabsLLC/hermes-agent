"""The adapter's settings document: the one carrier upstream has no home for.

Upstream ``local_runtime`` configures an engine (``tag``/``backend``/``port``); it has no
per-model load knobs (row 9, owner-ruled KEEP), no per-model generation parameters (row 10),
no bring-your-own executable (GAP-PR-1) and no extra model roots (GAP-PR-2). Those four live
here, under the ``local_llama`` key of the Hermes root config, published crash-safely with a
journal so a guarded ``config.set`` receipt never disagrees with the file (row 13).
"""
from __future__ import annotations

from copy import deepcopy
import math
from pathlib import Path
import uuid

from agent_runtime.vocabulary import yaml_io

from agent_runtime.providers.local_llama import PROVIDER_ID

__layer__ = "stores"

#: The guard params every local llama operation takes beside its own.
OPERATION_GUARDS = ("request_id", "expect_epoch", "expect_revision", "expect_config_revision")

LOAD_DEFAULTS = {"context_size": 32768, "gpu_layers": "auto", "flash_attention": "auto",
                 "cache_type_k": "f16", "cache_type_v": "f16", "chat_template_path": None}
GENERATION_DEFAULTS = {"temperature": .7, "top_p": .9, "top_k": 40,
                       "max_output_tokens": 4096, "thinking": "auto"}


# The wire constraints are the validation specs themselves. The nested fields
# mirror config.get's config document; only list elements lose their index.
_INT_MAX = 2**31 - 1
_CACHE_TYPES = ["f16", "q8_0", "q4_0"]
_LOAD_FIELDS = {
    "context_size": {"type": "integer", "minimum": 4096, "maximum": _INT_MAX, "multiple_of": 256},
    "gpu_layers": {"type": "integer", "minimum": 0, "maximum": _INT_MAX, "alternatives": ["auto"]},
    "flash_attention": {"type": "string", "values": ["auto", "on", "off"]},
    "cache_type_k": {"type": "string", "values": _CACHE_TYPES},
    "cache_type_v": {"type": "string", "values": _CACHE_TYPES,
                     "unless": "f16", "requires": {"flash_attention": "on"}},
    "chat_template_path": {"type": "absolute_file", "nullable": True, "must_exist": True},
}
_GENERATION_FIELDS = {
    "temperature": {"type": "number", "minimum": 0, "maximum": 2},
    "top_p": {"type": "number", "minimum": 0, "exclusive_minimum": True, "maximum": 1},
    "top_k": {"type": "integer", "minimum": 0, "maximum": 1000},
    "max_output_tokens": {"type": "integer", "minimum": 1, "less_than": "context_size"},
    # Saving an override is legal. Only auto is verified for a live load.
    "thinking": {"type": "string", "values": ["auto", "on", "off"], "load_values": ["auto"]},
}
_PRESET_FIELDS = {
    "model_id": {"type": "uuid", "unique": True},
    "display_name": {"type": "string", "min_length": 1, "max_length": 120, "nonblank": True,
                     "forbidden": ["\r", "\n", "\0"]},
    "gguf_path": {"type": "absolute_file", "suffix": ".gguf", "must_exist": False},
    "revision": {"type": "integer", "minimum": 0, "maximum": _INT_MAX},
    "load": {"type": "object", "fields": _LOAD_FIELDS},
    "generation": {"type": "object", "fields": _GENERATION_FIELDS},
}
CONFIG_FIELDS = {
    "schema_version": {"type": "integer", "values": [1]},
    "executable_path": {"type": "absolute_file", "nullable": True, "must_exist": True},
    "port": {"type": "integer", "minimum": 1024, "maximum": 65535},
    "model_roots": {"type": "list", "max_items": 32, "items": {"type": "absolute_directory", "must_exist": True}},
    "presets": {"type": "list", "max_items": 10000, "items": {"type": "object", "fields": _PRESET_FIELDS}},
}


def supported_values():
    """The existing capability reports choices available at load time, not all saveable values."""
    return {key: list(field.get("load_values", field["values"]))
            for group in (_LOAD_FIELDS, _GENERATION_FIELDS)
            for key, field in group.items() if "values" in field}


class LocalLlamaError(Exception):
    """A typed local-llama refusal. A chat turn it stops is refused ``provider_unavailable`` naming this
    provider and the typed ``reason`` as ``failure_reason`` (``turn_failure_classification.classify_turn_failure``
    reads ``provider`` / ``failure_reason``), so Eternia says "turn llama on and load the model", never
    "no provider is configured" (RT-LLAMA-OFF-REFUSAL-NAMES-LLAMA)."""

    provider = PROVIDER_ID

    def __init__(self, reason: str, message: str, *, code: int = -32602, **details):
        super().__init__(message)
        self.reason, self.code, self.details = reason, code, details

    @property
    def failure_reason(self) -> str:
        return self.reason

    def as_error(self):
        return {"reason": self.reason, "message": str(self), "retryable": False, "log_ref": None}


def identifier(value, name="model_id") -> str:
    try:
        if not isinstance(value, str):
            raise ValueError()
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        raise LocalLlamaError("invalid_parameter", f"{name} must be a UUID") from None


def integer(value, name, minimum=0, maximum=_INT_MAX):
    if type(value) is not int or not minimum <= value <= maximum:
        raise LocalLlamaError("invalid_parameter", f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _keys(value, expected, name):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise LocalLlamaError("invalid_parameter", f"{name} must contain exactly: {', '.join(expected)}")


def _choice(value, options, name):
    if not isinstance(value, str) or value not in options:
        raise LocalLlamaError("invalid_parameter", f"Unsupported {name}")


def local_path(value, name, *, directory=False, nullable=False, exists=True):
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not value or any(c in value for c in "\r\n\0"):
        raise LocalLlamaError("invalid_parameter", f"{name} must be an absolute path on the Hermes host")
    path = Path(value)
    if not path.is_absolute():
        raise LocalLlamaError("invalid_parameter", f"{name} must be absolute")
    if exists and not (path.is_dir() if directory else path.is_file()):
        raise LocalLlamaError("missing_file", f"{name} does not exist on the Hermes host", code=-32000)
    return str(path.resolve())


def _bounded_integer(value, name, spec):
    result = integer(value, name, spec["minimum"], spec["maximum"])
    step = spec.get("multiple_of")
    if step and result % step:
        raise LocalLlamaError("invalid_parameter", f"{name} must be a multiple of {step}")
    return result


def _configured_path(value, name, spec, check_paths):
    return local_path(value, name, directory=spec["type"] == "absolute_directory",
                      nullable=spec.get("nullable", False), exists=check_paths and spec["must_exist"])


def validate_parameters(load, generation, *, check_paths=True):
    _keys(load, _LOAD_FIELDS, "load")
    _keys(generation, _GENERATION_FIELDS, "generation")
    _bounded_integer(load["context_size"], "context_size", _LOAD_FIELDS["context_size"])
    gpu = _LOAD_FIELDS["gpu_layers"]
    if load["gpu_layers"] not in gpu["alternatives"]:
        _bounded_integer(load["gpu_layers"], "gpu_layers", gpu)
    for key, field in _LOAD_FIELDS.items():
        if "values" in field:
            _choice(load[key], field["values"], key)
    cache = _LOAD_FIELDS["cache_type_v"]
    if load["cache_type_v"] != cache["unless"] and not cache["requires"].items() <= load.items():
        raise LocalLlamaError("invalid_parameter", "Quantized V cache requires Flash Attention on")
    _configured_path(load["chat_template_path"], "chat_template_path", _LOAD_FIELDS["chat_template_path"], check_paths)
    for key in ("temperature", "top_p"):
        value, spec = generation[key], _GENERATION_FIELDS[key]
        if type(value) not in (int, float) or not spec["minimum"] <= value <= spec["maximum"] or not math.isfinite(value):
            raise LocalLlamaError("invalid_parameter", f"Invalid {key}")
        if spec.get("exclusive_minimum") and value == spec["minimum"]:
            raise LocalLlamaError("invalid_parameter", f"{key} must be positive")
    _bounded_integer(generation["top_k"], "top_k", _GENERATION_FIELDS["top_k"])
    tokens = _GENERATION_FIELDS["max_output_tokens"]
    integer(generation["max_output_tokens"], "max_output_tokens", tokens["minimum"], load[tokens["less_than"]] - 1)
    _choice(generation["thinking"], _GENERATION_FIELDS["thinking"]["values"], "thinking")


def validate_load(load, generation):
    """A load uses the same parameter domain as a save, narrowed by the verified engine choices."""
    validate_parameters(load, generation)
    if generation["thinking"] not in _GENERATION_FIELDS["thinking"]["load_values"]:
        raise LocalLlamaError("unsupported_parameter", "This preset has no verified thinking override")


def default_config():
    return {"schema_version": CONFIG_FIELDS["schema_version"]["values"][0], "executable_path": None, "port": 8080,
            "model_roots": [], "presets": []}


def validate_config(value, *, check_paths=True):
    _keys(value, CONFIG_FIELDS, "config")
    if type(value["schema_version"]) is not int or value["schema_version"] not in CONFIG_FIELDS["schema_version"]["values"]:
        raise LocalLlamaError("invalid_parameter", "Unsupported configuration schema")
    _bounded_integer(value["port"], "port", CONFIG_FIELDS["port"])
    out = deepcopy(value)
    out["executable_path"] = _configured_path(value["executable_path"], "executable_path",
                                              CONFIG_FIELDS["executable_path"], check_paths)
    roots = CONFIG_FIELDS["model_roots"]
    if not isinstance(value["model_roots"], list) or len(value["model_roots"]) > roots["max_items"]:
        raise LocalLlamaError("invalid_parameter", f"model_roots must be a list of at most {roots['max_items']} folders")
    out["model_roots"] = [_configured_path(p, "model_root", roots["items"], check_paths) for p in value["model_roots"]]
    if not isinstance(value["presets"], list) or len(value["presets"]) > CONFIG_FIELDS["presets"]["max_items"]:
        raise LocalLlamaError("invalid_parameter", "presets must be a bounded list")
    seen = set()
    for preset in out["presets"]:
        _keys(preset, _PRESET_FIELDS, "preset")
        preset["model_id"] = identifier(preset["model_id"])
        if _PRESET_FIELDS["model_id"]["unique"] and preset["model_id"] in seen:
            raise LocalLlamaError("invalid_parameter", "Duplicate model ID")
        seen.add(preset["model_id"])
        name, spec = preset["display_name"], _PRESET_FIELDS["display_name"]
        if (not isinstance(name, str) or not spec["min_length"] <= len(name) <= spec["max_length"]
                or (spec["nonblank"] and not name.strip()) or any(c in name for c in spec["forbidden"])):
            raise LocalLlamaError("invalid_parameter",
                                  f"Model name must be {spec['min_length']}–{spec['max_length']} characters")
        _bounded_integer(preset["revision"], "preset revision", _PRESET_FIELDS["revision"])
        # Missing saved files remain visible and repairable through Settings.
        weights = _PRESET_FIELDS["gguf_path"]
        preset["gguf_path"] = _configured_path(preset["gguf_path"], "gguf_path", weights, check_paths)
        if Path(preset["gguf_path"]).suffix.lower() != weights["suffix"]:
            raise LocalLlamaError("invalid_parameter", "Weights must be a GGUF file")
        validate_parameters(preset["load"], preset["generation"], check_paths=check_paths)
    return out


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path

    def read(self):
        if not self.path.exists():
            return default_config()
        try:
            document = yaml_io.load(self.path.read_bytes()) or {}
        except (yaml_io.YAMLError, OSError) as exc:
            raise LocalLlamaError("invalid_config", "Cannot read the Hermes root configuration") from exc
        if not isinstance(document, dict):
            raise LocalLlamaError("invalid_config", "Root config must be a mapping")
        return validate_config(document.get("local_llama", default_config()), check_paths=False)

    def write(self, config):
        from agent_runtime.store import store_lock
        from utils import atomic_roundtrip_yaml_update
        with store_lock(self.path.with_suffix(".local_llama.lock")):
            atomic_roundtrip_yaml_update(self.path, "local_llama", config)


def recover_journal(directory, store):
    """Finish or roll back a ``config.set`` publication a crash interrupted."""
    from agent_runtime.store import read_json_object
    from utils import atomic_json_write
    path = directory / "config-journal.json"
    if not path.exists():
        return
    row = read_json_object(path)
    current = store.read()
    if current == row.get("after"):
        revision = row["revision"]
    elif current == row.get("before"):
        revision = row["revision"] - 1
    else:
        raise LocalLlamaError("recovery_required", "Configuration changed during interrupted publication; preserve the journal for recovery", code=-32000)
    atomic_json_write(directory / "state.json", {"config_revision": revision})
    path.unlink()


def publish_journal(directory, store, before, after, revision):
    from utils import atomic_json_write
    path = directory / "config-journal.json"
    if path.exists():
        raise LocalLlamaError("recovery_required", "Resolve interrupted configuration publication first", code=-32000)
    if store.read() != before:
        raise LocalLlamaError("stale_revision", "Configuration changed outside this runtime; restart Hermes before saving", code=4090)
    atomic_json_write(path, {"before": before, "after": after, "revision": revision})
    store.write(after)
    atomic_json_write(directory / "state.json", {"config_revision": revision})
    path.unlink()
