<p align="center">
  <img src="docs/banner.png" alt="DOWNLY — Download Your Favorite Media. In One Place." width="100%" />
</p>

<p align="center">
  <strong>DOWNLY</strong> is a Windows desktop app that lets you download public videos, reels, pins, and images from YouTube, Instagram, Pinterest, Facebook, and TikTok — all in one place.
</p>

---

## ✨ Features

- **Five platforms in one app** — YouTube, Instagram, Pinterest, Facebook, and TikTok.
- **Preview before you download** — see the title, creator, thumbnail, and available formats.
- **Pick your quality** — choose the video or audio format that works for you.
- **Live download progress** — cancel or retry anytime.
- **Recent Downloads** — keep track of everything you have saved.
- **Light & dark mode** — a clean look that fits your style.
- **Private by design** — no account, no ads, no tracking, and no saved link history.

## 📥 Download

1. Go to the [Releases](https://github.com/xenover09/downly-/releases/latest) page.
2. Download **`DOWNLY-windows-x64.zip`**.
3. Extract the zip file.
4. Open the `DOWNLY` folder and run **`DOWNLY.exe`**.

> Keep the `DOWNLY` folder and its files together — the app needs them to run.
>
> DOWNLY is not code-signed yet, so Windows SmartScreen may show a warning on first launch. Click **More info → Run anyway** to continue.

## 🚀 How to Use

1. Copy the link of a public video, reel, pin, or post.
2. Paste the link into DOWNLY and click **Get Media**.
3. Choose a format and download — your file is saved straight to your PC.

## 🌐 Supported Platforms

| Platform | What you can download |
| --- | --- |
| **YouTube** | Public videos and audio formats |
| **Instagram** | Public reels, posts, and videos |
| **Pinterest** | Public pins, images, and videos |
| **Facebook** | Public videos and reels |
| **TikTok** | Public videos and photo posts |

> **Note:** DOWNLY only works with publicly available content. Private, login-required, age-restricted, or DRM-protected media is not supported. Available formats depend on what each platform publicly provides.

## 🛠️ Build from Source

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

- `release\DOWNLY\DOWNLY.exe` — the app
- `release\DOWNLY-windows-x64.zip` — the ready-to-share package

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

## 🧰 Tech Stack

- **Frontend:** React, TypeScript, Tailwind CSS, Vite
- **Backend:** Python, FastAPI, yt-dlp, FFmpeg
- **Desktop:** PyInstaller

## ⚖️ Disclaimer

DOWNLY is meant for downloading publicly available content for personal use. Please respect copyright laws and the terms of service of each platform. DOWNLY does not host, store, or bypass access to any media.

---

<p align="center">Made with ❤️ by <a href="https://github.com/xenover09">xenover09</a></p>
