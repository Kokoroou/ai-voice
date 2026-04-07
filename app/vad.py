"""
VAD wrapper using silero-vad.
Detects end-of-speech from a stream of PCM float32 chunks (16kHz, mono).
"""
import numpy as np

from app import config

# Window size required by silero model (512 samples = 32ms at 16kHz)
WINDOW_SIZE = 512
SAMPLE_RATE = 16000


class VADDetector:
    def __init__(self):
        import torch
        from silero_vad import load_silero_vad, get_speech_timestamps  # noqa: F401

        self._model = load_silero_vad()
        self._torch = torch
        self.reset()

    def reset(self):
        """Call before each new recording session."""
        self._buffer = np.array([], dtype=np.float32)
        self._speech_frames = 0
        self._silence_frames = 0
        self._in_speech = False
        # Reset model internal state
        self._model.reset_states()

    def feed(self, pcm_float32: np.ndarray) -> bool:
        """
        Feed audio samples. Returns True when end-of-speech is detected.
        pcm_float32: numpy array float32, 16kHz, mono, values in [-1, 1]
        """
        self._buffer = np.concatenate([self._buffer, pcm_float32])

        end_of_speech = False
        min_silence_frames = int(
            config.VAD_MIN_SILENCE_MS * SAMPLE_RATE / 1000 / WINDOW_SIZE
        )

        while len(self._buffer) >= WINDOW_SIZE:
            chunk = self._buffer[:WINDOW_SIZE]
            self._buffer = self._buffer[WINDOW_SIZE:]

            tensor = self._torch.from_numpy(chunk).unsqueeze(0)
            prob = self._model(tensor, SAMPLE_RATE).item()

            if prob >= config.VAD_THRESHOLD:
                self._in_speech = True
                self._speech_frames += 1
                self._silence_frames = 0
            else:
                if self._in_speech:
                    self._silence_frames += 1
                    if self._silence_frames >= min_silence_frames:
                        end_of_speech = True

        return end_of_speech


# Singleton
_vad_instance: VADDetector | None = None


def get_vad() -> VADDetector:
    global _vad_instance
    if _vad_instance is None:
        _vad_instance = VADDetector()
    return _vad_instance
