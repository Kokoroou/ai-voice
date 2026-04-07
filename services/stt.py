"""
STT service using Faster-Whisper.
Converts audio bytes (WebM/Opus from browser) to transcript text.
"""
import io
import numpy as np

from app import config

_model = None


def _get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        _model = WhisperModel(
            config.WHISPER_MODEL,
            device=config.WHISPER_DEVICE,
            compute_type=config.WHISPER_COMPUTE_TYPE,
        )
    return _model


def _convert_to_pcm(audio_bytes: bytes) -> np.ndarray:
    """
    Convert WebM/Opus bytes to PCM float32 array at 16kHz mono using PyAV.
    """
    import av

    container = av.open(io.BytesIO(audio_bytes))
    resampler = av.AudioResampler(
        format="fltp",
        layout="mono",
        rate=16000,
    )

    samples = []
    for frame in container.decode(audio=0):
        resampled = resampler.resample(frame)
        for rf in resampled:
            arr = rf.to_ndarray()  # shape: (1, N) float32
            samples.append(arr[0])

    if not samples:
        return np.array([], dtype=np.float32)

    pcm = np.concatenate(samples).astype(np.float32)
    # Normalize to [-1, 1] if not already
    max_val = np.abs(pcm).max()
    if max_val > 1.0:
        pcm = pcm / max_val
    return pcm


def transcribe(audio_bytes: bytes) -> str:
    """
    Transcribe audio bytes to Vietnamese text.
    Returns empty string if no speech detected or transcription fails.
    """
    if len(audio_bytes) < 1000:
        return ""

    pcm = _convert_to_pcm(audio_bytes)
    if len(pcm) < 16000 * 0.5:  # < 0.5s
        return ""

    model = _get_model()
    segments, info = model.transcribe(
        pcm,
        language=config.WHISPER_LANGUAGE,
        beam_size=config.WHISPER_BEAM_SIZE,
        vad_filter=False,
        word_timestamps=False,
        condition_on_previous_text=True,
        temperature=0.0,
        no_speech_threshold=0.6,
    )

    texts = [seg.text.strip() for seg in segments]
    return " ".join(texts).strip()
