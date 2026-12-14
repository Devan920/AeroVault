# AeroDrive

A clean, dark-mode personal cloud storage web app backed by multi-webhook chunked storage, featuring a Google Drive-inspired interface with subtle Frutiger Aero glass accents.

## Features

- **8 MiB Automatic Chunking & Streaming**: Splits large files into 8 MiB chunks during upload and streams them back on-the-fly with full HTTP `Range` (`206 Partial Content`) support for instant video/audio seeking.
- **Multi-Webhook Round-Robin Rotation**: Distributes chunks across your Discord webhooks (`DISCORD_WEBHOOKS`) in `.env` with proactive rate-limit cooldown tracking (`429` retry + rotation) and automatic URL refresh via `GET /webhooks/{id}/{token}/messages/{message_id}` when streaming or downloading.
- **Database Metadata & Folders**: Tracks folder trees, file names, MIME types, sizes, and ordered chunk details (`webhook_index` + `message_id`) using async SQLAlchemy (`sqlite+aiosqlite` by default; switch to `postgresql+asyncpg` via `DATABASE_URL`).
- **Privacy-First Minimalist UI**: Zero external storage branding in the interface. Includes drag-and-drop uploads, a live chunk-by-chunk progress dock, folder creation, rename, move, delete, search/filtering, and inline previews for images, audio, video, PDFs, and text/code.
- **Multi-User Authentication & Security**: Email + password accounts hashed with `bcrypt`, JWT sessions (`HttpOnly` cookie + Bearer header), `ALLOW_REGISTRATION` lock toggle, `slowapi` rate limiting on login/register, security response headers, strict `ALLOWED_ORIGINS` CORS, and per-user `owner_id` isolation.

## Project Structure

```text
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint & static SPA serving
│   │   ├── config.py            # Environment settings
│   │   ├── database.py          # Async SQLAlchemy engine (SQLite / PostgreSQL)
│   │   ├── models.py            # Folder, FileRecord, FileChunk models
│   │   ├── schemas.py           # Clean API schemas
│   │   ├── auth.py              # JWT auth + brute-force rate limiter
│   │   ├── routers/             # auth, drive, folders, files endpoints
│   │   └── services/            # webhook_pool (rotation/refresh) & storage (Range streaming)
│   └── tests/                   # Async pytest integration tests
├── frontend/
│   └── src/                     # React + Vite + Tailwind CSS UI
├── requirements.txt
├── requirements-dev.txt
├── .env.example
└── Dockerfile
```

## Local Development

1. **Create `.env` from `.env.example`**
   ```bash
   cp .env.example .env
   ```
   Fill in `DISCORD_WEBHOOKS`, a strong `JWT_SECRET`, `ALLOW_REGISTRATION=true`, and `ALLOWED_ORIGINS`.

2. **Install Python dependencies & run the backend**
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # Linux/macOS:        source .venv/bin/activate
   pip install -r requirements-dev.txt
   uvicorn app.main:app --app-dir backend --reload --port 8000
   ```

3. **Install Node dependencies & run the Vite frontend**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:5173` (API requests proxy automatically to `http://127.0.0.1:8000`).

4. **Run automated backend tests**
   ```bash
   pytest backend/tests
   ```

## Switching to PostgreSQL

Update `DATABASE_URL` in `.env` (no code changes needed):
```env
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST:5432/DBNAME
```

## Deploying on Koyeb / Render

1. Deploy directly from the included multi-stage `Dockerfile`.
2. Configure environment variables (`DISCORD_WEBHOOKS`, `JWT_SECRET`, `ALLOW_REGISTRATION`, `ALLOWED_ORIGINS`, and optionally `DATABASE_URL`).
3. **Important for persistence**: If using SQLite (`sqlite+aiosqlite:////app/data/drive.db`), attach a persistent volume at `/app/data`, or point `DATABASE_URL` to a managed PostgreSQL database so metadata persists across container restarts.
4. Configure health check path to `/health`.
