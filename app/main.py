"""
FastAPI application — half-duplex voice AI over a single WebSocket.

Protocol:
  Client → Server (text):   {"type": "start_recording"}
                             {"type": "stop_recording"}   (fallback)
  Client → Server (binary): raw WebM/Opus audio chunks (250ms each)

  Server → Client (text):   {"type": "session_ready", "session_id": "..."}
                             {"type": "processing"}
                             {"type": "transcript", "text": "..."}
                             {"type": "audio_ready"}
                             {"type": "done"}
                             {"type": "error", "message": "..."}
  Server → Client (binary): WAV audio chunks (TTS output)
"""
import asyncio
import json
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.session import SessionState, session_manager
from app.vad import VADDetector
from services import llm, stt, tts

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = FastAPI(title="Voice AI", version="1.0")

app.mount("/static", StaticFiles(directory="frontend"), name="static")


@app.get("/")
async def index():
    with open("frontend/index.html", encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.get("/health")
async def health():
    return JSONResponse({"status": "ok", "sessions": session_manager.count()})


@app.on_event("startup")
async def startup():
    asyncio.create_task(session_manager.cleanup_loop())
    log.info("Voice AI ready on %s:%s", config.HOST, config.PORT)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()

    session = await session_manager.create(ws)
    if session is None:
        await _send_json(ws, {"type": "error", "message": "Server full (max 5 sessions)"})
        await ws.close(code=1008)
        return

    log.info("Session created: %s", session.session_id)
    await _send_json(ws, {"type": "session_ready", "session_id": session.session_id})

    vad = VADDetector()
    audio_buffer: bytearray = bytearray()

    try:
        while True:
            message = await ws.receive()

            if message["type"] == "websocket.disconnect":
                break

            # ── Text control messages ─────────────────────────────────────
            if "text" in message and message["text"]:
                ctrl = json.loads(message["text"])
                msg_type = ctrl.get("type")

                if msg_type == "start_recording":
                    if session.state == SessionState.idle:
                        session.state = SessionState.recording
                        audio_buffer.clear()
                        vad.reset()
                        log.debug("[%s] Recording started", session.session_id)

                elif msg_type == "stop_recording":
                    # Manual stop fallback — process whatever we have
                    if session.state == SessionState.recording and len(audio_buffer) > 0:
                        session.state = SessionState.idle
                        await _process_turn(session, ws, bytes(audio_buffer), vad)
                        audio_buffer.clear()
                        vad.reset()

            # ── Binary audio frames ───────────────────────────────────────
            elif "bytes" in message and message["bytes"]:
                if session.state != SessionState.recording:
                    continue

                chunk: bytes = message["bytes"]
                audio_buffer.extend(chunk)
                session.touch()

                # Feed to VAD — auto-trigger when silence detected
                end_detected = await _check_vad_with_chunk(vad, chunk)
                if end_detected:
                    log.debug("[%s] VAD end-of-speech detected", session.session_id)
                    session.state = SessionState.idle
                    await _process_turn(session, ws, bytes(audio_buffer), vad)
                    audio_buffer.clear()
                    vad.reset()

    except WebSocketDisconnect:
        log.info("Session disconnected: %s", session.session_id)
    except Exception as e:
        log.exception("Session error %s", session.session_id)
        try:
            await _send_json(ws, {"type": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        await session_manager.remove(session.session_id)
        log.info("Session removed: %s", session.session_id)


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _send_json(ws: WebSocket, data: dict):
    await ws.send_text(json.dumps(data, ensure_ascii=False))


async def _check_vad_with_chunk(vad: VADDetector, chunk: bytes) -> bool:
    """
    Decode the latest audio chunk to PCM and feed into VAD.
    Returns True when end-of-speech is detected.
    """
    import io
    import numpy as np
    import av

    loop = asyncio.get_event_loop()

    def decode_chunk() -> "np.ndarray":
        try:
            container = av.open(io.BytesIO(chunk))
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
            samples = []
            for frame in container.decode(audio=0):
                for rf in resampler.resample(frame):
                    samples.append(rf.to_ndarray()[0])
            if not samples:
                return np.array([], dtype=np.float32)
            pcm = np.concatenate(samples).astype(np.float32)
            mx = np.abs(pcm).max()
            if mx > 1.0:
                pcm /= mx
            return pcm
        except Exception:
            return np.array([], dtype=np.float32)

    pcm = await loop.run_in_executor(None, decode_chunk)
    if len(pcm) == 0:
        return False
    return vad.feed(pcm)


async def _process_turn(session, ws: WebSocket, audio_bytes: bytes, vad: VADDetector):
    """
    Full STT → LLM (streaming) → TTS (streaming per sentence) pipeline for one turn.
    """
    session.state = SessionState.processing
    await _send_json(ws, {"type": "processing"})

    # 1. STT ──────────────────────────────────────────────────────────────────
    loop = asyncio.get_event_loop()
    transcript = await loop.run_in_executor(None, stt.transcribe, audio_bytes)
    log.info("[%s] STT: %r", session.session_id, transcript)

    if not transcript:
        session.state = SessionState.idle
        await _send_json(ws, {"type": "idle"})
        return

    await _send_json(ws, {"type": "transcript", "text": transcript})
    session.add_message("user", transcript)

    # 2. LLM + TTS streaming ──────────────────────────────────────────────────
    session.state = SessionState.speaking
    await _send_json(ws, {"type": "audio_ready"})

    full_response = ""
    sentence_buffer = ""
    SENTENCE_END = frozenset(".!?。！？")

    async for token in llm.stream_response(session.conversation_history):
        full_response += token
        sentence_buffer += token

        # Flush when a sentence ends
        stripped = sentence_buffer.rstrip()
        if stripped and stripped[-1] in SENTENCE_END:
            await _send_tts_chunk(ws, stripped)
            sentence_buffer = ""

    # Flush any trailing text
    if sentence_buffer.strip():
        await _send_tts_chunk(ws, sentence_buffer.strip())

    session.add_message("assistant", full_response)
    log.info("[%s] Response: %r", session.session_id, full_response)

    await _send_json(ws, {"type": "done"})
    session.state = SessionState.idle


async def _send_tts_chunk(ws: WebSocket, text: str):
    try:
        wav = await tts.synthesize(text)
        await ws.send_bytes(wav)
    except Exception as e:
        log.warning("TTS error for %r: %s", text, e)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, reload=True)
