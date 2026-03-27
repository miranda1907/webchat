# WebChat

A full-featured classic web chat application built with:

- **Backend**: Python 3.11 / FastAPI + PostgreSQL (SQLAlchemy + psycopg2)
- **Queue / Pub-Sub**: Redis (message delivery, presence state)
- **Frontend**: React 18 (Vite)
- **Real-time**: WebSockets over Redis Pub/Sub
- **Auth**: JWT + persistent sessions
- **Containerised**: Docker Compose (3 services: postgres, redis, backend, nginx+frontend)

## Architecture

```
Browser <──WS──> nginx <──WS──> FastAPI
                   │
                   └──HTTP──> FastAPI ──publish──> Redis Pub/Sub
                                                        │
                                               subscribe (per WS conn)
                                                        │
                                            FastAPI ──forward──> Browser

Presence: Redis hashes with TTL (online/afk/offline)
Messages: Persisted to PostgreSQL, broadcast via Redis
```

## Quick Start

```bash
# 1. Copy env file and set a real secret key
cp .env.example .env
# Edit .env — at minimum change SECRET_KEY

# 2. Start everything
docker compose up --build
```

Open **http://localhost** in your browser.

First build takes 3–5 minutes. Subsequent starts are fast.

## Configuration (.env)

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | (random, sessions reset on restart) | Generate: `python3 -c "import secrets; print(secrets.token_hex(32))"` |
| `POSTGRES_PASSWORD` | `changeme_in_production` | **Change this** |
| `ALLOWED_ORIGINS` | `http://localhost` | Comma-separated list of your domains |

## Features

- Register / login / logout (per-session; other tabs/devices unaffected)
- Persistent login across browser close/reopen
- Active session management with revoke
- Password change and reset
- Account deletion (cascades owned rooms and files)
- Online / AFK / Offline presence (Redis-backed, multi-tab aware)
- Friend requests (with optional message), accept/reject
- User-to-user block/unblock
- Personal (1-to-1) DMs — same feature set as rooms
- Public room catalog with search and join
- Private rooms with invite-only access
- Room owner / admin roles — ban, kick, promote, demote
- Ban list with who-banned-who tracking
- Real-time message delivery via Redis Pub/Sub
- Message edit (shows "edited" indicator) and delete
- Reply/quote messages
- Inline image preview, file attachments (upload button + paste)
- File access control — members only, enforced on download
- Unread badges on rooms and DMs
- Infinite scroll history (cursor-based pagination)
- Rate limiting on login/register endpoints
- Security headers (CSP, X-Frame-Options, X-Content-Type-Options)
- Magic-byte file validation (can't rename .php to .jpg)
- Path traversal prevention on all file operations

## Project Structure

```
webchat/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── main.py          — FastAPI app + WebSocket handler
│   ├── broker.py        — Redis Pub/Sub (message delivery)
│   ├── presence.py      — Redis presence management
│   ├── security.py      — File upload validation (magic bytes)
│   ├── models.py        — SQLAlchemy ORM models (PostgreSQL)
│   ├── schemas.py       — Pydantic request/response schemas
│   ├── database.py      — PostgreSQL connection pool
│   ├── config.py        — Environment-driven configuration
│   ├── auth_utils.py    — JWT helpers
│   ├── dependencies.py  — FastAPI dependency injection
│   ├── ws/manager.py    — Local WebSocket connection registry
│   └── routers/
│       ├── auth.py      — Register, login, sessions, password
│       ├── users.py     — User search
│       ├── rooms.py     — Room CRUD, members, bans, invites
│       ├── messages.py  — Send, edit, delete, history
│       ├── files.py     — Upload and authenticated download
│       └── friends.py   — Friendships, DMs, user bans
└── frontend/
    └── src/
        ├── contexts/
        │   ├── AuthContext.jsx   — Auth state
        │   └── WsContext.jsx     — WebSocket + multi-handler events
        ├── components/
        │   ├── ChatWindow.jsx    — Message area + infinite scroll
        │   ├── MessageItem.jsx   — Single message render
        │   ├── MessageInput.jsx  — Compose area (text, emoji, files)
        │   └── Modals.jsx        — Room/friend/settings modals
        └── pages/
            ├── ChatPage.jsx      — Main layout + sidebar
            ├── LoginPage.jsx
            └── RegisterPage.jsx
```

## Development (without Docker)

```bash
# Start Postgres and Redis via Docker, run services locally
docker compose up postgres redis -d

# Backend
cd backend
pip install -r requirements.txt
DATABASE_URL=postgresql+psycopg2://webchat:changeme_in_production@localhost:5432/webchat \
REDIS_URL=redis://localhost:6379/0 \
uvicorn main:app --reload

# Frontend
cd frontend
npm install
npm run dev   # Vite dev server with proxy to localhost:8000
```
