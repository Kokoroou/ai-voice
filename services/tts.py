"""
TTS service using Piper TTS.
Converts text to WAV audio bytes, streaming sentence by sentence.
"""
import asyncio
import io
import re
import subprocess
import wave
from typing import AsyncIterator

from app import config

# Sentence boundary pattern
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|(?<=[.!?])$")


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences for streaming TTS."""
    parts = _SENTENCE_END.split(text.strip())
    return [p.strip() for p in parts if p.strip()]


def _synthesize_wav(text: str) -> bytes:
    """
    Run piper to synthesize a single text chunk.
    Returns WAV bytes.
    """
    cmd = [
        "piper",
        "--model", config.PIPER_MODEL_PATH,
        "--length-scale", str(config.PIPER_LENGTH_SCALE),
        "--sentence-silence", str(config.PIPER_SENTENCE_SILENCE),
        "--output-raw",
    ]

    result = subprocess.run(
        cmd,
        input=text.encode("utf-8"),
        capture_output=True,
        timeout=30,
    )

    if result.returncode != 0:
        raise RuntimeError(f"Piper error: {result.stderr.decode()}")

    # Piper --output-raw gives raw 16-bit PCM at 22050Hz mono.
    # Wrap it in a WAV container so browser can decode it.
    raw_pcm = result.stdout
    return _pcm_to_wav(raw_pcm, sample_rate=22050, channels=1, sampwidth=2)


def _pcm_to_wav(pcm: bytes, sample_rate: int, channels: int, sampwidth: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


async def stream_audio(text: str) -> AsyncIterator[bytes]:
    """
    Stream WAV audio chunks sentence by sentence.
    Each yielded bytes value is a complete WAV file for one sentence.
    """
    sentences = _split_sentences(text)
    if not sentences:
        return

    loop = asyncio.get_event_loop()
    for sentence in sentences:
        # Run blocking piper call in thread pool
        wav_bytes = await loop.run_in_executor(None, _synthesize_wav, sentence)
        yield wav_bytes


async def synthesize(text: str) -> bytes:
    """Synthesize full text to a single WAV blob (non-streaming)."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _synthesize_wav, text)
