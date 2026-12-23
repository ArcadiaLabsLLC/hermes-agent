# Voice models: licences and speed

Which speech models Eternia may ship, and which it may not. Eternia is commercial, so each candidate
is listed with the licence of its **code**, its **weights** and its **training data**. This is a
record, not legal advice; **check** marks a question for the owner or a lawyer.

The choice of models is still open (Eternia queue row `COMP-SPEECH-LICENCES`), which is why this page
stays. What runs today is in
[runtime-speech-methods.md](../agent-runtime-harness/runtime-speech-methods.md); Eternia's catalog
(`packages/eternia_local_models/lib/src/catalog/local_model_catalog_seed.dart`) offers Whisper tiny.en
and base.en, Parakeet, the Piper voices ljspeech, kristin and norman, and Kokoro.

**Not confirmed 2026-12-23:** the licence columns quote the publishers' pages and the speed columns
are one measurement each. Nothing in this repository repeats either: read the linked page again, and
measure again, before a decision rests on a row.

## Two rules the code holds

- **No GPL code in the speech pack.** `piper-tts` and Kokoro's `phonemizer` are GPL-3.0 and bring in
  espeak-ng. The pack ships neither: `agent_runtime/speech/onnx_voice.py` runs the voice files on
  onnxruntime, and `agent_runtime/speech/phonemize.py` makes the phonemes with OpenPhonemizer
  (BSD-3-Clause-Clear) or misaki (Apache-2.0).
- **One engine for speech to text.** Whisper and Parakeet both run through onnx-asr on onnxruntime
  (`agent_runtime/speech/stt_engines.py`); the pack has no faster-whisper and no ctranslate2.

## Speech to text

Current timings are in runtime-speech-methods.md, "Latency — measured".

| Model | Weights | Training data |
|---|---|---|
| Whisper tiny.en / base.en | MIT ([openai/whisper](https://github.com/openai/whisper/blob/main/LICENSE)) | web audio, not disclosed. **check**: provenance |
| Parakeet TDT 0.6B v2 | CC-BY-4.0 ([model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2)): commercial use with attribution; the ONNX export is CC-BY-4.0 too | Granary, published by NVIDIA as commercially usable. **check**: the attribution text for the About box |

## Text to speech: licences

| Candidate | Code | Weights | Training data | Commercial? |
|---|---|---|---|---|
| Piper `ljspeech-medium` | ours | from scratch ([card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/ljspeech/medium/MODEL_CARD)) | [LJ Speech](https://keithito.com/LJ-Speech-Dataset/), public domain | yes |
| Piper `kristin-medium`, `norman-medium`, `cori-high` | ours | from scratch ([cards](https://brycebeattie.com/files/tts/)) | LibriVox, public domain in the US | yes. **check**: outside the US |
| Piper `libritts-high` | ours | from scratch ([card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/libritts/high/MODEL_CARD)) | [LibriTTS](http://www.openslr.org/60/), CC BY 4.0 | yes, with attribution |
| Kokoro 82M | ours | Apache-2.0 ([hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)) | public-domain and permissive audio, plus synthetic audio from closed commercial providers | **check**: whether those providers allow training on it |
| Pocket TTS 100M | MIT ([kyutai-labs/pocket-tts](https://github.com/kyutai-labs/pocket-tts)). The stock sherpa-onnx wheel compiles espeak-ng in, so that path is GPL | CC-BY-4.0 with a prohibited-use clause (no cloning without consent); the sherpa README says "non-commercial" | public sets, among them Emilia, whose original is CC BY-NC 4.0 | **check**: the Emilia split, and the contradiction |
| Chatterbox Nano | MIT ([resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)) | MIT ([card](https://huggingface.co/ResembleAI/chatterbox-nano)) | not disclosed | **check**. Every output carries a watermark |
| Qwen3-TTS 0.6B | Apache-2.0 ([QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)) | Apache-2.0 | sources not named | **check** |

**Piper voices to avoid.** `lessac` is out for its data licence. `joe`, `mike`, `alba`, `vctk`, `aru`
and `libritts_r` are fine-tuned from it, and `amy`, `danny` and `kathleen` (low) from `ryan`
(CC BY-NC-SA). `ryan`, `hfc_*`, `semaine` and `l2arctic` use non-commercial data.

## Text to speech: speed

One run on an 8-core desktop CPU of 2019 with other work going on. RTF is synthesis time divided by
audio length: below 1 is faster than real time. The Piper and Kokoro rows used those projects' own
Python packages, not our runner, whose timings are in runtime-speech-methods.md.

| Candidate | First sentence ready | RTF | Memory | Download | Voices |
|---|---|---|---|---|---|
| Piper medium (ljspeech, kristin, norman) | 0.2 s | 0.06 | 0.1 GB | 64 MB | one each |
| Piper `cori-high` | 0.8 s | 0.24 | 0.2 GB | 114 MB | one |
| Piper `libritts-high` | 0.9 s | 0.23 | 0.2 GB | 137 MB | 904 speakers in one file |
| Kokoro fp32 | 2.0 s | 0.58 | 0.4 GB | 354 MB | 54 presets, no cloning |
| Kokoro int8 | 7.0 s | 1.71 | 0.2 GB | 121 MB | same; slower than fp32, do not ship it |
| Pocket TTS, ONNX int8 | 2.0 s | 0.58 | 0.3 GB | 203 MB | clones |
| Chatterbox Nano, CPU | 38.7 s | 10.5 | 3 GB | 3 GB | clones |
| Chatterbox Nano, high-end GPU | 1.7 s | 0.41 | 2.2 GB VRAM | 3 GB | clones |
| Qwen3-TTS 0.6B, high-end GPU | 15.4 s | 3.43 | 2.4 GB VRAM | 2.5 GB | clones |
| Qwen3-TTS 0.6B, CPU int4 | 28.6 s | 7.69 | 1.7 GB | 1.6 GB | clones |

For a game character's voice only Piper `libritts-high` has a clean licence; every cloning model has
an open **check**. Qwen3-TTS was slower than real time on both devices.
