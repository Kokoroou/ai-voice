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
| Frontend | React 19 + Vite + Tailwind CSS v4 |

## Cài đặt

### 1. Cài backend dependencies

```bash
pip install -r requirements.txt
```

### 2. Tải Piper model tiếng Việt

```bash
mkdir models
wget -P models/ https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx
wget -P models/ https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx.json
```

### 3. Cấu hình backend

```bash
cp .env.example .env
# Điền ANTHROPIC_API_KEY (nếu dùng Claude)
```

### 4. Cài frontend dependencies

```bash
cd frontend
npm install
cp .env.example .env
```

### 5. Chạy backend

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 6. Chạy frontend (dev)

```bash
cd frontend
npm run dev
```

Mở trình duyệt tại `http://localhost:3000`.

> Frontend production build được serve trực tiếp bởi FastAPI tại `http://localhost:8000` (sau khi `npm run build`).

## Cách dùng

Nhấn nút mic để bắt đầu session. Nói bình thường — VAD tự phát hiện khi bạn ngừng nói và kích hoạt pipeline. Nhấn lại để kết thúc session.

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
