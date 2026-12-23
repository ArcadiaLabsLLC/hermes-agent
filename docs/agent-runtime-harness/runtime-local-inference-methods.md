# `runtime.embed.texts` and `runtime.local_models.readiness` — method contracts

A small local ONNX model on the onnxruntime the speech pack already ships: sentence
embeddings for the Launcher's local semantic index. Registered by `agent_runtime/rpc_methods/local_inference.py`; the work is
`agent_runtime/local_inference/` (its `__init__` carries the module map). Frames, error codes and
the manifest follow [03 — transport and wire](03-transport-and-wire.md). Plan: launcher
`docs/messaging/planned/LOCAL_SEMANTIC_INDEX_2026-10-27.md` S2 (row `RT-LOCAL-EMBED-TEXTS`).

Every success result carries `contract: 1`. Adding the method grows the manifest set without
moving `RPC_CONTRACT_VERSION`.

## Models: an installed folder, never a download

A model is a row of `EMBED_MODELS` (`agent_runtime/local_inference/models.py`).
The client passes its id as `model` and the absolute `models_dir` it installed into; the folder
is `<models_dir>/<model>`, **flat**, with exactly these names (the Launcher's catalog entry
places each file under them):

| `model` | runner | files | dim |
|---|---|---|---|
| `bge-small-en-v1.5` | WordPiece ids, `[CLS]` row of `last_hidden_state`, L2-normalised | `model_quantized.onnx`, `vocab.txt` | 384 |

The same lists, as data, are `tests/fixtures/local_inference_model_files.json`, pinned equal to
the table by `tests/agent_runtime/test_local_inference_model_files_fixture.py`; the Launcher
mirrors that file beside its catalog so a rename on either side reds.

It is Xenova's transformers.js int8 export (the repo keeps the `.onnx` file under `onnx/`;
the folder here is flat). Sizes and SHA-256 are pinned by the Launcher's catalog entry, read from
the Hugging Face API, not here. The tokenizer is pure Python
(`local_inference/wordpiece.py`): the pack adds no `tokenizers` or `regex` wheel.

Nothing is fetched: a missing folder is `model_missing`, a folder short of a file is
`model_partial` with `missing` naming the files, and an interpreter without onnxruntime / numpy
(the speech pack not installed) is `engine_missing` with `modules`. A runner that fails to build
is `load_failed` with `error_class`.

At most two runners stay loaded (least recently used idle runner dropped). **Every load is
admitted** by the process's one model budget (`agent_runtime/local_llm/model_admission.py`, the authority
behind `runtime.admission.*`) before it touches memory: the runner reserves `2 × the folder's
file bytes + 64 MiB` in the `ram` pool under kind `embed`, as holder
`local_inference:<model>:<folder digest>`, and releases it when it is dropped or its load fails.
Between calls a runner is idle and evictable, so a speech or LLM load may unload it (the next
call reloads); during a call it is busy and refuses. A load that does not fit is `over_budget`.
`runtime.admission.status` lists these reservations beside the speech and LLM ones.

## Methods

| method | tier | params | result |
|---|---|---|---|
| `runtime.embed.texts` | console | `model`, `models_dir`, `texts` | `{contract, model, dim, encoding, vectors}` |

**`runtime.embed.texts`.** `texts` is 1–64 strings of at most 16 000 characters (the tokenizer
keeps the first 512 tokens). `encoding` is `f32le_base64`: `vectors[i]` is the base64 of `dim`
little-endian float32 values for `texts[i]`, unit length, so a dot product is the cosine. bge
v1.5 needs no query instruction; a client that wants one prepends it to the text.

## Can this Hermes run a model, asked before its download

`runtime.local_models.readiness` (read tier) answers one question for every kind of local model. It reads no model
folder, loads, reserves and downloads nothing, and never probes the hardware.

Params: `kind`, `model` (the id the download carries), optional `model_bytes` (the download's size).
Result: `{contract: 1, kind, model, state, not_checked, …}`. `not_checked` names what the answer does not cover:
`model`, `engine`, `memory`.

| `state` | meaning | also carries |
|---|---|---|
| `supported` | nothing Hermes checked stands in the way | |
| `model_unknown` | the engine does not read this model | `models`, the ids it reads |
| `engine_missing` | the engine is not in this Hermes; whether this install offers it is the Launcher's pack catalog | `modules` |
| `too_large` | the model needs more than all the memory models may take | `required_bytes`, `capacity_bytes` |
| `unknown` | Hermes cannot say; never a reason to refuse a download | `reason`: `kind_not_answered`, `engine_unreadable` (+ `error_class`), `load_failed` (+ `error_class`: its last load in this process failed) |

| `kind` | answered from |
|---|---|
| `embed` | `EMBED_MODELS`, the onnxruntime modules |
| `stt`, `tts` | the speech engines' modules; which model a folder holds is only known from its files, so `model` is in `not_checked` |
| any other, a chat model (GGUF) included | `unknown`, `kind_not_answered` |

Memory is compared only when the process already built its model budget (a speech status read or any load does)
and `model_bytes` was given; otherwise `memory` is in `not_checked`. A load still checks everything itself.
A missing `model` is refused `model_invalid`, a bad `model_bytes` `model_bytes_invalid` (both `-32602`).

## Refusals

| code | reasons |
|---|---|
| `-32602` invalid params | `model_unknown` (+ `models`), `models_dir_invalid`, `texts_empty`, `texts_too_many`, `text_invalid`, `text_too_long` |
| `4001` not found | `model_missing`, `model_partial` (+ `missing`), `engine_missing` (+ `modules`) — each with `model_path` where one exists |
| `4090` conflict | `over_budget` (+ `pool`, `requested_bytes`, `capacity_bytes`, `reserved_bytes`, `holders`) — the model budget cannot hold the load |
| `-32000` handler failed | `load_failed` (+ `error_class`), `handler_failed` (+ `error_class`) |

The reply is deferred onto the transport's worker lane when it has one; inference runs one
call at a time per process.
