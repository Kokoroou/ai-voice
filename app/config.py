import os
from dotenv import load_dotenv

load_dotenv()

# Server
HOST: str = os.getenv("HOST", "0.0.0.0")
PORT: int = int(os.getenv("PORT", "8000"))
MAX_SESSIONS: int = int(os.getenv("MAX_SESSIONS", "5"))
SESSION_TIMEOUT_SEC: int = int(os.getenv("SESSION_TIMEOUT_SEC", "600"))

# VAD
VAD_THRESHOLD: float = float(os.getenv("VAD_THRESHOLD", "0.5"))
VAD_MIN_SILENCE_MS: int = int(os.getenv("VAD_MIN_SILENCE_MS", "600"))
VAD_SPEECH_PAD_MS: int = int(os.getenv("VAD_SPEECH_PAD_MS", "100"))

# STT
WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "small")
WHISPER_LANGUAGE: str = os.getenv("WHISPER_LANGUAGE", "vi")
WHISPER_BEAM_SIZE: int = int(os.getenv("WHISPER_BEAM_SIZE", "5"))
WHISPER_DEVICE: str = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

# LLM
LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "anthropic")
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "512"))
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.7"))

# TTS
TTS_ENGINE: str = os.getenv("TTS_ENGINE", "piper")
PIPER_MODEL_PATH: str = os.getenv("PIPER_MODEL_PATH", "./models/vi_VN-vivos-x_low.onnx")
PIPER_LENGTH_SCALE: float = float(os.getenv("PIPER_LENGTH_SCALE", "1.0"))
PIPER_SENTENCE_SILENCE: float = float(os.getenv("PIPER_SENTENCE_SILENCE", "0.3"))

SYSTEM_PROMPT: str = os.getenv(
    "SYSTEM_PROMPT",
    "Bạn là trợ lý AI thân thiện, trả lời ngắn gọn bằng tiếng Việt. "
    "Mỗi câu trả lời không quá 3-4 câu để phù hợp với hội thoại giọng nói.",
)
