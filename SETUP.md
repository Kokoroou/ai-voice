# Setup — Giai đoạn 1 (Prototype)

## 1. Cài dependencies

```bash
pip install -r requirements.txt
```

## 2. Tải Piper model tiếng Việt

```bash
mkdir models
# Tải file .onnx và .onnx.json
# https://github.com/rhasspy/piper/blob/master/VOICES.md
# Model khuyến nghị: vi_VN-vivos-x_low
wget -P models/ https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx
wget -P models/ https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx.json
```

## 3. Tạo file .env

```bash
cp .env.example .env
# Điền ANTHROPIC_API_KEY vào .env
```

## 4. Chạy server

```bash
python -m app.main
# hoặc
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## 5. Mở trình duyệt

```
http://localhost:8000
```

---

## Chuyển sang Ollama (tùy chọn)

```bash
# Cài Ollama: https://ollama.com
ollama pull qwen2.5:7b

# Sửa .env:
LLM_PROVIDER=ollama
```

## Kiểm tra health

```
GET http://localhost:8000/health
```
