# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the server

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
# or
python -m app.main
```

Health check: `GET http://localhost:8000/health`

## Architecture

Half-duplex voice AI pipeline over a single WebSocket connection. Each user turn flows: **VAD → STT → LLM → TTS**, all coordinated in `app/main.py`.

### WebSocket protocol (`/ws`)

One connection handles everything — binary frames carry audio, text frames carry JSON control messages.

**Client → Server:**
- `{"type": "start_recording"}` — client begins sending audio chunks
- `{"type": "stop_recording"}` — manual fallback if VAD doesn't fire
- Binary: WebM/Opus chunks (250 ms each, 16 kHz mono)

**Server → Client:**
- `{"type": "session_ready", "session_id": "..."}` — on connect
- `{"type": "processing"}` / `{"type": "transcript", "text": "..."}` / `{"type": "audio_ready"}` / `{"type": "done"}` — turn lifecycle
- Binary: WAV chunks from TTS (one per sentence, streamed)

### Pipeline flow per turn (`app/main.py: _process_turn`)

1. `stt.transcribe(audio_bytes)` — blocking, run in thread pool via `run_in_executor`
2. `llm.stream_response(conversation_history)` — async token stream
3. Tokens accumulated into sentences; each complete sentence → `tts.synthesize(sentence)` → `ws.send_bytes(wav)`
4. `{"type": "done"}` sent after all sentences flushed

### Key design constraints

- **Max 5 concurrent sessions** — enforced in `SessionManager.create()`; returns `None` and sends 503-equivalent if exceeded
- **In-memory only** — no database; all session state (conversation history, state machine) lives in `session_manager._sessions`
- **Per-session VAD** — each `VADDetector` instance in `main.py` is session-scoped and reset after each turn
- **Sentence-level TTS streaming** — LLM tokens are buffered until a sentence-ending character (`.!?。！？`) before calling TTS, so the user hears the first sentence while the rest generates

### Config

All config lives in `app/config.py`, read from `.env` via `python-dotenv`. No hardcoded values in logic files. Copy `.env.example` to `.env` to start.

Key env vars:
- `LLM_PROVIDER` — `anthropic` (default) or `ollama`
- `ANTHROPIC_API_KEY` — required when using Claude
- `WHISPER_MODEL` — `small` (default for Phase 1) or `medium`
- `PIPER_MODEL_PATH` — path to `.onnx` model file

### Audio format chain

| Segment | Format |
|---|---|
| Browser → WebSocket | WebM/Opus, 16 kHz, mono |
| WebSocket → VAD/STT | PCM float32, 16 kHz, mono (decoded via PyAV in `stt._convert_to_pcm`) |
| TTS → WebSocket | WAV, 22 050 Hz, mono, 16-bit PCM |
| WebSocket → Browser | `AudioContext.decodeAudioData()` handles WAV natively |

### Roadmap phases

- **Phase 1 (current):** FastAPI + Faster-Whisper + Claude API + Piper TTS — no Pipecat
- **Phase 2:** Refactor to Pipecat pipeline (`pipecat-ai[silero,websockets]`)
- **Phase 3:** Replace Claude API with Ollama (`qwen2.5:7b`)
- **Phase 4:** VAD tuning, Kokoro TTS option
- **Phase 5:** VPS deploy (Nginx + WSS + systemd)

Do not introduce Pipecat or other pipeline frameworks until Phase 2.
