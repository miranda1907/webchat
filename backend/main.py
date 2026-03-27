import asyncio
import json
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from database import engine, Base, SessionLocal
import models
from routers import auth, users, rooms, messages, files, friends
from ws.manager import manager
from broker import make_pubsub, room_channel, dm_channel, user_channel, presence_channel
from presence import on_connect, on_disconnect, on_activity, sweep_afk
from auth_utils import decode_token
from config import ALLOWED_ORIGINS

os.makedirs("./data", exist_ok=True)
os.makedirs("./uploads", exist_ok=True)
Base.metadata.create_all(bind=engine)
from migrate import run_migrations
run_migrations()

# ── Rate limiter ──────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="WebChat API", version="2.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── Security headers middleware ───────────────────────────
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Tight CSP — no inline scripts, no external resources
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "connect-src 'self' ws: wss:; "
        "frame-ancestors 'none';"
    )
    return response

# ── CORS — restrict to configured origins ─────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router,     prefix="/api/auth",     tags=["auth"])
app.include_router(users.router,    prefix="/api/users",    tags=["users"])
app.include_router(rooms.router,    prefix="/api/rooms",    tags=["rooms"])
app.include_router(messages.router, prefix="/api/messages", tags=["messages"])
app.include_router(files.router,    prefix="/api/files",    tags=["files"])
app.include_router(friends.router,  prefix="/api/friends",  tags=["friends"])


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ── WebSocket ─────────────────────────────────────────────
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str = Query(...)):
    user_id = decode_token(token)
    if not user_id:
        await ws.close(code=4001)
        return

    db = SessionLocal()
    try:
        session = db.query(models.Session).filter(models.Session.token == token).first()
        user = db.query(models.User).filter(
            models.User.id == user_id, models.User.is_active == True
        ).first()
        if not session or not user:
            await ws.close(code=4001)
            return

        memberships = db.query(models.RoomMember).filter(
            models.RoomMember.user_id == user_id
        ).all()
        chats = db.query(models.PersonalChat).filter(
            (models.PersonalChat.user1_id == user_id) |
            (models.PersonalChat.user2_id == user_id)
        ).all()
    finally:
        db.close()

    channels = (
        [room_channel(m.room_id) for m in memberships] +
        [dm_channel(c.id) for c in chats] +
        [user_channel(user_id)] +
        [presence_channel()]
    )

    await ws.accept()
    manager.add(user_id, ws)
    # Pass manual_status so presence respects it from first connect
    db2 = SessionLocal()
    try:
        u = db2.query(models.User).filter(models.User.id == user_id).first()
        manual = u.manual_status if u else None
    finally:
        db2.close()
    await on_connect(user_id, manual)

    pubsub = await make_pubsub()
    if channels:
        await pubsub.subscribe(*channels)

    async def listen_redis():
        async for raw in pubsub.listen():
            if raw["type"] != "message":
                continue
            try:
                data = json.loads(raw["data"])
                await ws.send_json(data)
            except Exception:
                break

    async def listen_client():
        while True:
            try:
                data = await ws.receive_json()
            except Exception:
                break
            msg_type = data.get("type")
            if msg_type == "activity":
                await on_activity(user_id)
            elif msg_type == "ping":
                try:
                    await ws.send_json({"type": "pong", "timestamp": data.get("timestamp")})
                except Exception:
                    break
            elif msg_type == "subscribe_room":
                rid = data.get("room_id")
                if isinstance(rid, int):
                    await pubsub.subscribe(room_channel(rid))
            elif msg_type == "subscribe_dm":
                cid = data.get("chat_id")
                if isinstance(cid, int):
                    await pubsub.subscribe(dm_channel(cid))

    redis_task  = asyncio.create_task(listen_redis())
    client_task = asyncio.create_task(listen_client())

    try:
        done, pending = await asyncio.wait(
            [redis_task, client_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
    except Exception:
        pass
    finally:
        try:
            await pubsub.unsubscribe()
            await pubsub.aclose()
        except Exception:
            pass
        went_offline = manager.remove(user_id, ws)
        if went_offline:
            await on_disconnect(user_id)


@app.on_event("startup")
async def start_background_tasks():
    async def afk_loop():
        while True:
            await asyncio.sleep(15)
            try:
                await sweep_afk()
            except Exception:
                pass
    asyncio.create_task(afk_loop())
