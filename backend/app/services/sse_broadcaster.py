import asyncio
import json
from typing import Dict, List


class SSEBroadcaster:
    def __init__(self):
        # Maps lecture_id -> List of asyncio.Queue
        self._listeners: Dict[str, List[asyncio.Queue]] = {}
        self._lock = asyncio.Lock()

    async def subscribe(self, lecture_id: str) -> asyncio.Queue:
        queue = asyncio.Queue()
        async with self._lock:
            if lecture_id not in self._listeners:
                self._listeners[lecture_id] = []
            self._listeners[lecture_id].append(queue)
        return queue

    async def unsubscribe(self, lecture_id: str, queue: asyncio.Queue):
        async with self._lock:
            if lecture_id in self._listeners:
                if queue in self._listeners[lecture_id]:
                    self._listeners[lecture_id].remove(queue)
                if not self._listeners[lecture_id]:
                    del self._listeners[lecture_id]

    async def broadcast(self, lecture_id: str, event_type: str, data: dict):
        async with self._lock:
            queues = self._listeners.get(lecture_id, []).copy()

        message = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        for q in queues:
            await q.put(message)


broadcaster = SSEBroadcaster()

