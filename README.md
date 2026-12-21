# DOWNLY — Media Preview & Downloader

A full-stack **learning project** that previews public media metadata and downloads available public formats from **YouTube**, **Instagram**, **Pinterest**, **Facebook**, and **TikTok** links. The frontend tries the extraction engine for real format choices first and falls back to public metadata previews when the engine is unavailable. DOWNLY never permanently stores or hosts media files.

> **Scope & hosting note**
> - Download formats come from the optional yt-dlp extraction engine. When the engine is disabled or unreachable, the frontend falls back to `POST /api/v1/media/inspect` (official oEmbed / public-page metadata) and shows preview-only results.
> - In production mode (`APP_ENV=production`) the `/api/v1/media/engine/*` endpoints are disabled unless `ENABLE_ENGINE_API=true`. A public deployment stays preview-only by leaving the engine disabled; the desktop app opts in on loopback (`127.0.0.1`) only.
> - No tracking. Pasted URLs are never stored permanently.

---

## Features

- **Preview + download workflow**: paste a public YouTube, Instagram, Pinterest, Facebook, or TikTok link to see public metadata, choose an available video, audio, or image format, and download it with live progress, cancel, and retry controls. Public thumbnails can be downloaded directly via the signed thumbnail option.
- **Graceful preview fallback**: if the extraction engine is disabled or unavailable, DOWNLY still shows public preview details and any platform-exposed thumbnail download.
- **Five supported platforms** (consistent across UI, backend, tests, and docs):
  - YouTube (`youtube.com`, `www.youtube.com`, `m.youtube.com`, `youtu.be`)
  - Instagram (`instagram.com`, `www.instagram.com`)
  - Pinterest (`pinterest.com`, `www.pinterest.com`, `pin.it`)
  - Facebook (`facebook.com`, `www.facebook.com`, `m.facebook.com`, `web.facebook.com`, `fb.watch`)
  - TikTok (`tiktok.com`, `www.tiktok.com`, `m.tiktok.com`, `vm.tiktok.com`, `vt.tiktok.com`)
- **Honest availability**: private, login-gated, age-restricted, DRM-protected, or embedding-disabled content is never bypassed. Unavailable media shows a clear message. Merged high-quality video and MP3 conversion require FFmpeg on the backend host.
- **Hardened security**:
  - Strict URL validation, domain allowlisting, and SSRF DNS/IP resolution guards.
  - Manual hop-by-hop redirect validation (short links must stay on allowlisted platform hosts).
  - Signed HMAC tokens for format selections and previews; temporary download files removed after delivery or job expiry.
  - Per-IP sliding-window rate limiting, request body limits, sanitized logs, and security headers (CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
- **Privacy-respecting**: no ad trackers or analytics cookies; theme preference stays in `localStorage`; pasted URLs are never stored permanently.
- **Instant navigation & unique titles**: pages are statically imported (no lazy-loading spinner flash) and every route sets its own browser title.
- **Contact & Copyright / Takedown page**: `/contact` explains the preview and download model and how creators can remove availability.
- **Desktop build script**: optional local Windows app that bundles the backend, frontend, engine, and FFmpeg/Node for local use over loopback.

---

## Tech Stack

- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Framer Motion, Lucide Icons, React Router
- **Backend**: Python 3.12, FastAPI, Pydantic v2, pydantic-settings, httpx, BeautifulSoup4, Uvicorn
- **Extraction engine (opt-in via `ENABLE_ENGINE_API` or desktop app)**: yt-dlp, yt-dlp-ejs, FFmpeg, Node.js
- **Testing**: Pytest (`httpx.MockTransport` + FastAPI `TestClient`), Vitest + React Testing Library
- **Windows desktop build**: PyInstaller (`build_windows_exe.ps1`)

---

## Project Structure

```text
downloader-2.0/
├── backend/
│   ├── app/
│   │   ├── api/routes.py          # /health, /platforms, /media/inspect, /media/preview, engine + job routes
│   │   ├── core/                  # Config, security, SSRF guards, rate limiter, logging, exceptions
│   │   ├── schemas/               # Pydantic request/response models
│   │   ├── services/
│   │   │   ├── detector.py        # URL validator & platform router
│   │   │   ├── http_client.py     # SSRF-safe HTTP client with manual redirect validation
│   │   │   ├── youtube/           # YouTube oEmbed + optional Data API v3
│   │   │   ├── instagram/         # Meta Graph oEmbed + public OpenGraph preview
│   │   │   ├── pinterest/         # Safe pin.it redirect resolution + oEmbed / public preview
│   │   │   ├── facebook/          # Public metadata + official embed preview
│   │   │   ├── ytdlp_engine.py    # yt-dlp extraction & format diagnostics (gated in production)
│   │   │   └── download_jobs.py   # Background download jobs with progress, cancel, retry, cleanup
│   │   ├── desktop.py             # Loopback desktop launcher (serves UI + API, tray, single instance)
│   │   └── main.py                # FastAPI app factory, middleware, engine gating
│   ├── downly_desktop.py          # PyInstaller entry point
│   ├── tests/                     # Pytest unit & integration tests
│   ├── requirements.txt
│   └── requirements-desktop.txt
├── frontend/
│   ├── src/
│   │   ├── App.tsx                # Routes, per-route titles, AppShell
│   │   ├── components/            # Navbar, Footer, DownloaderWorkspace, MediaResultCard, Toasts
│   │   ├── hooks/                 # useMediaDownloader (inspect + download job flow), useTheme
│   │   ├── pages/                 # Home, HowItWorks, SupportedPlatforms, About, Privacy, Terms, FAQ, Contact
│   │   ├── services/api.ts        # Engine inspect, preview fallback, download job REST client
│   │   ├── styles/                # Tailwind + CSS theme variables
│   │   ├── test/                  # Vitest tests
│   │   └── utils/urlDetector.ts   # Client-side URL & platform detector
│   ├── index.html                 # Static default title / meta
│   └── package.json
├── packaging/                     # PyInstaller spec + Windows version resource
├── build_windows_exe.ps1          # One-command desktop build script
├── .env.example
└── README.md
```

---

## How DOWNLY Works

1. **Copy a public post URL** from YouTube, Instagram, Pinterest, Facebook, or TikTok.
2. **Paste it into DOWNLY** — the URL is validated, its platform detected, and available formats requested from the extraction engine (falling back to official oEmbed / public-page metadata when the engine is unavailable).
3. **Preview, choose a format, and download** — review the title, creator, thumbnail or embed player, pick an available video, audio, or image format, and save it with live progress, cancel, and retry controls. You can also save the public thumbnail directly when a signed thumbnail download is offered.

### Platform availability

| Platform | Preview & download support | Limitations |
|---|---|---|
| **YouTube** | Public video metadata and available video/audio formats through the extraction engine when enabled; basic preview metadata and thumbnail via official oEmbed (plus optional Data API v3 enrichment). | Private, age-restricted, removed, or embedding-disabled videos are unavailable. Merging high-quality streams and MP3 conversion need FFmpeg on the backend host. |
| **Instagram** | Public Post/Reel preview details plus downloadable public formats through the extraction engine when enabled. | Some public links require login or are rate-limited; private, login-gated, or DRM-protected content is unsupported. |
| **Pinterest** | Safely resolves `pin.it` links and previews or downloads public Pin images and video covers when the platform exposes them. | Private boards, login-gated Pins, and protected video streams cannot be accessed. |
| **Facebook** | Public video/Reel metadata and downloadable formats through the extraction engine when publicly accessible. | Some links are login-gated, region-restricted, or unavailable; private content is never bypassed. |
| **TikTok** | Safely resolves `vm.tiktok.com`/`vt.tiktok.com` share links and previews public video and photo posts via TikTok's official oEmbed metadata, including cover thumbnail downloads; full formats through the extraction engine when enabled. | Private, login-gated, removed, or region-restricted posts are unavailable. Watermark-free downloads depend on what TikTok exposes publicly and the extraction engine's health. |

---

## API Overview

| Method & path | Purpose |
|---|---|
| `GET /api/v1/health` | Liveness, version, and extraction engine diagnostics (`ffmpeg`, `yt-dlp`, JS runtime) |
| `GET /api/v1/platforms` | Supported platforms, domains, and preview + download capability descriptions |
| `POST /api/v1/media/inspect` | Public metadata / preview fallback via official endpoints |
| `GET /api/v1/media/preview?token=...` | Streams a signed public preview thumbnail inline |
| `POST /api/v1/media/engine/inspect` | Extraction engine inspection returning real signed format choices |
| `POST /api/v1/media/engine/jobs` | Start a background download job for a signed format token |
| `GET /api/v1/media/engine/jobs/{id}` | Poll job status, progress, speed, ETA, and diagnostics |
| `DELETE /api/v1/media/engine/jobs/{id}` | Cancel a queued/running job and remove temporary files |
| `POST /api/v1/media/engine/jobs/{id}/retry` | Retry a failed/cancelled job |
| `GET /api/v1/media/engine/jobs/{id}/file` | Stream the completed file and clean up the job after delivery |
| `/api/v1/media/engine/download`, `/api/v1/media/download` | Legacy direct signed-token download endpoints |

The frontend calls `POST /api/v1/media/engine/inspect` first. If the engine routes are disabled (`404`) or unavailable, it falls back to `POST /api/v1/media/inspect`. In production (`APP_ENV=production`), `/api/v1/media/engine/*` returns `404` unless `ENABLE_ENGINE_API=true`; the desktop app enables it explicitly because it binds to `127.0.0.1` only. Job polling/cancel are exempt from rate limiting; job creation/retry count toward the limit.

---

## Environment Variables

Copy `.env.example` to `.env` (and/or `backend/.env`):

| Variable | Description | Default |
|---|---|---|
| `APP_ENV` | `development` or `production` | `development` |
| `ENABLE_ENGINE_API` | Expose yt-dlp engine + job routes in production (keep `false` for a preview-only public site) | `false` |
| `DOWNLY_SIGNING_SECRET` | Random secret for HMAC preview and download tokens (`openssl rand -hex 32`) | Ephemeral random key |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `RATE_LIMIT_REQUESTS` | Max API requests per window per IP | `30` |
| `RATE_LIMIT_WINDOW_SECONDS` | Sliding window duration in seconds | `60` |
| `REQUEST_TIMEOUT_SECONDS` | Upstream HTTP timeout | `12` |
| `MAX_REQUEST_BODY_BYTES` | Maximum incoming request body size | `16384` |
| `YOUTUBE_API_KEY` | Optional YouTube Data API v3 key for extra metadata | `""` |
| `INSTAGRAM_ACCESS_TOKEN` | Optional Meta Graph `APP_ID\|CLIENT_TOKEN` for Instagram oEmbed | `""` |
| `PINTEREST_ACCESS_TOKEN` | Optional Pinterest API v5 Bearer token | `""` |
| `FACEBOOK_ACCESS_TOKEN` | Optional Meta Graph token for Facebook oEmbed metadata | `""` |
| `VITE_API_BASE_URL` | Backend base URL baked into production frontend builds | `""` (same origin / Vite proxy) |
| `FFMPEG_LOCATION`, `FFMPEG_PATH` | FFmpeg binary/`bin` directory for the extraction engine | auto-detected |
| `MAX_DOWNLOAD_SIZE_MB`, `MAX_CONCURRENT_DOWNLOADS`, `JOB_TTL_SECONDS`, `INFO_CACHE_TTL_SECONDS`, `MAX_ACTIVE_JOBS` | Extraction engine and download job limits | `200`, `3`, `900`, `300`, `25` |

---

## Installation & Local Development

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Basic preview development does **not** need FFmpeg, Node.js, or any platform API key. To enable local downloads, install FFmpeg and Node.js (used by `yt-dlp-ejs` for some YouTube formats) and restart the backend; `/api/v1/health` reports what was detected.

Health check: `http://127.0.0.1:8000/api/v1/health`

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` to `http://127.0.0.1:8000`.

---

## Windows Desktop App (optional local build)

The desktop build script packages the backend, frontend, FFmpeg/FFprobe, Node.js, and `yt-dlp-ejs` into a loopback-only Windows app. The frontend includes preview + download controls, and the local engine endpoints are enabled only for the loopback desktop process.

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows_exe.ps1
```

The script builds `frontend\dist`, runs backend/frontend tests, vendors `ffmpeg.exe`/`ffprobe.exe`/`node.exe`, packages with PyInstaller into `release\DOWNLY\DOWNLY.exe`, and writes `release\DOWNLY-windows-x64.zip`.

Options: `-SkipFrontend`, `-SkipTests`, `-NoZip`, `-OneFile` (slower startup; default one-directory build is recommended).

### Runtime behavior and security

- Serves UI + API from one process on `http://127.0.0.1:<random free port>`; never binds to LAN interfaces.
- `APP_ENV=production`, fresh random HMAC signing secret per launch, CORS limited to the local origin, `TrustedHostMiddleware` allowing only `127.0.0.1`/`localhost`, strict CSP, and `ENABLE_ENGINE_API=true` scoped to the loopback desktop process.
- System tray menu (**Open DOWNLY**, **Open downloads folder**, **Open log file**, **Quit DOWNLY**), single-instance mutex, rotating logs at `%LOCALAPPDATA%\DOWNLY\logs\downly.log`.
- Automation flags: `DOWNLY_NO_BROWSER=1` skips auto-opening the browser; `DOWNLY_NO_TRAY=1` disables the tray icon.
- The executable is unsigned, so Windows SmartScreen may warn on first launch.

---

## Testing

```bash
# Backend (from backend/)
.\.venv\Scripts\python.exe -m pytest -q

# Frontend (from frontend/)
npm test
npm run build
```

---

## Hosting & Responsible Use

This project is shared **for learning**. If you host the website:

- Run the backend with `APP_ENV=production` and leave `ENABLE_ENGINE_API=false` for a preview-only site — engine routes stay disabled and the frontend falls back to `/api/v1/media/inspect` + `/api/v1/media/preview` with no download controls.
- To offer downloads on your own instance, enable the engine deliberately (`ENABLE_ENGINE_API=true`), install FFmpeg and Node.js, and provide adequate rate limits, storage, and abuse controls. Do **not** expose the engine publicly without understanding platform Terms of Service and the operational risks.
- Set `VITE_API_BASE_URL` at frontend build time to your backend URL and include the frontend origin in `CORS_ORIGINS`.
- Respect platform Terms of Service and copyright. DOWNLY never bypasses login walls, DRM, or private accounts, and never hosts media files permanently.
