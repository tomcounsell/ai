# Local models on a Mac

Which model files on a Valor Mac are required, which belong to a project
and download themselves again, and which nothing uses. Setting up a Mac
installs the required ones ([rollout.md](rollout.md) step 9). A disk
cleanup keeps everything under Required and Kept, whatever its age.
Inventory of all four Macs, 2026-11-21, and one Mac again on
2026-12-02 (Tom: "you should have documentation
on what models are required to run Valor as well as yudame tools").

To see what a Mac holds: `ollama list`, `du -sh ~/.ollama/models
~/.cache/huggingface/hub/models--* ~/.cache/kokoro-onnx ~/.cache/whisper
~/.u2net ~/Library/Application\ Support/YudameTools/Models/*`. A Hugging Face
model's files sit in the cache's shared `blobs/` folder, so `du` on its
`models--` folder alone shows only links. Ollama's `:cloud` entries take no
disk.

## Required

| Model | Size | Where | Used by | Macs | Reinstall |
|---|---|---|---|---|---|
| Parakeet TDT 0.6B v3, ONNX int8 (`istupakov/parakeet-tdt-0.6b-v3-onnx`) | 670 MB | `~/.cache/huggingface/hub` | Valor's voice service transcribes every voice note and audio attachment: `tools/voice.py:75`, model named at `core/settings.py:554` | all four | `$PY -m tools.voice fetch` |
| Silero VAD (`istupakov/silero-vad-onnx`) | 2 MB | `~/.cache/huggingface/hub` | the same service, which cuts long audio into segments: `tools/voice.py:76` | all four | `$PY -m tools.voice fetch` |
| Kokoro v1.0 (`kokoro-v1.0.onnx`, `voices-v1.0.bin`) | 337 MB | `~/.cache/kokoro-onnx` | Valor's speech out when a turn has no Gemini key (else it speaks in the call's Gemini voice), the present skill's `tts.py`: `tools/voice.py:47-50`, `core/settings.py:556`, passed to turns at `core/__main__.py:313` | all four | `$PY -m tools.voice fetch` |
| granite4.1:3b (Ollama) | 2.1 GB | `~/.ollama/models` | Yudame Tools' editor model: tidies dictation, and writes meeting notes on a Mac under 16 GiB (qwen3.5:9b writes them on a larger one). Default at `Sources/YudameToolsKit/LocalModels/Ollama.swift:12`; no Mac overrides `editorModel` | all four | Yudame Tools' Setup page (it downloads without asking where `approveDownloads` is on, three Macs; elsewhere it waits for Download), or `ollama pull granite4.1:3b` |
| Parakeet 0.6B unified, GGUF Q8 (`parakeet-unified-en-0.6b-Q8_0.gguf`) | 731 MB | `~/Library/Application Support/YudameTools/Models/transcribe` | Yudame Tools' speech model for Dictation and Meetings, the "Accurate" choice every Mac has: `Sources/YudameToolsKit/Dictation/SpeechChoice.swift:27,38`, folder at `Sources/YudameTools/Tools/Dictation/DictationTool.swift:175` | all four | Yudame Tools downloads it on its Setup page |
| SpeakerKit (pyannote segmenter, embedder, clusterer) | 11 MB | `~/Library/Application Support/YudameTools/Models/speakers` | Yudame Tools Meetings, telling speakers apart: `Sources/YudameTools/Tools/Meetings/SpeakerSeparator.swift:16` | all four | Yudame Tools downloads it on its Setup page |
| qwen3.5:9b (Ollama) | 7.6 GB | `~/.ollama/models` | Yudame Tools Meetings' notes model on a Mac with 16 GiB or more (a smaller Mac's notes use the editor model): `defaultNotes` at `Sources/YudameToolsKit/LocalModels/Ollama.swift:17`, from yudame-tools a17dae8 (2026-12-02). The nightly Homebrew job's install of that build pulled it on the main Mac unasked at 2026-12-03 04:00-04:11 Bangkok, since `approveDownloads` is on | each with 16 GiB or more | Yudame Tools' Meetings settings, or `ollama pull qwen3.5:9b` |

Yudame Tools' paths are in `yudame/yudame-tools`. Valor's own code runs no
Ollama model. Its judgement calls are hosted ([machine.md](machine.md)), and
its Meet calls are heard by Gemini's live transcriber.

## Kept: a project's, downloads itself again

Keep these. A project Valor works on loads them, and they download again
on first use if removed.

| Model | Size | Where | Used by | Macs holding it |
|---|---|---|---|---|
| nomic-embed-text (Ollama) | 274 MB | `~/.ollama/models` | the memory library's Ollama embedding provider and its tests (`src/popoto/embeddings/ollama.py:60`) | three Macs |
| all-MiniLM-L6-v2 | 92 MB | `~/.cache/huggingface/hub` | the memory library's sentence-transformers provider and benchmarks (`src/popoto/embeddings/sentence_transformers.py:80`) | three Macs |
| openai-whisper `base.pt` | 145 MB | `~/.cache/whisper` | the research service's local podcast transcription, default size (`apps/podcast/tools/transcribe_only.py:35,49`) | three Macs |
| openai-whisper `small.pt` | 484 MB | `~/.cache/whisper` | the same script run with `--model small`; downloaded 2026-11-07 | one Mac |

## Kept: not proven unused

- **tev1:0.8b** (Ollama, 811 MB, the main Mac). This is a local 0.75B decision
  model built from a local file (`FROM` a blob, not the registry), so it
  cannot be pulled again. Nothing in any repository names it, and Valor's
  Jev calls go to the hosted API (`core/settings.py:305`). Ask Tom before
  removing it.

## Held for an open task

Pulled on one Mac on 2026-12-01 (17:10-17:22 UTC) by a Yudame Tools
task comparing local models for meeting notes, and loaded by it since.
Kept while that task is open (inventory 2026-12-02). When it ends, the one
it ships moves to Required and the others are deleted. It shipped
qwen3.5:9b as Meetings' notes model (yudame-tools a17dae8), now under
Required.

| Model | Size | Mac |
|---|---|---|
| gemma4:12b-it-qat (Ollama) | 7.2 GB | the task's Mac |
| granite4.1:8b (Ollama) | 5.3 GB | the task's Mac |

That Mac also lists `gemma4:31b-cloud` and `minimax-m3:cloud`, which
take no disk.

## Deleted 2026-11-21, and since

Every model this inventory found unused, deleted on Tom's word ("you should
know which ones are used and can delete the ones that aren't", 2026-11-21).
Each was checked first on its Mac: not loaded, not read since the inventory,
and its app not installed or not set to use it. 28.6 GB freed in all.

| Model | Size | Macs | Why nothing needed it |
|---|---|---|---|
| gemma4:e2b (Ollama) | 7.2 GB each | three Macs | No code read the vault `.env` settings that named it (removed with it). The old system retired it (`config/models.py:184,201` at `old-system`). Ollama's logs show only granite4.1:3b loading. |
| granite3.2-vision (Ollama) | 2.4 GB | one Mac | Named nowhere. An earlier cleanup (task 7f96f2f1) removed it from the main Mac as unused. |
| mlx-community/whisper-large-v3-turbo, whisper-base.en-mlx; Systran/faster-whisper-small.en; pipecat-ai/smart-turn-v3 | 2.25 GB together | the main Mac | No code names them. One-off transcriptions downloaded the Whisper models; Valor's own path is the voice service. Valor's Meet calls used Smart Turn until 2026-11-05, when they moved to Gemini Live; measured again for P-042 (2026-11-25), it ended a turn in 40% of short pauses and was not taken back. |
| mlx-community/whisper-small.en-mlx | 481 MB | one Mac | As above; downloaded by a turn on 2026-11-21. |
| superwhisper's models, `~/Library/Application Support/superwhisper` | 1.0 GB on one, 562 MB on another | two Macs | The superwhisper app was not installed on these two Macs; the folder was what an uninstall left. |
| u2net (`~/.u2net/u2net.onnx`) | 176 MB | one Mac | rembg's background-removal model; no repository on that Mac uses rembg, and rembg downloads it again on first use. |
| Yudame Tools `canary-180m-flash-Q8_0.gguf` | 218 MB | one Mac | That Mac's Dictation is on Accurate (Parakeet), by default. Choosing Fast downloads Canary again. |
| mlx-community/whisper-medium.en-mlx, whisper-small.en-mlx | 1.5 GB and 481 MB (1.87 GiB freed) | one Mac | Deleted 2026-11-24. A client task downloaded them that day to transcribe a video, and it had ended; no process held them. Valor's own path is the voice service, which transcribed after a restart. |
| mlx-community/whisper-small.en-mlx | 481 MB | one Mac | Deleted 2026-12-25 in a disk cleanup. A turn downloaded it again on 2026-12-08; no code names it and no process held it. The voice service transcribed afterwards. |

A model found unused later is listed here before it is deleted. Deleting:
`ollama rm NAME` for Ollama; `hf cache rm -y model/ORG/NAME` (the `hf` in
Valor's `.venv`) for a Hugging Face model, whose files sit in the hub's
shared `blobs/` folder, so measure that folder or `df` before and after;
Yudame Tools' Disk Cleanup page's Remove for its own models.

## Removed 2026-11-22: superwhisper and Handy

Tom: "Uninstall Superwhisper and handy from all macs" (2026-11-22). Both
are third-party dictation apps that Yudame Tools' Dictation replaced. Each
was uninstalled with `brew uninstall --cask` (not `--zap`, whose `trash:`
stanzas only move files to the Trash), then its folders were deleted by
exact path: Application Support, Caches, HTTPStorages, WebKit, Preferences,
recent-documents entry, and `~/Documents/superwhisper`, which iCloud syncs,
so removing it on one Mac removed it on all four. Neither app had a launch
agent or a running process. Handy (`com.pais.handy`) held no downloaded
model on any Mac: its data was under 1 MB.

| Mac | superwhisper removed | Handy removed |
|---|---|---|
| The main Mac | app 115 MB, models 978 MB, data 9 MB | app 32 MB, data 0.9 MB |
| Mac B | data 9 MB (app already gone; cask entry) | app 32 MB, data 0.5 MB |
| Mac C | app 115 MB, models 727 MB, data 7 MB | app 32 MB |
| Mac D | data 4 MB (app already gone) | app 32 MB, data 0.9 MB |

Handy came back. The vault Brewfile (`~/Desktop/Valor/brew/Brewfile`)
still listed `cask "handy"`, so the nightly Homebrew job's `brew bundle`
installed it again on every Mac at 04:00 on 2026-11-23. On 2026-12-02 the
line was removed from the Brewfile and Handy was uninstalled again on all
four Macs (app 33 MB each). It held no data, because it had not been
opened since.
