"""
Redis Pub/Sub broker.

All real-time message delivery goes through Redis channels.
This decouples HTTP handlers from WebSocket delivery:
  - HTTP handler publishes to Redis (non-blocking, returns immediately)
  - Each WebSocket connection subscribes to its relevant channels
  - Redis pushes to all subscribers in parallel

Channel naming:
  chat:room:{room_id}    — messages / events in a room
  chat:dm:{chat_id}      — messages in a personal chat
  chat:user:{user_id}    — personal notifications (friend requests, invites, etc.)
  chat:presence          — broadcast presence updates to all connected clients
"""
import json
from typing import AsyncIterator
import redis.asyncio as aioredis
from config import REDIS_URL

_redis: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis


async def publish(channel: str, data: dict) -> None:
    r = await get_redis()
    await r.publish(channel, json.dumps(data, default=str))


# ── Channel name helpers ──────────────────────────────────
def room_channel(room_id: int) -> str:
    return f"chat:room:{room_id}"

def dm_channel(chat_id: int) -> str:
    return f"chat:dm:{chat_id}"

def user_channel(user_id: int) -> str:
    return f"chat:user:{user_id}"

def presence_channel() -> str:
    return "chat:presence"


async def make_pubsub() -> aioredis.client.PubSub:
    """Create a fresh pubsub object from a dedicated connection."""
    r = aioredis.from_url(REDIS_URL, decode_responses=True)
    return r.pubsub()
