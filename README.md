<p align="center">
  <img src="docs/banner.png" alt="DOWNLY — Download Your Favorite Media. In One Place." width="100%" />
</p>

<p align="center">
  <strong>DOWNLY</strong> is a Windows desktop app that lets you download public videos, reels, pins, and images from YouTube, Instagram, Pinterest, Facebook, and TikTok — all in one place.
</p>

---

##  Features

- **Five platforms in one app** — YouTube, Instagram, Pinterest, Facebook, and TikTok.
- **Preview before you download** — see the title, creator, thumbnail, and available formats.
- **Pick your quality** — choose the video or audio format that works for you.
- **Live download progress** — cancel or retry anytime.
- **Recent Downloads** — keep track of everything you have saved.
- **Browser extension (Chrome / Edge / Brave)** — a floating DOWNLY button and download panel on supported pages that reuses the local desktop engine. See [Browser Extension](#browser-extension).
- **Light & dark mode** — a clean look that fits your style.
- **Private by design** — no account, no ads, no tracking, and no saved link history.

##  Download

### Installer (recommended)

1. Go to the [Releases](https://github.com/xenover09/downly-/releases/latest) page.
2. Download **`DOWNLY-Setup.exe`** and run it.
3. DOWNLY installs like normal software — Desktop/Start Menu shortcut included, with an uninstaller.
4. Open **DOWNLY** from the shortcut. It opens in its own app window.

### Portable zip

1. Download **`DOWNLY-windows-x64.zip`** from the same Releases page.
2. Extract the zip file.
3. Open the `DOWNLY` folder and run **`DOWNLY.exe`**. Keep the folder and its files together — the app needs them to run.

> DOWNLY is not code-signed yet, so Windows SmartScreen may show a warning on first launch. Click **More info → Run anyway** to continue. This is normal for free unsigned software.
>
> DOWNLY's app window uses the free Microsoft Edge WebView2 runtime, which is already included with Windows 11 and most Windows 10 PCs. If it is missing, DOWNLY will offer the free download page on first launch.

##  How to Use

1. Copy the link of a public video, reel, pin, or post.
2. Paste the link into DOWNLY and click **Get Media**.
3. Choose a format and download — your file is saved straight to your PC.

##  Browser Extension

The optional browser extension adds an IDM-style floating **DOWNLY** button near supported media on the web. Clicking it opens a panel with the real title, thumbnail, formats and sizes read live from your local DOWNLY engine, plus live progress, Pause/Cancel/Retry, Open file / Show in folder and Recent downloads.

- **Extension:** `browser-extension/` (Manifest V3, extension ID `ncfaaamibcedbhleblhggabcehlgjock`, version 1.0.0)
- **Native Messaging host:** `native-messaging/` (`com.downly.engine`, per-user install, no admin required)
- **Browsers registered:** Chrome, Chrome for Testing, Chromium, Edge, Brave, Vivaldi and Firefox (Firefox manifest registration only; Chromium browsers are the supported target)
- **Primary platforms:** YouTube (standard videos, Shorts, embeds) and Instagram (Reels, public posts). Facebook, TikTok and Pinterest are best-effort. Direct media links (MP4/WebM/HLS/DASH) are not supported.
- **Local only:** no cloud backend, no cookies/credentials/history collection, no local file paths exposed to web pages.

The Windows installer registers the native helper for the current user during setup. To use the extension:

1. Run `DOWNLY-Setup.exe` built from this branch (it ships `native\downly_native_host.exe` and `native\downly_native_installer.exe`), or for a portable build run `native\downly_native_installer.exe install --host-exe native\downly_native_host.exe --desktop-exe DOWNLY.exe` once.
2. Build or extract the extension package: `release\downly-extension-1.0.0.zip` / `release\downly-extension-1.0.0-unpacked\` (build with `python browser-extension\tools\package_extension.py`).
3. Open `chrome://extensions` (or `edge://extensions`, `brave://extensions`), enable **Developer mode**, click **Load unpacked** and choose the unpacked folder (or unpack the zip).
4. Visit a supported media page and click the floating **DOWNLY** button (or the toolbar icon).

Full documentation: [Install, update & uninstall](docs/browser-extension/install.md) · [Browser support & limitations](docs/browser-extension/browser-support.md) · [Troubleshooting](docs/browser-extension/troubleshooting.md) · [Privacy & permissions](docs/browser-extension/privacy.md) · [Testing](docs/browser-extension/testing.md).

##  Supported Platforms

| Platform | What you can download |
| --- | --- |
| **YouTube** | Public videos and audio formats |
| **Instagram** | Public reels, posts, and videos |
| **Pinterest** | Public pins, images, and videos |
| **Facebook** | Public videos and reels |
| **TikTok** | Public videos and photo posts |

> **Note:** DOWNLY only works with publicly available content. Private, login-required, age-restricted, or DRM-protected media is not supported. Available formats depend on what each platform publicly provides.

##  Build from Source

### Requirements

- Windows 10/11 (64-bit)
- [Node.js](https://nodejs.org/) 20 or newer
- [Python](https://www.python.org/) 3.12
- FFmpeg and Node.js for local downloads (the Windows build script sets these up automatically)

### Build the Windows app

```powershell
git clone https://github.com/xenover09/downly-.git
cd downly-
powershell -ExecutionPolicy Bypass -File .\build_windows_exe.ps1
```

The script installs the dependencies and creates:

- `release\DOWNLY\DOWNLY.exe` — the app (opens in its own window via pywebview/WebView2)
- `release\DOWNLY\native\downly_native_host.exe` and `downly_native_installer.exe` — browser extension native messaging helpers
- `release\DOWNLY-windows-x64.zip` — the portable ready-to-share package

Add `-Installer` (requires free [Inno Setup 6](https://jrsoftware.org/isinfo.php)) to also create `release\DOWNLY-Setup.exe`; its setup/uninstall steps register and remove the native messaging host for the current user. Pushing a `v*` tag runs the GitHub Actions workflow, which builds both desktop files and attaches them to the GitHub Release automatically.

Build the browser extension package separately (Node unit tests and Python host/installer tests are described in [Testing](docs/browser-extension/testing.md)):

```powershell
# Chrome-ready zip + unpacked build in release\
& .\backend\.venv\Scripts\python.exe .\browser-extension\tools\package_extension.py

# Frozen native host + per-user installer in native-messaging\dist\
powershell -ExecutionPolicy Bypass -File .\native-messaging\build_native.ps1
```

### Run locally for development

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend (in a second terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

##  Tech Stack

- **Frontend:** React, TypeScript, Tailwind CSS, Vite
- **Backend:** Python, FastAPI, yt-dlp, FFmpeg
- **Desktop:** PyInstaller, pywebview (native window), Inno Setup installer
- **Browser extension:** Manifest V3, vanilla JS (no bundler), Shadow DOM UI, stdlib Python native messaging host (PyInstaller)

##  Disclaimer

DOWNLY is meant for downloading publicly available content for personal use. Please respect copyright laws and the terms of service of each platform. DOWNLY does not host, store, or bypass access to any media.

---

<p align="center">Made with ❤️ by <a href="https://github.com/xenover09">xenover09</a></p>
