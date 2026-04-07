# AI Voice

Hệ thống trò chuyện giọng nói với AI theo mô hình **half-duplex**, self-hosted hoàn toàn, hỗ trợ tiếng Việt.

## Stack

| Thành phần | Công nghệ |
|---|---|
| Backend | Python / FastAPI / WebSocket |
| STT | Faster-Whisper (`small` / `medium`) |
| LLM | Claude API hoặc Ollama (`qwen2.5:7b`) |
| TTS | Piper TTS (`vi_VN-vivos`) |
| VAD | silero-vad |
| Frontend | HTML đơn thuần, Web Audio API |

## Cài đặt

### 1. Cài dependencies

```bash
pip install -r requirements.txt
```

### 2. Tải Piper model tiếng Việt

```bash
mkdir models
wget -P models/ https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx
wget -P models/ https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx.json
```

### 3. Cấu hình

```bash
cp .env.example .env
# Điền ANTHROPIC_API_KEY (nếu dùng Claude)
```

### 4. Chạy

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Mở trình duyệt tại `http://localhost:8000`.

## Cách dùng

Giữ nút 🎤 để nói, thả ra để gửi. Hệ thống tự phát hiện khi bạn ngừng nói qua VAD.

## Dùng Ollama thay Claude API

```bash
ollama pull qwen2.5:7b
```

Sửa `.env`:
```
LLM_PROVIDER=ollama
```

## Lộ trình

| Giai đoạn | Mục tiêu | Trạng thái |
|---|---|---|
| 1 — Prototype | FastAPI + Whisper + Claude API + Piper, localhost | ✅ Hoàn thành |
| 2 — Pipecat | Refactor sang Pipecat pipeline, VAD tốt hơn | Chưa bắt đầu |
| 3 — Self-hosted LLM | Thay Claude API bằng Ollama | Chưa bắt đầu |
| 4 — Quality tuning | VAD params, Kokoro TTS, tối ưu latency | Chưa bắt đầu |
| 5 — Deploy | VPS, Nginx, HTTPS/WSS, systemd | Chưa bắt đầu |
