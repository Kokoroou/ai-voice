import asyncio
import time
import uuid
from enum import Enum
from typing import Optional

from fastapi import WebSocket

from app import config


class SessionState(str, Enum):
    idle = "idle"
    recording = "recording"
    processing = "processing"
    speaking = "speaking"


class Session:
    def __init__(self, session_id: str, websocket: WebSocket):
        self.session_id = session_id
        self.websocket = websocket
        self.state = SessionState.idle
        self.created_at = time.time()
        self.last_activity = time.time()
        self.conversation_history: list[dict] = []
        self.pipeline_task: Optional[asyncio.Task] = None

    def touch(self):
        self.last_activity = time.time()

    def is_timed_out(self) -> bool:
        return (time.time() - self.last_activity) > config.SESSION_TIMEOUT_SEC

    def add_message(self, role: str, content: str):
        self.conversation_history.append({"role": role, "content": content})
        # Sliding window: keep system prompt logic outside; trim to ~30 turns
        if len(self.conversation_history) > 30:
            self.conversation_history = self.conversation_history[-30:]

    def cancel_pipeline(self):
        if self.pipeline_task and not self.pipeline_task.done():
            self.pipeline_task.cancel()


class SessionManager:
    def __init__(self):
        self._sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()

    async def create(self, websocket: WebSocket) -> Optional[Session]:
        async with self._lock:
            if len(self._sessions) >= config.MAX_SESSIONS:
                return None
            session_id = str(uuid.uuid4())
            session = Session(session_id, websocket)
            self._sessions[session_id] = session
            return session

    async def remove(self, session_id: str):
        async with self._lock:
            session = self._sessions.pop(session_id, None)
            if session:
                session.cancel_pipeline()

    def get(self, session_id: str) -> Optional[Session]:
        return self._sessions.get(session_id)

    def count(self) -> int:
        return len(self._sessions)

    async def cleanup_loop(self):
        """Background task: remove timed-out sessions every 60s."""
        while True:
            await asyncio.sleep(60)
            async with self._lock:
                timed_out = [
                    sid for sid, s in self._sessions.items() if s.is_timed_out()
                ]
                for sid in timed_out:
                    session = self._sessions.pop(sid)
                    session.cancel_pipeline()
                    try:
                        await session.websocket.close()
                    except Exception:
                        pass


session_manager = SessionManager()
