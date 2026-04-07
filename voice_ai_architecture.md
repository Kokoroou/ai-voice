# Realtime Voice AI — Thiết Kế Kiến Trúc Hệ Thống

## Metadata
- **Mô hình hội thoại:** Half-duplex (một bên nói tại một thời điểm)
- **Người dùng đồng thời tối đa:** 5
- **Backend:** Python / FastAPI
- **AI services:** Self-hosted hoàn toàn (không phụ thuộc API ngoài ở production)
- **Môi trường ban đầu:** Localhost

---

## Tổng quan luồng xử lý

```
[User nói vào mic]
      │  MediaRecorder API (WebM/Opus, 16kHz, mono)
      ▼
[WebSocket Client] ──────────────────────────────────► [WebSocket Server / FastAPI]
                                                               │
                                                    [VAD — silero-vad]
                                                    Phát hiện im lặng → kích hoạt pipeline
                                                               │
                                                    [STT — Faster-Whisper]
                                                    Audio → Text transcript
                                                               │
                                                    [LLM — Ollama / Claude API]
                                                    Text + history → Response (stream)
                                                               │
                                                    [TTS — Piper TTS]
                                                    Text (từng câu) → Audio chunk
                                                               │
[Web Audio API phát audio] ◄─────────────────────── [WebSocket Server stream về]
```

**Nguyên tắc half-duplex:** Khi server đang gửi audio về (`state = speaking`), frontend block hoàn toàn việc thu âm mới. Không cần echo cancellation hay xử lý đồng thời hai luồng audio.

---

## 1. Frontend (Browser)

### 1.1 Trạng thái UI

Frontend quản lý 4 trạng thái tuần tự, không overlap:

```
idle → recording → processing → speaking → idle
```

- `idle`: Chờ, mic không hoạt động
- `recording`: MediaRecorder đang chạy, audio stream lên server
- `processing`: Server đang xử lý, UI hiện indicator, chặn thu âm
- `speaking`: Đang phát audio AI, chặn thu âm

### 1.2 MediaRecorder API

**Mục đích:** Thu âm từ microphone, tạo audio chunks gửi lên server qua WebSocket.

**Cấu hình:**
```
mimeType:       audio/webm;codecs=opus
audioBitsPerSecond: 16000
sampleRate:     16000 Hz
channelCount:   1 (mono)
timeslice:      250 (ms) — gọi ondataavailable mỗi 250ms
```

**Lý do chọn các giá trị này:**
- Opus/WebM được hỗ trợ rộng nhất trên Chrome và Firefox
- 16kHz là sample rate tối thiểu cho STT chất lượng tốt, tiết kiệm bandwidth hơn 44.1kHz
- 250ms timeslice cân bằng giữa overhead HTTP và latency pipeline
- Mono đủ cho speech, nhẹ hơn 50% so với stereo

### 1.3 WebSocket Client

**Mục đích:** Một connection duy nhất cho cả upload audio (binary frames) và nhận control messages + audio về (binary + text frames).

**Cấu hình:**
```
URL:                ws://localhost:8000/ws/{session_id}
binary type:        arraybuffer
reconnect strategy: exponential backoff — 1s, 2s, 4s, 8s, tối đa 30s
heartbeat:          ping mỗi 30s (giữ connection qua proxy)
max message size:   512 KB
```

**Control messages (JSON text frames):**
```json
// Client → Server
{ "type": "start_recording" }
{ "type": "stop_recording" }

// Server → Client
{ "type": "audio_ready" }
{ "type": "done" }
{ "type": "error", "message": "..." }
{ "type": "transcript", "text": "..." }
```

**Audio frames:** Binary ArrayBuffer, gửi trực tiếp không wrap JSON.

### 1.4 Web Audio API

**Mục đích:** Nhận audio chunks từ WebSocket và phát liên tục không bị ngắt quãng.

**Cấu hình:**
```
latencyHint:        'interactive'
sampleRate:         22050 Hz (match Piper TTS output)
```

**Playback strategy:**
- Dùng `AudioContext.decodeAudioData()` để decode WAV chunk
- Schedule mỗi chunk bằng `AudioBufferSourceNode.start(nextStartTime)`
- `nextStartTime += buffer.duration` để nối tiếp không gap
- Khi nhận `{ "type": "done" }` từ server → chuyển state về `idle`

---

## 2. Backend — FastAPI

### 2.1 Cấu trúc thư mục

```
project/
├── main.py              # FastAPI app, khởi động uvicorn, WebSocket endpoint
├── pipeline.py          # Pipecat pipeline definition cho mỗi session
├── session.py           # SessionManager, SessionState dataclass
├── vad.py               # Wrapper silero-vad
├── config.py            # Tất cả config đọc từ env/file .env
├── services/
│   ├── stt.py           # Faster-Whisper wrapper
│   ├── llm.py           # Ollama / Claude API wrapper
│   └── tts.py           # Piper TTS wrapper
├── models/              # Chứa file .onnx của Piper, model Whisper cache
└── .env                 # Config values (không commit git)
```

### 2.2 WebSocket Endpoint

**Endpoint:** `ws://host:8000/ws/{session_id}`

**Cấu hình:**
```
max_connections:    5 (trả 503 nếu vượt)
session_timeout:    600s (10 phút không hoạt động → auto close)
session_id:         UUID v4, do client tạo hoặc GET /session để lấy mới
concurrency model:  asyncio — mỗi session là 1 coroutine, không dùng thread
```

**Lifecycle:**
1. Client connect → tạo Session object → khởi động Pipecat pipeline task
2. Mỗi binary frame nhận được → forward vào pipeline input queue
3. Pipeline output → gửi về client
4. Client disconnect hoặc timeout → cancel pipeline task → xóa Session

### 2.3 Session State

**Session object (dataclass):**
```python
session_id:           str (UUID4)
created_at:           float (unix timestamp)
last_activity:        float (unix timestamp, cập nhật sau mỗi message)
state:                Enum[idle, recording, processing, speaking]
conversation_history: List[Dict]  # format: [{"role": "user/assistant", "content": "..."}]
websocket:            WebSocket
pipeline_task:        asyncio.Task
```

**Conversation history:**
```
max_tokens_tổng:    4096 tokens (bao gồm system prompt + history + response)
khi đầy:            sliding window — xóa cặp user/assistant cũ nhất
system prompt:      lưu riêng, không bao giờ bị xóa
format:             OpenAI messages format (tương thích cả Ollama lẫn Anthropic)
persist:            in-memory — mất khi restart; có thể dump JSON ra file nếu cần
```

---

## 3. VAD — Voice Activity Detection

**Thư viện:** `silero-vad` (PyPI)

**Mục đích:** Phát hiện khi nào người dùng ngừng nói để cắt audio và gửi vào STT. Đây là thành phần ảnh hưởng nhiều nhất đến cảm giác tự nhiên của cuộc hội thoại.

### 3.1 Cấu hình

```
model:                  silero_vad.jit (TorchScript, ~1.8MB)
input format:           PCM int16, mono, 16000 Hz
chunk_size:             512 samples (= 32ms, yêu cầu cố định của model)
threshold:              0.5
min_silence_duration_ms: 600
min_speech_duration_ms:  200
speech_pad_ms:          100
window_size_samples:    512 (không thay đổi)
```

### 3.2 Hướng dẫn tune tham số

| Tham số | Default | Khi nào điều chỉnh |
|---|---|---|
| `threshold` | 0.5 | Tăng lên 0.65–0.7 nếu VAD trigger nhầm với tiếng ồn nền hoặc nhạc |
| `min_silence_duration_ms` | 600 | Tăng lên 800–1000 nếu user hay ngừng giữa câu khi suy nghĩ |
| `min_silence_duration_ms` | 600 | Giảm xuống 400 nếu muốn response nhanh hơn, user không hay ngắt câu |
| `min_speech_duration_ms` | 200 | Tăng lên 300 để loại bỏ âm ngắn không phải speech (ho, tiếng động) |
| `speech_pad_ms` | 100 | Tăng lên 200 nếu STT hay bị cắt mất âm đầu hoặc cuối câu |

### 3.3 Tích hợp với Pipecat

Pipecat có sẵn `SileroVADAnalyzer` — không cần tự wrap. Khi VAD detect `end of speech`, Pipecat tự động trigger STT processor với audio buffer đã tích lũy.

---

## 4. Pipecat — Pipeline Orchestration

**Package:** `pipecat-ai[silero,websockets]`

**Mục đích:** Điều phối luồng dữ liệu giữa các AI service. Mỗi service là một Processor độc lập. Thay thế service = thay đổi 1 dòng config.

### 4.1 Pipeline structure

```
WebsocketServerTransport.input()
        │  AudioRawFrame (PCM bytes)
        ▼
SileroVADAnalyzer
        │  VADState event khi detect end-of-speech
        ▼
STTService (Faster-Whisper)
        │  TranscriptionFrame (text string)
        ▼
LLMService (Ollama / Claude)
        │  TextFrame stream (tokens)
        ▼
TTSService (Piper)
        │  AudioRawFrame (WAV chunks, theo câu)
        ▼
WebsocketServerTransport.output()
```

### 4.2 Sentence-level streaming (giảm latency TTS)

LLM stream tokens → gom thành câu hoàn chỉnh → gửi từng câu vào TTS ngay lập tức.

```
Điều kiện kết thúc câu: gặp ký tự . ! ? hoặc \n
Buffer tối thiểu:       20 ký tự (tránh TTS nhận câu quá ngắn)
```

Kết quả: người dùng nghe câu đầu tiên trong khi câu thứ hai đang được generate.

---

## 5. STT — Faster-Whisper

**Package:** `faster-whisper`

**Mô tả:** Implementation Whisper dùng CTranslate2. Nhanh hơn Whisper gốc ~4x, tiêu thụ ít RAM hơn.

### 5.1 Cấu hình model

```
model_size:     medium   (khuyến nghị — cân bằng tốt cho tiếng Việt)
                small    (backup — nhanh hơn 2x, dùng khi CPU yếu)
device:         cpu      (chuyển sang cuda nếu có GPU NVIDIA)
compute_type:   int8     (CPU); float16 (GPU)
download_root:  ~/.cache/huggingface/hub  (tự động lần đầu, ~1.5GB cho medium)
```

### 5.2 Tham số transcribe()

```python
language                    = "vi"     # Bỏ qua detect ngôn ngữ, tiết kiệm ~200ms
beam_size                   = 5        # Giảm xuống 3 nếu cần nhanh hơn
vad_filter                  = False    # Đã có VAD riêng ở trước, tắt để tránh double
word_timestamps             = False    # Không cần, bật sẽ chậm hơn
condition_on_previous_text  = True     # Dùng transcript trước cải thiện accuracy
temperature                 = 0.0      # Deterministic
compression_ratio_threshold = 2.4      # Giữ default — lọc output lỗi
no_speech_threshold         = 0.6      # Tăng nếu nhiều false positive (tạp âm)
```

### 5.3 Audio input yêu cầu

```
format:         PCM float32
sample_rate:    16000 Hz
channels:       1 (mono)
min_duration:   0.5s (audio ngắn hơn → kết quả kém)
```

**Convert từ WebM/Opus sang PCM float32:**
- Dùng `av` (PyAV) — nhanh hơn subprocess ffmpeg, không spawn process mới
- Normalize amplitude về [-1.0, 1.0] trước khi feed vào model

---

## 6. LLM

### 6.1 Option A — Claude API (giai đoạn prototype)

```
model:          claude-haiku-4-5    # Nhanh nhất, đủ tốt cho conversation
max_tokens:     512
temperature:    0.7
stream:         True
api_key:        đọc từ env ANTHROPIC_API_KEY
```

Dùng Claude API ở giai đoạn đầu để đảm bảo chất lượng khi chưa tune Ollama.

### 6.2 Option B — Ollama (self-hosted, production)

```
base_url:       http://localhost:11434
model:          qwen2.5:7b         # Hỗ trợ tiếng Việt tốt nhất trong các model nhỏ
                gemma3:4b          # Backup — nhẹ hơn, dùng cho máy < 16GB RAM
quantization:   Q4_K_M             # Cân bằng chất lượng và tốc độ
RAM tối thiểu:  16GB cho 7B; 8GB cho 4B
API format:     OpenAI-compatible (/api/chat)
stream:         True
```

**Cài Ollama:**
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b
```

### 6.3 Tham số generation (áp dụng cho cả hai option)

```
temperature:        0.7    # 0.5 nếu cần phản hồi chính xác hơn
top_p:              0.9
max_tokens:         512    # Tăng nếu cần câu trả lời dài hơn
presence_penalty:   0.1    # Khuyến khích đề cập chủ đề mới
frequency_penalty:  0.1    # Giảm lặp từ ngữ
stop:               ["User:", "\n\nUser"]
```

### 6.4 System prompt

```
Độ dài tối đa:  200 tokens
Lưu trữ:        Riêng biệt, không nằm trong conversation_history
Vị trí:         Luôn là message đầu tiên với role "system"
```

---

## 7. TTS — Piper TTS

**Package:** `piper-tts` (PyPI) hoặc binary từ GitHub releases

**Mô tả:** TTS nhẹ (~30–60MB model), nhanh (real-time factor >5x trên CPU), chạy offline hoàn toàn.

### 7.1 Cấu hình

```
model tiếng Việt:   vi_VN-vivos-x_low.onnx    # Nhanh nhất
                    vi_VN-vivos-medium.onnx    # Chất lượng hơn, chậm hơn ~2x
output format:      WAV, 22050 Hz, mono, 16-bit PCM
load strategy:      Load model một lần khi khởi động server, giữ trong memory
```

### 7.2 Tham số synthesis

```
length_scale:       1.0    # Tốc độ nói. 0.85 = nhanh hơn. 1.2 = chậm hơn
noise_scale:        0.667  # Variation giọng nói — giữ default
noise_w:            0.8    # Variation timing — giữ default
sentence_silence:   0.3    # Giây im lặng giữa câu. Tăng lên 0.4 nếu nghe vội
output_raw:         True   # Raw PCM thay vì WAV header để stream nhanh hơn
speaker_id:         0      # Model vivos có 1 giọng
```

### 7.3 Kokoro TTS — Lựa chọn thay thế

```
package:        kokoro (PyPI)
model size:     ~82MB
chất lượng:     Tốt hơn Piper, đặc biệt tiếng Việt multilingual
tốc độ:         Chậm hơn Piper ~2–3x trên CPU
khi nên dùng:   Khi chất lượng giọng nói quan trọng hơn latency
```

---

## 8. Audio Format Flow

Bảng này mô tả format audio tại từng điểm trong pipeline. Convert sai format là nguyên nhân phổ biến nhất của silent failure.

| Đoạn đường | Format | Convert bằng |
|---|---|---|
| Browser → WebSocket | WebM/Opus, 16kHz, mono | MediaRecorder (tự động) |
| WebSocket → VAD | PCM int16, 16kHz, mono | `av` (PyAV) decode |
| VAD → Faster-Whisper | PCM float32, 16kHz, mono, numpy array | `numpy.frombuffer()` + normalize |
| Faster-Whisper output | UTF-8 string | — |
| String → Piper input | UTF-8 string | encode bytes nếu dùng subprocess |
| Piper output | WAV hoặc raw PCM, 22050Hz, mono | đọc stdout |
| WebSocket → Browser | Binary frame chứa WAV bytes | — |
| Browser playback | Decode tự động | `AudioContext.decodeAudioData()` |

---

## 9. Config tổng hợp

Toàn bộ config đặt trong `config.py`, đọc từ biến môi trường qua `python-dotenv`. Không hardcode trong logic code.

```python
# Server
HOST                        = "0.0.0.0"      # "127.0.0.1" cho localhost-only
PORT                        = 8000
MAX_SESSIONS                = 5
SESSION_TIMEOUT_SEC         = 600

# VAD
VAD_THRESHOLD               = 0.5
VAD_MIN_SILENCE_MS          = 600
VAD_MIN_SPEECH_MS           = 200
VAD_SPEECH_PAD_MS           = 100

# STT
WHISPER_MODEL               = "medium"        # hoặc "small"
WHISPER_LANGUAGE            = "vi"
WHISPER_BEAM_SIZE           = 5
WHISPER_DEVICE              = "cpu"           # hoặc "cuda"
WHISPER_COMPUTE_TYPE        = "int8"          # hoặc "float16" cho GPU

# LLM
LLM_PROVIDER                = "ollama"        # hoặc "anthropic"
OLLAMA_BASE_URL             = "http://localhost:11434"
OLLAMA_MODEL                = "qwen2.5:7b"
ANTHROPIC_API_KEY           = ""              # đọc từ env
LLM_MAX_TOKENS              = 512
LLM_TEMPERATURE             = 0.7
LLM_TOP_P                   = 0.9
LLM_PRESENCE_PENALTY        = 0.1
LLM_FREQUENCY_PENALTY       = 0.1

# TTS
TTS_ENGINE                  = "piper"         # hoặc "kokoro"
PIPER_MODEL_PATH            = "./models/vi_VN-vivos-x_low.onnx"
PIPER_LENGTH_SCALE          = 1.0
PIPER_SENTENCE_SILENCE      = 0.3

# LLM Context
MAX_CONTEXT_TOKENS          = 4096
SYSTEM_PROMPT               = "..."           # đặt trong file riêng hoặc env
```

---

## 10. Dependencies

```
fastapi                 >=0.110     Web framework, WebSocket support
uvicorn[standard]       >=0.27      ASGI server
pipecat-ai[silero,websockets] >=0.0.45  Pipeline orchestration
faster-whisper          >=1.0       STT engine
piper-tts               >=1.2       TTS engine
silero-vad              >=5.0       VAD
av                      >=12.0      Audio format conversion (PyAV)
numpy                   >=1.24      Audio data manipulation
torch                   >=2.0       Runtime cho silero-vad
ollama                  >=0.2       Ollama Python client (nếu dùng Ollama)
anthropic               >=0.25      Claude API client (nếu dùng Claude)
python-dotenv           >=1.0       Load .env
```

---

## 11. Phân tích latency

Latency đo từ khi người dùng ngừng nói đến khi nghe thấy âm thanh đầu tiên (time-to-first-audio):

| Thành phần | Latency (CPU) | Ghi chú |
|---|---|---|
| VAD detect silence | 600ms | Cố định = `min_silence_duration_ms` |
| Audio convert Opus→PCM | 20–50ms | PyAV nhanh hơn subprocess |
| Faster-Whisper medium | 500–1500ms | Tùy độ dài audio |
| Faster-Whisper small | 250–700ms | Backup khi cần nhanh hơn |
| LLM first token — Ollama 7B | 1000–3000ms | Tùy CPU/RAM |
| LLM first token — Claude API | 300–600ms | Qua network |
| TTS câu đầu tiên — Piper | 100–300ms | Rất nhanh |
| WebSocket roundtrip | <5ms | Localhost |
| **Tổng — best case** | **~2.2s** | VAD + Whisper small + Claude API + Piper |
| **Tổng — typical** | **~3.5–5s** | VAD + Whisper medium + Ollama 7B + Piper |

**Để giảm latency theo thứ tự ưu tiên:**
1. Dùng Claude API thay Ollama (tiết kiệm 700–2400ms)
2. Dùng Whisper small thay medium (tiết kiệm 250–800ms)
3. Giảm `VAD_MIN_SILENCE_MS` xuống 400ms nếu user không hay ngắt câu giữa chừng

---

## 12. Lộ trình triển khai

### Giai đoạn 1 — Prototype
**Mục tiêu:** Chạy được end-to-end trên localhost, không cần Pipecat.

Stack: FastAPI + WebSocket thủ công + Faster-Whisper small + Claude API + Piper TTS

Validate: user nói được → AI trả lời được → latency chấp nhận được.

### Giai đoạn 2 — Tích hợp Pipecat
**Mục tiêu:** Refactor pipeline, thêm VAD đúng cách, streaming TTS theo câu.

Thay đổi: Thêm Pipecat, `SileroVADAnalyzer`, sentence-level TTS streaming. Code gọn hơn, dễ swap component hơn.

### Giai đoạn 3 — Self-hosted LLM
**Mục tiêu:** Thay Claude API bằng Ollama để hoàn toàn offline.

Thay đổi: Cài Ollama, pull `qwen2.5:7b`, đổi `LLM_PROVIDER=ollama` trong config. Tune system prompt vì model khác nhau cần prompt khác nhau.

### Giai đoạn 4 — Quality tuning
**Mục tiêu:** Giảm latency, cải thiện chất lượng giọng nói.

Thay đổi: Tune VAD params theo môi trường thực tế. Thử Kokoro TTS nếu chất lượng Piper chưa đủ. Thử Whisper large-v3 nếu accuracy tiếng Việt cần cải thiện.

### Giai đoạn 5 — Deploy lên VPS
**Mục tiêu:** Chạy production-ready.

Thay đổi: Nginx reverse proxy với WSS (WebSocket Secure). HTTPS bắt buộc (browser không cho phép mic trên HTTP). Systemd hoặc Supervisor để quản lý process. Đổi `HOST=0.0.0.0`, cấu hình firewall chỉ expose port 80/443.
