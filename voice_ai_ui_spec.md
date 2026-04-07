# 🧠 **WEB UI SPEC – AI COMPANION (RESPONSIVE)**

## 🎯 **Core Philosophy**
- **Voice-first**
- **Avatar-centered**
- **Minimal nhưng observable**
- **Không phải chat app → là ambient presence**

---

# 🧱 **1. GLOBAL LAYOUT (RESPONSIVE)**

## 🖥️ Desktop
```
[ top-right status icons ]

        (FULL / CENTER AVATAR)

[ subtitle / streaming text zone ]

        (BIG MIC BUTTON)
```

## 📱 Mobile
```
[ status icons (top right, safe area) ]

        (AVATAR - chiếm ~60% height)

[ subtitle zone ]

        (BIG MIC BUTTON - thumb reachable)
```

---

## 📐 **Responsive Rules**
- Avatar luôn **center + ưu tiên diện tích lớn nhất**
- Mic button luôn nằm trong vùng **thumb zone (mobile)**
- Subtitle không che mặt avatar
- Không có sidebar / multi-panel

---

# 🎭 **2. AVATAR (PRIMARY UI ELEMENT)**

## ✅ Vai trò
- Không phải decoration → là **state indicator chính**

## 🎨 States

| State | Visual |
|---|---|
| Idle | breathing nhẹ |
| Listening | glow nhẹ + focus |
| Processing | pulse chậm |
| Speaking | animation loop |

👉 Không cần text → nhìn là hiểu

---

## 📱 Responsive behavior
- Mobile: crop từ half-body → chest-up
- Desktop: full half-body

---

# 🎤 **3. VOICE INTERACTION (CORE CONTROL)**

## ✅ Mic Button (DUY NHẤT)

### 📍 Vị trí
- Bottom center
- Mobile: slightly lower (thumb zone)

---

### 🎨 States

| State | UI |
|---|---|
| Idle | outline |
| Listening | solid + waveform |
| Muted | icon gạch chéo |
| Connecting | spinner nhẹ |

---

## 🔄 Interaction model
- Tap → start session
- Tap lại → end session  
- (hoặc hold nếu bạn chọn push-to-talk)

---

# 💬 **4. SUBTITLE / TEXT STREAM (CRITICAL)**

## ✅ Vai trò
- fallback khi audio fail
- giúp đọc nhanh

---

## 📍 Layout
- nằm ngay trên mic button
- width ~70–90%

---

## 🎨 Phân biệt

| Type | Style |
|---|---|
| User (STT) | màu xám / nhẹ |
| AI | màu chính (accent) |

---

## ⚡ Behavior
- streaming realtime (token-by-token)
- fade out sau vài giây khi idle
- scroll nhẹ nếu dài

---

# 📡 **5. STATUS INDICATORS (OBSERVABILITY)**

## 📍 Vị trí
- top-right (cả mobile + desktop)

---

## 🎯 Icons (tiny, no text)
- 🎧 Bluetooth mic
- 🌐 Network quality
- ⚡ Latency (optional / dev mode)
- 🔒 Local vs Cloud (optional)

---

## 🧠 Behavior
- mặc định: chỉ icon
- hover / long press → show detail

---

# 🔄 **6. SESSION STATE MACHINE (QUAN TRỌNG)**

```
Idle
 → Connecting
 → Listening
 → Processing
 → Speaking
 → Idle
```

---

## 🔗 UI Mapping

| State | Avatar | Mic | Subtitle |
|---|---|---|---|
| Idle | calm | outline | hidden |
| Listening | glow | waveform | STT live |
| Processing | pulse | disabled | "..." |
| Speaking | talking | active | AI stream |

---

# 🧭 **7. NAVIGATION (HIDDEN)**

## ✅ Agent switching
- Mobile: swipe ngang
- Desktop:
  - hotkey (ví dụ: Tab / Ctrl+→)
  - hoặc invisible edge click

👉 Không có button visible

---

## ✅ Advanced UI (optional)
- swipe up / hotkey → mở:
  - full chat log
  - debug mode

---

# 🎨 **8. DESIGN SYSTEM**

## 🌞 Light Mode (primary)
- nền sáng: trắng / pastel
- cảm giác:
  - friendly
  - companion
  - ít fatigue

---

## 🌙 Dark Mode (optional)
- dùng cho:
  - assistant mode
  - dev/debug

---

## 🎯 Visual style
- glassmorphism nhẹ
- soft shadow
- gradient mượt
- **tránh neon quá mạnh**

---

# ⚠️ **ANTI-PATTERNS (CẤM)**

- ❌ chat bubbles kiểu Messenger
- ❌ sidebar
- ❌ nhiều panel
- ❌ text-heavy UI
- ❌ nhiều button

👉 Nếu thấy UI bắt đầu giống Slack → bạn đi sai hướng

---

# 🔥 **IMPLEMENTATION HINT (DEV-READY)**

## Frontend structure (gợi ý)
- `AvatarLayer` (canvas / img + animation)
- `VoiceController` (mic + waveform)
- `SubtitleStream` (react state + streaming)
- `StatusBar`
- `SessionStateManager` (finite state machine)

---

## Key kỹ thuật cần chuẩn bị
- WebRTC / WebSocket (stream audio + text)
- Audio input handling (Bluetooth edge cases)
- State sync real-time

---

# ✅ **TÓM TẮT 1 DÒNG**

👉 Đây là:
**“Full-screen avatar + voice session + minimal observable UI”**
