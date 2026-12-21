"""The queued ``runtime.local_llama.*`` operations, the turn lease and the log cursor.

Everything that touches a process goes through :class:`engine.Engine` (upstream's supervisor).
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import threading
import uuid

from agent_runtime.vocabulary import iso_stamp

from agent_runtime.local_llm.llama_words import MODEL_ALIAS_PREFIX, SCHEMA, model_alias
from agent_runtime.local_llm.config import (
    CONFIG_FIELDS, ConfigStore, LocalLlamaError, identifier, integer,
    supported_values, validate_config, validate_load,
)
from agent_runtime.local_llm.engine import Engine, preset_text, scan, validate_model

__layer__ = "stores"

_LOG_TAIL_BYTES = 256 * 1024
_ACTIVE = ("queued", "running")
#: What upstream's router says (``supervisor.models()``) of a model that is in memory.
_RESIDENT = ("loaded", "ready")

#: Every queued operation and the fields it takes; its check and its run are
#: the manager's ``_check_<kind>`` (optional) and ``_run_<kind>`` (``.`` read as ``_``).
_OPERATION_FIELDS = {"config.set": ("config",), "catalog.scan": (), "start": (), "stop": (),
                     "load": ("model_id", "preset_revision", "load", "generation", "replace_model_id"),
                     "unload": ("model_id",)}
#: Operations that touch the router process: refused while a turn holds a lease.
_ROUTER_OPERATIONS = frozenset({"start", "stop", "load", "unload"})


def _step(manager, prefix, kind):
    return getattr(manager, prefix + kind.replace(".", "_"), None)


def _admission_holder(model_id):
    return "llm:" + model_id


def _admission_request(model):
    """(resource, bytes) for one load: upstream's footprint estimate (weights + context at the
    requested window), never below the file size. ``gpu_layers: 0`` is a RAM load."""
    path = Path(model["gguf_path"])
    try:
        from hermes_cli.local_runtime.estimator import footprint_bytes, profile_from_gguf
        from hermes_cli.local_runtime.gguf import read_gguf_header
        estimate = footprint_bytes(profile_from_gguf(read_gguf_header(path)), model["load"]["context_size"],
                                   flash_attention=model["load"]["flash_attention"] != "off")
    except Exception:  # an unreadable header prices at the file size
        estimate = 0
    try:
        estimate = max(estimate, path.stat().st_size)
    except OSError:
        pass
    return ("ram" if model["load"]["gpu_layers"] == 0 else "vram"), int(estimate)


class LocalLlamaManager:
    def __init__(self, root: Path, config_path: Path, install_id: str, *, engine_factory=Engine):
        self.directory = root / "local_llama"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.config_store = ConfigStore(config_path)
        self.config = self.config_store.read()
        self.install_id = install_id
        self.engine = engine_factory(self.directory)
        self.leases = {}
        self.operation, self._worker = None, None
        self.logs = deque(maxlen=2000)
        self._log_sequence = 0
        self._log_offset = None
        self.closed = False
        self._refresh_unavailable()
        from agent_runtime.local_llm.setup import SetupManager
        self.setup = SetupManager(self)

    def _refresh_unavailable(self):
        self.unavailable = {p["model_id"]: "missing_file" for p in self.config["presets"]
                            if not Path(p["gguf_path"]).is_file()}

    def _log(self, message, level="info"):
        self._log_sequence += 1
        self.logs.append({"sequence": self._log_sequence, "time": iso_stamp(None), "level": level, "message": message})

    def _tail_engine_log(self):
        """Row 17: fold new lines of upstream's server log into the cursor ring, credential redacted."""
        path = self.engine.log_path
        try:
            size = path.stat().st_size
        except OSError:
            return
        if self._log_offset is None or size < self._log_offset:
            self._log_offset = max(0, size - _LOG_TAIL_BYTES) if self._log_offset is None else 0
        if size == self._log_offset:
            return
        with path.open("rb") as stream:
            stream.seek(self._log_offset)
            chunk = stream.read(_LOG_TAIL_BYTES)
        complete = chunk.rfind(b"\n") + 1
        if not complete:
            return
        self._log_offset += complete
        secret = self.engine.secret()
        for line in chunk[:complete].decode("utf-8", errors="replace").splitlines():
            if secret:
                line = line.replace(secret, "[redacted]")
            if line.strip():
                self._log(line[:2000], level="server")

    def _model(self, model_id):
        row = next((p for p in self.config["presets"] if p["model_id"] == model_id), None)
        if row is None:
            raise LocalLlamaError("model_not_found", "Saved model does not exist", code=4001)
        return row

    def capabilities(self):
        return {"supported": True, "reason": None, "router_load_unload": True,
                "parameter_schema_version": 1, "supported_values": supported_values()}

    def busy(self):
        return self.setup.active is not None or (self.operation is not None and self.operation["state"] in _ACTIVE)

    def active_operation(self):
        if self.setup.active is not None:
            op = self.setup.active
            return {"operation_id": op["operation_id"],
                    "kind": "setup." + op["kind"], "state": "running", "progress": None,
                    "error": None, "accepted_at": op["accepted_at"]}
        return self.operation if self.operation and self.operation["state"] in _ACTIVE else None

    @staticmethod
    def _resident(upstream):
        """The model ids upstream's router holds in memory, from its ``/models`` answer."""
        return [alias[len(MODEL_ALIAS_PREFIX):] for alias, value in upstream.items()
                if value in _RESIDENT and alias.startswith(MODEL_ALIAS_PREFIX)]

    def _loaded_as(self, model):
        """The router holds this model with exactly these load knobs: the preset file it was told at load."""
        try:
            return self.engine.preset_path.read_text(encoding="utf-8") == preset_text(model)
        except OSError:
            return False

    def _server_view(self):
        """off/starting/running from the supervisor, starting/stopping from the operation in flight,
        failed with its error from the last operation that left the router down."""
        operation, state, error = self.operation, self.engine.state(), None
        if operation and operation["state"] == "running" and operation["kind"] in ("start", "stop"):
            state = {"start": "starting", "stop": "stopping"}[operation["kind"]]
        elif state == "off" and operation and operation["state"] == "failed" and operation["kind"] in _ROUTER_OPERATIONS:
            state, error = "failed", operation["error"]
        return {"state": state, "error": error}

    def _model_state(self, model_id, upstream):
        """(state, error) of one saved model: the operation in flight, else upstream's word, else the last failed load."""
        operation = self.operation
        about = operation and operation["model_id"] == model_id
        if about and operation["state"] == "running" and operation["kind"] in ("load", "unload"):
            return {"load": "loading", "unload": "unloading"}[operation["kind"]], None
        value = upstream.get(model_alias(model_id))
        if value in _RESIDENT:
            return "ready", None
        if value in ("loading", "unloading"):
            return value, None
        if about and operation["state"] == "failed" and operation["kind"] == "load":
            return "failed", operation["error"]
        return "unloaded", None

    def _offer(self, kind, preset=None, resident=()):
        """Preview the saved preset without implicitly consenting to replace the loaded weights."""
        params = {}
        if preset is not None:
            params = {"model_id": preset["model_id"], "preset_revision": preset["revision"],
                      "load": preset["load"], "generation": preset.get("generation")}
        try:
            self._precheck(kind, params, preset=preset, resident=resident)
        except LocalLlamaError as refusal:
            return {"offered": False, "reason": refusal.reason, "detail": str(refusal)}
        return {"offered": True, "reason": None, "detail": None}

    def status(self):
        """Current admission.

        Offer and constraint contracts pinned by tests/agent_runtime/test_local_llama_offers.py.
        """
        upstream = self.engine.models()
        resident = self._resident(upstream)
        contexts = {model_id: self.engine.context(model_id) for model_id in resident}
        with self.lock:
            operation = self.active_operation() or self.operation
            rows = []
            for preset in self.config["presets"]:
                model_id = preset["model_id"]
                state, error = self._model_state(model_id, upstream)
                rows.append({"model_id": model_id, "display_name": preset["display_name"],
                             "context_length": preset["load"]["context_size"],
                             "preset_revision": preset["revision"], "state": state,
                             "offers": {kind: self._offer(kind, preset, resident) for kind in ("load", "unload")},
                             "selectable": model_id not in self.unavailable,
                             "unavailable_reason": self.unavailable.get(model_id),
                             "active_parameters": self._active_parameters(preset, contexts[model_id]) if state == "ready" else None,
                             "error": error})
            return deepcopy({"schema": SCHEMA, "install_id": self.install_id,
                             "offers": {kind: self._offer(kind, resident=resident) for kind in ("start", "stop", "config.set")},
                             "configured": bool(self.config.get("executable_path")),
                             "capabilities": self.capabilities(), "server": self._server_view(),
                             "models": rows, "active_turns": list(self.leases.values()), "operation": operation,
                             "active_operation": self.active_operation()})

    def config_get(self):
        with self.lock:
            return {"schema": SCHEMA, "install_id": self.install_id,
                    "constraints": deepcopy(CONFIG_FIELDS),
                    "config": deepcopy(self.config), "capabilities": self.capabilities()}

    def logs_get(self, cursor=None, limit=100):
        integer(limit, "limit", 1, 200)
        try:
            after = int(cursor) if cursor is not None else None
        except (ValueError, TypeError):
            raise LocalLlamaError("invalid_parameter", "Invalid log cursor") from None
        with self.lock:
            self._tail_engine_log()
            candidates = [r for r in self.logs if after is None or r["sequence"] > after]
            rows = candidates[-limit:] if after is None else candidates[:limit]
            return {"schema": SCHEMA, "install_id": self.install_id,
                    "lines": [{k: v for k, v in row.items() if k != "sequence"} for row in rows],
                    "next_cursor": str(rows[-1]["sequence"]) if rows else cursor,
                    "truncated": len(candidates) > len(rows)}

    def submit(self, kind, params):
        if kind not in _OPERATION_FIELDS:
            raise LocalLlamaError("unknown_operation", "Unknown local llama operation")
        keys = _OPERATION_FIELDS[kind]
        if set(params) - set(keys):
            raise LocalLlamaError("invalid_parameter", "Unknown local llama operation parameter")
        params = dict(params)
        for key in ("model_id", "replace_model_id"):
            if params.get(key) is not None:
                params[key] = identifier(params[key], key)
        normalized = {k: params.get(k) for k in keys}
        resident = self._resident(self.engine.models()) if kind == "load" else ()
        with self.lock:
            self._precheck(kind, params, resident=resident)
            op = {"operation_id": str(uuid.uuid4()), "kind": kind, "state": "queued",
                  "model_id": normalized.get("model_id"), "progress": None, "error": None,
                  "started_at": None, "finished_at": None}
            self.operation = op
            self._worker = threading.Thread(target=self._execute, args=(kind, deepcopy(normalized), op), daemon=True,
                                            name="local-llama-operation")
            self._worker.start()
        return self._reply(op)

    def _require_open(self):
        if self.closed:
            raise LocalLlamaError("manager_unavailable", "Local llama manager is stopping", code=-32000)

    def _precheck(self, kind, params, *, preset=None, resident=()):
        """Read-only admission under self.lock. Status already holds the current preset.

        Never rescan the catalog for each status row; execution failures stay on the worker.
        """
        self._require_open()
        if self.busy():
            raise LocalLlamaError("operation_busy", "A local llama operation is already running", code=4090)
        if self.leases and kind in _ROUTER_OPERATIONS:
            raise LocalLlamaError("active_turns", "A local model turn is active", code=4090,
                                  active_turns=deepcopy(list(self.leases.values())))
        if preset is None and "model_id" in _OPERATION_FIELDS[kind]:
            preset = self._model(identifier(params.get("model_id")))
        check = _step(self, "_check_", kind)
        if check is not None:
            check(params, preset, resident)

    def _check_load(self, params, model, resident):
        integer(params.get("preset_revision"), "preset_revision")
        if params.get("preset_revision") != model["revision"]:
            raise LocalLlamaError("stale_revision", "Model preset changed", code=4090)
        validate_load(params.get("load"), params.get("generation"))
        if self.engine.state() != "running":
            raise LocalLlamaError("model_not_ready", "Turn on llama first", code=4090)
        if resident and params.get("replace_model_id") not in resident:
            if resident != [model["model_id"]] or not self._loaded_as({**model, "load": params["load"]}):
                raise LocalLlamaError("replacement_required", "Explicitly name the loaded model to replace", code=4090)

    def _check_start(self, params, model, resident):
        if not self.config.get("executable_path"):
            raise LocalLlamaError("unconfigured", "Configure the llama.cpp executable first", code=-32000)

    def _reply(self, operation):
        return {"schema": SCHEMA, "install_id": self.install_id,
                "operation": deepcopy(operation), "state": self.status()}

    def save(self, config):
        with self.lock:
            if self.closed:
                raise LocalLlamaError("interrupted", "Hermes is stopping", code=-32000)
            self.config_store.write(config)
            self.config = config
            self._refresh_unavailable()

    def _set_config(self, config):
        config = validate_config(config)
        resident = self._resident(self.engine.models())
        with self.lock:
            if self.engine.state() != "off" and any(config[k] != self.config[k] for k in ("executable_path", "port", "model_roots")):
                raise LocalLlamaError("restart_required", "Turn off llama before changing server settings", code=4090)
            if not {p["model_id"] for p in config["presets"]}.issuperset(resident):
                raise LocalLlamaError("restart_required", "Unload a model before removing its preset", code=4090)
            old = {p["model_id"]: p for p in self.config["presets"]}
            for preset in config["presets"]:
                previous = old.get(preset["model_id"])
                if previous and preset["revision"] != previous["revision"]:
                    raise LocalLlamaError("stale_revision", "Model preset changed", code=4090)
                preset["revision"] = previous["revision"] + (preset != previous) if previous else 0
        self.save(config)

    @staticmethod
    def _active_parameters(preset, context):
        """What a loaded model runs with: the saved preset's knobs and the window upstream granted (``/props`` n_ctx)."""
        return deepcopy({"load": preset["load"], "generation": preset.get("generation"), "effective_context_size": context})

    def _load(self, params):
        model = deepcopy(self._model(params["model_id"]))
        model.update(load=params["load"], generation=params["generation"])
        resident = self._resident(self.engine.models())
        if resident == [model["model_id"]] and self._loaded_as(model):
            return
        info = validate_model(Path(model["gguf_path"]))
        contexts = [v for k, v in info.items() if k.endswith(".context_length") and type(v) is int]
        if contexts and model["load"]["context_size"] > min(contexts):
            raise LocalLlamaError("invalid_parameter", "Context exceeds the model metadata maximum")
        for loaded in resident:
            self.engine.unload(loaded)
        # Upstream may have unloaded a model behind our back (idle sweep): its reservation goes too.
        for preset in self.config["presets"]:
            self._release_admission(preset["model_id"])
        self._admit(model)
        try:
            props = self.engine.load(model)
            caps = props.get("chat_template_caps", {})
            if not caps.get("supports_tools") or not caps.get("supports_tool_calls"):
                raise LocalLlamaError("unsupported_model", "This model template does not support agent tool calls", code=-32000)
            context = props.get("default_generation_settings", {}).get("n_ctx")
            if type(context) is not int or context != model["load"]["context_size"]:
                raise LocalLlamaError("context_mismatch", "Loaded context does not match the requested context", code=-32000)
        except Exception:
            try:
                self.engine.unload(model["model_id"])
            except Exception:
                self.engine.stop()
            self._release_admission(model["model_id"])
            raise

    def _admit(self, model):
        """Reserve this load in the one model-memory authority (speech and LLMs share it)."""
        from agent_runtime.local_llm.model_admission import AdmissionRefused, admission
        resource, estimate = _admission_request(model)
        try:
            admission().reserve(_admission_holder(model["model_id"]), kind="llm", resource=resource, bytes=estimate)
        except AdmissionRefused as refusal:
            raise LocalLlamaError("admission_refused", "Not enough memory for this model beside the other "
                                  "loaded local models; unload one and retry", code=4090,
                                  pool=refusal.details.get("pool"),
                                  requested_bytes=refusal.details.get("requested_bytes"),
                                  capacity_bytes=refusal.details.get("capacity_bytes"),
                                  reserved_bytes=refusal.details.get("reserved_bytes")) from None

    @staticmethod
    def _release_admission(model_id):
        from agent_runtime.local_llm.model_admission import admission
        admission().release(_admission_holder(model_id))

    def _execute(self, kind, params, op):
        with self.lock:
            op.update(state="running", started_at=iso_stamp(None))
        try:
            _step(self, "_run_", kind)(params, op)
            with self.lock:
                if self.closed:
                    raise LocalLlamaError("interrupted", "Hermes stopped", code=-32000)
                op.update(state="succeeded", finished_at=iso_stamp(None))
                self._log(kind + " succeeded")
        except Exception as exc:
            self._fail(kind, op, exc)

    def _run_config_set(self, params, op):
        self._set_config(params["config"])

    def _run_catalog_scan(self, params, op):
        config, report = scan(self.config)
        self.save(config)
        op["scan"] = report

    def _run_start(self, params, op):
        if self.engine.state() == "off":
            self.engine.start(self.config)

    def _run_stop(self, params, op):
        resident = self._resident(self.engine.models())
        try:
            for loaded in resident:
                self.engine.unload(loaded)
        finally:
            self.engine.stop()
        for loaded in resident:
            self._release_admission(loaded)

    def _run_load(self, params, op):
        self._load(params)

    def _run_unload(self, params, op):
        if params["model_id"] in self._resident(self.engine.models()):
            self.engine.unload(params["model_id"])
        self._release_admission(params["model_id"])

    def _fail(self, kind, op, exc):
        error = exc if isinstance(exc, LocalLlamaError) else LocalLlamaError(
            "operation_failed", "Local llama operation failed; verify configuration and available memory", code=-32000)
        if kind in ("start", "stop", "unload"):
            resident = self._resident(self.engine.models())
            self.engine.stop()
            for loaded in resident:
                self._release_admission(loaded)
        with self.lock:
            op.update(state="interrupted" if self.closed else "failed", error=error.as_error(), finished_at=iso_stamp(None))
            self._log(kind + " failed: " + error.reason)

    @contextmanager
    def lease(self, model_id, turn_id, persona_instance_id):
        """Row 12: a whole turn holds the model; start/stop/load/unload refuse while it is held."""
        key = str(uuid.uuid4())
        with self.lock:
            if self.busy():
                raise LocalLlamaError("operation_busy", "Local llama is changing state", code=4090)
            self.leases[key] = {"turn_id": turn_id, "persona_instance_id": persona_instance_id, "model_id": model_id}
        try:
            yield self.runtime(model_id)
        finally:
            with self.lock:
                self.leases.pop(key, None)

    def runtime(self, model_id):
        """The turn's route: upstream's ``llamacpp`` provider, pinned to THIS supervisor's endpoint."""
        if (self.closed or self.engine.state() != "running"
                or model_id not in self._resident(self.engine.models())
                or (context := self.engine.context(model_id)) is None):
            raise LocalLlamaError("model_not_ready", "Load the selected local model before sending a message", code=4090)
        parameters = self._active_parameters(self._model(model_id), context)
        base_url, _ = self.engine.endpoint()
        from hermes_cli.runtime_provider import resolve_runtime_provider
        try:
            resolved = resolve_runtime_provider(requested="llamacpp")
        except Exception as exc:
            raise LocalLlamaError("model_not_ready", "Turn on llama and load the selected model", code=4090) from exc
        if resolved.get("base_url") != base_url:
            # Another llama.cpp server holds the machine's managed endpoint; never route a turn to it.
            raise LocalLlamaError("model_not_ready", "Another llama.cpp server holds the managed endpoint", code=4090)
        return {"provider": resolved["provider"], "model": model_alias(model_id),
                "api_mode": resolved.get("api_mode") or "chat_completions", "base_url": resolved["base_url"],
                "api_key": resolved["api_key"], "local_parameters": parameters}

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            if self.operation and self.operation["state"] in _ACTIVE:
                self.operation.update(state="interrupted", finished_at=iso_stamp(None),
                                      error=LocalLlamaError("interrupted", "Hermes service stopped").as_error())
        self.engine.close()
        self.setup.close()
        if self._worker is not None:
            self._worker.join(timeout=5)
