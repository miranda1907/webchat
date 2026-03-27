"""
WebSocket connection registry.

Tracks which WebSocket connections are active on THIS process.
Presence state lives in Redis (presence.py) — not here.

The manager is used only to:
  - Find the actual WebSocket objects to send to
  - Know which user_ids are connected locally (for local fan-out)

Message delivery flow:
  1. Any component calls broker.publish(channel, data)
  2. The background subscriber task in main.py receives it
  3. It routes to the correct local WebSocket connections via this manager
"""
from __future__ import annotations
from collections import defaultdict
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        # user_id -> set of WebSocket objects
        self._conns: dict[int, set[WebSocket]] = defaultdict(set)

    def add(self, user_id: int, ws: WebSocket) -> None:
        self._conns[user_id].add(ws)

    def remove(self, user_id: int, ws: WebSocket) -> bool:
        """Remove connection. Returns True if user has no more connections."""
        self._conns[user_id].discard(ws)
        if not self._conns[user_id]:
            del self._conns[user_id]
            return True
        return False

    def get_connections(self, user_id: int) -> set[WebSocket]:
        return set(self._conns.get(user_id, set()))

    def all_user_ids(self) -> set[int]:
        return set(self._conns.keys())

    async def send_to_user(self, user_id: int, data: dict) -> None:
        dead = set()
        for ws in self.get_connections(user_id):
            try:
                await ws.send_json(data)
            except Exception:
                dead.add(ws)
        for ws in dead:
            self.remove(user_id, ws)


manager = ConnectionManager()
