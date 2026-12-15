# AeroVault

Fast, minimalist personal cloud storage backed by multi-webhook chunked object storage, packaged as a responsive web app, installable PWA, and Capacitor Android application.

**Live Deployment:** https://aerovault-1.onrender.com

## Key Features

- **Parallel Chunked Uploads & Live Telemetry:** Slices files cleanly in the browser into 8 MiB raw binary parts (`application/octet-stream`), streams up to 4 concurrent parts with automatic retries, and displays real-time progress, speed (MB/s), and ETA.
- **Multi-Webhook Rotation & Byte-Range Streaming:** Distributes chunks in round-robin across configured webhooks with shared `httpx` connection pooling, single-webhook pacing, `429` rate-limit backoff, automatic expired URL refresh, and HTTP `Range` (`206 Partial Content`) playback for audio and video.
- **Native Dark Interface:** Grounded `#0B0C0E` matte dark palette, custom geometric AeroVault SVG logo and opening splash animation, weighted easing curves, haptic tap feedback, shimmer loading skeletons, offline/server wake-up banner, and inline previews for images, video, audio, PDFs, and text/code.
- **Zero-Friction Personal Access:** Opens straight into the drive without sign-in screens or third-party storage fees.
- **Mobile PWA & Native Android APK:** Installable from any mobile browser or compiled via Capacitor Android with custom adaptive launcher icons, matte dark native splash screen, and automatic web/APK update checks.

## Tech Stack

- **Backend:** Python 3.12, FastAPI, Uvicorn, `httpx`, SQLAlchemy (async), `aiosqlite` / PostgreSQL (`asyncpg`), Pydantic Settings
- **Frontend:** React 18, Vite, Tailwind CSS, Lucide Icons, Web Service Worker
- **Mobile Wrapper:** Capacitor 7 Android (`@capacitor/app`, `@capacitor/haptics`, `@capacitor/splash-screen`, `@capacitor/status-bar`)
- **Deployment & CI:** Multi-stage `Dockerfile`, Render, GitHub Actions

## Local Development

1. **Configure environment variables**

   ```bash
   cp .env.example .env
   ```

   Edit `.env` and add one or more webhook URLs in `DISCORD_WEBHOOKS`.

2. **Install Python dependencies and start the API server**

   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # Linux/macOS:        source .venv/bin/activate
   pip install -r requirements-dev.txt
   uvicorn app.main:app --app-dir backend --reload --port 8000
   ```

3. **Install frontend dependencies and start Vite**

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

   Open `http://localhost:5173`. API requests to `/api` and `/health` proxy to `http://127.0.0.1:8000`.

4. **Run automated backend tests**

   ```bash
   pytest backend/tests -v
   ```

## Cloud Deployment (Render)

1. Connect the repository to Render using the root multi-stage [`Dockerfile`](Dockerfile), which builds `frontend/dist` and serves both the SPA and API from FastAPI.
2. Configure environment variables in Render:
   - `DISCORD_WEBHOOKS`: One or more comma-separated webhook URLs.
   - `ENVIRONMENT`: `production`
   - `ALLOWED_ORIGINS`: Comma-separated allowed origins (defaults include `https://aerovault-1.onrender.com`).
   - `DATABASE_URL`: SQLite (`sqlite+aiosqlite:////app/data/drive.db` with a persistent disk mounted at `/app/data`) or a managed PostgreSQL connection string (`postgresql+asyncpg://...`).
   - Optional version controls: `APP_VERSION`, `MIN_APK_VERSION`, and `APK_DOWNLOAD_URL`.
3. Health and version checks are exposed at `/health`, `/api/health`, and `/api/version`.

## Android APK Build (GitHub Actions)

Every push to `main` (and manual `workflow_dispatch`) triggers [`.github/workflows/build-apk.yml`](.github/workflows/build-apk.yml):

1. Installs `android-app/` npm dependencies (`npm ci`) with Java 17/21 and Node.js.
2. Runs `npx cap sync android` pointing to `https://aerovault-1.onrender.com` (see [`android-app/capacitor.config.json`](android-app/capacitor.config.json)).
3. Runs `./gradlew assembleDebug --no-daemon` and uploads `app-debug.apk` as the `mycloud-android-debug-apk` workflow artifact.

## Auto-Updates

- **Web / PWA:** Updating and rebuilding `frontend/` updates the versioned Service Worker cache (`skipWaiting()` + `clients.claim()` + old cache cleanup). Active sessions detect deployed updates on load, focus, and periodic checks, showing `"Update available — Reloading…"` once active uploads finish.
- **Android APK:** The app queries `/api/version` and compares `min_apk_version` / `version` against the native Android app version (`@capacitor/app`), prompting with a non-blocking update dialog when a newer APK build is required.

---

**AeroVault v2.0.0** — Built by Devanarayanan
