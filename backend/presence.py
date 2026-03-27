"""
Redis-based presence management.

Each user's presence is stored in Redis as a hash:
  presence:{user_id}  ->  { status: online|afk|offline,
                             connections: N,
                             last_activity: unix_timestamp }

Multi-tab rule (spec §2.2.3):
  - connections counter tracks how many WS connections this user has open
  - online  = connections > 0 AND any tab active within AFK_SECONDS
  - afk     = connections > 0 AND ALL tabs idle > AFK_SECONDS
  - offline = connections == 0 (TTL expires, key deleted)

Atomic operations use Lua scripts to avoid race conditions between
multiple tabs connecting/disconnecting simultaneously.
"""
import time
from broker import get_redis, publish, presence_channel
from config import AFK_SECONDS, PRESENCE_TTL

_KEY = "presence:{}"

# Lua script: atomically increment connections, set status+last_activity, set TTL
# Returns new connection count
_LUA_CONNECT = """
local key = KEYS[1]
local now = ARGV[1]
local ttl = tonumber(ARGV[2])
redis.call('HSET', key, 'status', 'online', 'last_activity', now)
local conns = redis.call('HINCRBY', key, 'connections', 1)
redis.call('EXPIRE', key, ttl)
return conns
"""

# Lua script: atomically decrement connections; delete key if <= 0; refresh TTL otherwise
# Returns new connection count (0 means gone offline)
_LUA_DISCONNECT = """
local key = KEYS[1]
local ttl = tonumber(ARGV[1])
local conns = redis.call('HINCRBY', key, 'connections', -1)
if conns <= 0 then
    redis.call('DEL', key)
    return 0
else
    redis.call('EXPIRE', key, ttl)
    return conns
end
"""


async def on_connect(user_id: int, manual_status: str = None) -> None:
    """Call when a WebSocket connection opens. Atomic via Lua."""
    r = await get_redis()
    key = _KEY.format(user_id)
    await r.eval(_LUA_CONNECT, 1, key, str(time.time()), str(PRESENCE_TTL))
    if manual_status:
        await r.hset(key, "manual_status", manual_status)
    effective = _effective_status(manual_status or "online")
    await _broadcast(user_id, effective)


async def on_disconnect(user_id: int) -> None:
    """Call when a WebSocket connection closes. Atomic via Lua."""
    r = await get_redis()
    key = _KEY.format(user_id)
    conns = await r.eval(_LUA_DISCONNECT, 1, key, str(PRESENCE_TTL))
    if int(conns) <= 0:
        await _broadcast(user_id, "offline")


async def on_activity(user_id: int) -> None:
    """Call when the user sends an activity heartbeat."""
    r = await get_redis()
    key = _KEY.format(user_id)
    data = await r.hgetall(key)
    if not data:
        return
    old_status = data.get("status", "online")
    await r.hset(key, mapping={"status": "online", "last_activity": str(time.time())})
    await r.expire(key, PRESENCE_TTL)
    if old_status != "online":
        await _broadcast(user_id, "online")


async def get_status(user_id: int) -> str:
    """Return effective presence status for a user (respects manual override)."""
    r = await get_redis()
    data = await r.hgetall(_KEY.format(user_id))
    if not data:
        return "offline"
    manual = data.get("manual_status", "")
    base = data.get("status", "offline")
    return _effective_status(manual) if manual else base


def _effective_status(manual_or_base: str) -> str:
    """Map manual status to what others see."""
    return {
        "invisible": "offline",  # appears offline to others
        "busy":      "online",
        "away":      "afk",
        "online":    "online",
    }.get(manual_or_base, manual_or_base)


async def sweep_afk() -> None:
    """
    Background task: scan all presence keys.
    Mark users AFK if their last_activity exceeds AFK_SECONDS
    and they still have open connections.
    Called every 15 seconds from main.py.
    """
    r = await get_redis()
    now = time.time()
    cursor = 0
    while True:
        cursor, keys = await r.scan(cursor, match="presence:*", count=100)
        for key in keys:
            try:
                data = await r.hgetall(key)
                if not data:
                    continue
                if data.get("status") != "online":
                    continue
                if int(data.get("connections", 0)) <= 0:
                    continue
                last = float(data.get("last_activity", 0))
                if now - last > AFK_SECONDS:
                    uid = int(key.split(":")[-1])
                    await r.hset(key, "status", "afk")
                    await _broadcast(uid, "afk")
            except (ValueError, IndexError):
                continue
        if cursor == 0:
            break


async def broadcast_status(user_id: int) -> None:
    """Re-broadcast current effective status for user_id."""
    status = await get_status(user_id)
    await publish(presence_channel(), {
        "type": "presence_update",
        "user_id": user_id,
        "status": status,
    })


async def set_manual_status(user_id: int, manual: str | None) -> None:
    """Persist manual status override to Redis and broadcast."""
    r = await get_redis()
    key = _KEY.format(user_id)
    if manual:
        await r.hset(key, "manual_status", manual)
    else:
        await r.hdel(key, "manual_status")
    await r.expire(key, PRESENCE_TTL)
    await broadcast_status(user_id)


async def _broadcast(user_id: int, status: str) -> None:
    await publish(presence_channel(), {
        "type": "presence_update",
        "user_id": user_id,
        "status": status,
    })
