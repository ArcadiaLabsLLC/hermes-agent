# `runtime.speech.*` and `runtime.admission.*` — method contract

Bundled Hermes loads the speech models Eternia downloads and runs them on the desktop; Eternia samples the voice, plays
the audio and owns the UI. The methods are `agent_runtime/rpc_methods/speech.py` and `admission.py`; the work is
`agent_runtime/speech/` (its door lists the modules; the serve owns one `SpeechService`) and
`agent_runtime/local_llm/model_admission.py`. Frames, error codes and the manifest:
[03 — transport and wire](03-transport-and-wire.md). A phone switches the service off (`bundled-phone.yaml`) and still
answers `runtime.speech.call_settings`.

Every success result but `call_settings` carries `contract: 1`.

## Engines

| Step | Code |
|---|---|
| STT, Whisper | onnx-asr loads the model (`stt_engines.py::load_whisper`); `WhisperDecoder` runs the greedy loop; upstream's silence gate (`_join_confident_segments`, through `upstream_doors.whisper_confident_text`) judges each chunk |
| STT, Parakeet | onnx-asr loads and decodes (`stt_engines.py::load_parakeet`) |
| TTS | `onnx_voice.py`: a Piper or Kokoro voice on onnxruntime, one sentence at a time, with the phonemizers of `phonemize.py` |

Everything runs on the CPU, both STT engines as int8. The pins are the extras `stt-onnx` (`onnx-asr[cpu]` 0.12.0) and
`speech-tts` (onnxruntime 1.31.0, numpy 2.5.4) in `pyproject.toml`; neither installs on Windows ARM64, an Intel Mac or
Android. They ship as the `speech` pack ([04 — boot and lifecycle](04-boot-and-lifecycle.md)).

- **Rule: the speech pack ships no GPL code.** So it carries no `piper-tts` and no espeak-ng; a full Hermes's own `speak`
  tool still uses upstream's Piper where `piper-tts` is installed. The pack carries no faster-whisper either: a voice-note
  file, which upstream's local transcription hands to faster-whisper, cannot be transcribed locally in the bundle.
- **The model folder's files choose the STT engine, never a config string** (`stt_engines.py::engine_for`):
  `config.json` with `model_type: nemo-conformer-tdt`, or any `encoder-model*.onnx`, is Parakeet; anything else is read as
  Whisper. `status.stt.engine` says `parakeet-tdt` or `whisper-onnx`.
- `WhisperDecoder` writes the prompt itself: an English-only model gets no language and no task token, a multilingual one
  gets `<|en|><|transcribe|>`. A chunk whose loudest 20 ms is below −45 dBFS is not decoded, and a chunk that is one
  caption (`[BLANK_AUDIO]`) is no text: Whisper writes words over silence with confidence, which the gate lets through.

## Models: explicit local paths, never a download

A model is an **absolute path**, or a bare name under `models_dir`. Without a parameter `stt.local.model` and
`tts.piper.voice` are read, and count only as absolute paths; a Hub name there reads `model_not_local`. Every check runs
before a loader, so a missing or torn model is `unavailable` with a reason. A bundle's serve also sets `HF_HUB_OFFLINE`
unless the host chose a value (`bundle_profiles/model_downloads.py`).

| model | files, flat in one folder |
|---|---|
| Whisper | `config.json` (`model_type: whisper`), `vocab.json`, `added_tokens.json`, `encoder_model_int8.onnx`, `decoder_model_merged_int8.onnx` |
| Parakeet TDT | `config.json` (`model_type: nemo-conformer-tdt`), `vocab.txt`, `encoder-model.int8.onnx`, `decoder_joint-model.int8.onnx` |
| Piper voice | `<name>.onnx`, `<name>.onnx.json`, `openphonemizer-en_us.onnx`, `openphonemizer-en_us.json` |
| Kokoro | `<name>.onnx`, `voices-v1.0.bin`, `misaki-en_us-g2p.onnx`, `misaki-en_us-g2p.json` |

Which repositories, revisions and hashes Eternia downloads stands in its catalogue
(`EterniaLauncher/packages/eternia_local_models/lib/src/catalog/`, mirrored in `installer/model-mirror/manifest.json`):
Whisper tiny.en (42 MB) and base.en (78 MB) from `onnx-community`, Parakeet TDT 0.6B v2 (661 MB) from
`istupakov/parakeet-tdt-0.6b-v2-onnx`, three Piper voices and Kokoro 82M. Licences of code, weights and training data:
[the voice model bench](../downstream/voice-model-bench-2026-09-28.md).

**Phonemizers.** A voice cannot speak without its phonemizer files beside it: `phonemizer_missing`. A Piper voice with
another `phoneme_type` than `espeak` reads characters and needs none. Both phonemizers look a word up in the product names first
(Eternia, Hermes, Arcadia) and read numbers, years and clock times as English words (`text.py`).

- Piper: OpenPhonemizer's dictionary, then its model for any other word. It writes American IPA; a voice whose
  `espeak.voice` is not `en-us` gets it mapped to British (`rp_from_us`), else "fox" is heard as "farks".
- Kokoro: misaki's lexicons, then its fallback model, then the word's letters, so no word is dropped silently.
- `scripts/phonemizer_openphonemizer_onnx.py` and `scripts/phonemizer_misaki_g2p_onnx.py` make the files; only they need
  torch.

## Methods

| method | tier | params |
|---|---|---|
| `runtime.speech.status` | read | `models_dir?`, `stt_model?`, `tts_voice?`, `tts_preset?`: inspect these instead of the config's |
| `runtime.speech.call_settings` | read | — |
| `runtime.speech.load` | console | the same four, `which?` (`stt`, `tts`, `both`; default `both`) |
| `runtime.speech.unload` | console | `which?` |
| `runtime.speech.recognize.begin` | console | `sample_rate?` (16000), `encoding?` (`pcm_s16le`), `language?` (`en`); no other value is taken |
| `runtime.speech.recognize.push` | console | `stream_id`, `seq` (0, 1, 2 …), `audio` (base64 PCM) |
| `runtime.speech.recognize.end` | console | `stream_id` |
| `runtime.speech.recognize.cancel` | console | `stream_id` |
| `runtime.speech.synthesize` | console | `text` (1–4000 characters), `synth_id` (1–64 ASCII letters, digits, `_`, `-`) |
| `runtime.speech.synthesize.cancel` | console | `synth_id` |
| `runtime.admission.status` | read | — |

`tts_preset` is one of `tts.presets` and means a Kokoro voice. Left out it keeps a loaded voice's preset, else
`af_heart`; another preset of the loaded voice loads it again. Unknown params are ignored. `load`, `unload`,
`recognize.end` and `synthesize` answer on the transport's worker lane when it has one; the last two wait at most 120 s.

## Results

**call_settings** — `{barge_in, grace_ms, threshold_multiplier, stop_phrases, rules_revision}`: what a client with its own
microphone needs to let the user talk over the agent as Hermes's voice mode does (`voice_call_rules.py`). Read from the
`voice` config on every call: `barge_in` (default true), `grace_ms` (from `barge_in_grace_seconds`; malformed means 500),
`threshold_multiplier` (0: the rule's default), `stop_phrases` in lower case (`[]` turns stopping off).

`rules_revision` names the shared rule vectors, `tests/fixtures/voice_call_rules/vectors.json`, by their digest. It moves on
any change of that file, which `python -m tests.agent_runtime._voice_call_rule_vectors --write` writes from the live rules.
A client whose port was checked against another revision keeps its half-duplex call. A client adds no setting of its own.

**status** — `{contract, stt: SLOT, tts: SLOT, streams, admission: ADMISSION}`; `streams` counts the open ones. A SLOT:

```
{state, reason, model_path, engine, reserved_bytes, unloaded_reason,
 disk_bytes?,                    # available
 missing?, model_type?, error?,  # why it is unavailable
 device, compute_type, input_sample_rate, input_encoding,    # stt
 voice_family?, sample_rate, presets, preset}                # tts: "piper" | "kokoro"; [] and null for Piper
```

| state | meaning |
|---|---|
| `unavailable` | `reason`, below |
| `available` | files complete, engine importable, not loaded |
| `loading`, `unloading` | under way |
| `loaded` | ready; `reserved_bytes` is its reservation |

| reason | |
|---|---|
| `model_unset`, `model_not_local`, `model_missing` | no path, not an absolute local one, nothing there |
| `model_partial` | `missing` names absent, empty or unreadable files |
| `model_unsupported` | STT: complete, but `config.json` names another `model_type` than its engine's |
| `phonemizer_missing` | TTS: `missing` names the files |
| `preset_unknown`, `preset_unsupported` | not in the voices file; a preset on a Piper voice |
| `engine_missing` | the speech pack is not there, or is and is [left out](04-boot-and-lifecycle.md) (+`engine_problem`: `damaged`, `held`, `unverified`); said before the folder is looked at, once a model is named |
| `load_failed` | the last load raised; `error.error_class` |

`unloaded_reason` is how the last model left: `unloaded`, `evicted`, `replaced` or `closed`.

**load** — `{contract, results: {stt?, tts?}, …status}`. A result is `{state, reason, …}`: `loaded`; `unavailable` with a
reason above; `loading` / `load_in_progress`; or `refused` with `over_budget` (+`pool`, `requested_bytes`,
`capacity_bytes`, `reserved_bytes`, `holders`), `model_in_use` (another model is working) or `unload_in_progress`. A
refused load is a result, never an error, and one model's failure does not stop the other.

**unload** — `status`'s answer. It ends that direction's open streams or syntheses, waits for the running pass and only
then frees the reservation.

**recognize.begin** — `{contract, stream_id, partials, sample_rate, encoding, max_chunk_bytes: 65536, max_seconds: 120}`.
`partials: false`: the connection takes no notifications, only the final reply comes.

**recognize.push** — `{contract, stream_id, seq, audio_ms}`, the audio so far. **recognize.cancel** — `{contract, stream_id,
cancelled: true}`.

**recognize.end** — `{contract, stream_id, text, audio_ms, partials, adopted_partial, final_latency_ms}`. `partials` is
their count; `adopted_partial`: the last one covered every byte and is the final.

**synthesize** — after the chunk events `{contract, synth_id, cancelled, sample_rate, channels: 1, encoding: "pcm_s16le",
chunks, bytes, audio_ms, first_chunk_ms, elapsed_ms}`. **synthesize.cancel** — `{contract, synth_id, cancelled}`, false when
this connection has no such synthesis. It stops further chunks; a sentence being computed ends first.

**admission.status** — `{contract, shared_memory, pools: {name: {capacity_bytes, reserved_bytes}}, reservations: [{holder,
kind, pool, resource, bytes, evictable, idle, evicting}], refusals, evictions}`.

## Events (notifications to the caller's own connection)

| method | params |
|---|---|
| `runtime.speech.recognize.partial` | `{stream_id, index, text, audio_ms}`: a preview the final replaces |
| `runtime.speech.recognize.final` | the `recognize.end` result without `contract` |
| `runtime.speech.synthesize.chunk` | `{synth_id, seq, sample_rate, audio}`, `seq` from 0; the reply follows the last one |

**A chat reply, sentence by sentence.** An agent's turn also sends `plugin.eternia-harness.spoken_sentence` `{index, text,
final}` on the chat's own stream: the visible reply cut into sentences, reasoning, code and tables left out
(`spoken_reply.py`, `spoken_turn.py`; sent by `plugins/eternia-harness/`). At the turn's end the sentences are matched
with the visible text, what is missing follows, and the last one is `final`, empty when nothing was left. A reader ends
on `final`, never on silence. It needs no loaded voice.

## Audio framing

**Base64 PCM inside ordinary JSON-RPC frames, no side channel.**

- In: `pcm_s16le`, mono, 16 kHz, 32 000 bytes a second. The client resamples. One push holds at most 64 KiB decoded (2 s).
- Out: `pcm_s16le`, mono, at the voice's rate (a Piper voice's own, 24 000 Hz for Kokoro), at most 32 KiB raw a chunk.

## Streaming recognition

Every pass decodes the take so far. The first partial runs after 300 ms of audio, later ones after 600 ms of new audio,
one pass at a time; the final waits behind a partial already running.

`ChunkedRunner` cuts a take every 10 s, in the quietest 200 ms of the 4 s before the boundary, and keeps the text of each
finished chunk, so a pass decodes only the open tail. A cut depends only on audio before its boundary: the cuts of a
growing take never move. Never hand a long take over in one piece: Parakeet's memory grows with its length, and
Whisper's window is 30 s. Decoding is greedy, so a partial and the final are the same computation.

## Latency

Not confirmed 2026-12-23: measured in September 2026 on a desktop CPU of 2019 without its GPU, on onnxruntime 1.29.0; the
pins have moved and nobody measured again. The figures show the order of size, no promise.

| model | first words | final | load | memory after decoding |
|---|---|---|---|---|
| Whisper tiny.en | 0.9 s | 0.4–0.7 s | 2.2 s | +362 MiB |
| Whisper base.en | 1.1–1.9 s | 0.8–1.6 s | 1.4 s | +482 MiB |
| Parakeet TDT 0.6B v2 | 0.1 s | 0.5–1.3 s | 5.5–5.8 s | +0.80 GiB |

| voice | load | first audio, one 5.5 s sentence |
|---|---|---|
| Piper `en_US-ljspeech-medium` | 2.6–3.1 s | 0.3–0.4 s |
| Kokoro `af_heart` | 2.9 s | 1.8–2.1 s |

A Piper voice's session is built with `enable_mem_reuse=False` (`OnnxModel(..., reuse_memory=False)`): onnxruntime's
buffer planning took most of its load. Every other session keeps the default. A Piper sentence with a word the dictionary
lacks starts later: `RT-PIPER-FIRST-AUDIO-LATENCY`.

## Admission — one budget for speech and local models

`agent_runtime/local_llm/model_admission.py` is the process's one authority; speech, local LLMs and the embedding model
([runtime-local-inference-methods](runtime-local-inference-methods.md)) reserve there.

- **Pools** come from upstream's `hermes_cli/local_runtime/hardware.py::probe_budget(planning=True)`: a discrete card gives
  `vram` (its total less upstream's margin) and `ram` (60 % of physical memory). Without one, or with unified memory, there
  is one `ram` pool and a `vram` request lands in it.
- **Reserve before a load, release after the unload.** Check and insert happen under one lock, and an evicted model's bytes
  count until it is gone, so a pool is never over-admitted.
- **Over budget:** the least recently used idle models that can be evicted go (speech models while no stream or synthesis
  is open), else the request is refused `over_budget`. An eviction that fails keeps its bytes.
- **Local LLMs** reserve `llm:<model_id>` with upstream's footprint estimate, never below the file size, in `ram` with
  `gpu_layers: 0` and in `vram` otherwise. A refused load fails with `admission_refused`; they are never evicted.
- **Speech** reserves `ram`: Whisper disk size × 3.5 + 240 MiB, Parakeet × 1 + 256 MiB (`STT_ENGINES`), a voice × 1.5 +
  64 MiB (`models.py`). Parakeet's figure holds only while it decodes in chunks.

## Errors

`error.data.reason` is the branch point.

| code | reason | from |
|---|---|---|
| -32602 | `models_dir_invalid`, `stt_model_invalid`, `tts_voice_invalid`, `tts_preset_invalid` | `status`, `load` |
| -32602 | `which_invalid` | `load`, `unload` |
| -32602 | `audio_format_unsupported` (+`sample_rate`, `encoding`), `language_unsupported` (+`languages`) | `recognize.begin` |
| -32602 | `audio_invalid`: not base64, an odd byte count or over 64 KiB | `recognize.push` |
| -32602 | `text_invalid`; `push_channel_required` (the connection takes no notifications) | `synthesize` |
| -32602 | `synth_id_invalid` | `synthesize`, `synthesize.cancel` |
| 4001 | `stream_not_found`: unknown, ended, or another connection's | `recognize.push/end/cancel` |
| 4090 | `model_not_loaded` (+`model`) | `recognize.begin`, `recognize.end`, `synthesize` |
| 4090 | `too_many_streams` (+`limit`: 4) | `recognize.begin` |
| 4090 | `seq_gap` (+`expected`), `stream_too_long` (+`max_seconds`) | `recognize.push` |
| 4090 | `synth_id_in_use`, `too_many_syntheses` (+`limit`: 8) | `synthesize` |
| 4090 | `load_in_progress`, `unload_in_progress` (+`model`) | `unload` |
| 4090 | `service_unavailable`: no serve behind the call | every `runtime.speech.*` but `call_settings` |
| -32000 | `handler_failed` (+`method`, `error_class`) | anything else |

A stream nobody touched for 60 s is dropped when the next one opens.
