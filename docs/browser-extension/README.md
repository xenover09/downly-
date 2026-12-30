# DOWNLY Browser Extension

The DOWNLY browser extension adds an IDM-style **floating DOWNLY button** and download panel to supported media
pages. It never extracts media by itself: it detects the page, then talks to the installed DOWNLY Desktop engine
on the same Windows PC through a Native Messaging host (`com.downly.engine`). Formats, sizes, progress, saved
files and errors all come from that local engine.

- **Extension + host version:** 1.0.0
- **Requires:** DOWNLY Desktop 1.4.1 or newer on Windows 10/11 (64-bit)
- **Manifest:** V3, extension ID `ncfaaamibcedbhleblhggabcehlgjock` (derived from the public `key` in `manifest.json`)
- **No cloud service:** no remote backend, analytics, cookies, credentials or browsing history collection

## How it works

```
Supported page
  └─ content script (Shadow DOM UI: floating button, panel, chips)
        │ chrome.runtime messages
        ▼
  MV3 service worker (status cache, inspect cache, RPC allowlist)
        │ chrome.runtime.connectNative("com.downly.engine")
        ▼
  downly_native_host.exe  (per-user, stdio JSON framing, HKCU registration)
        │ HTTP on 127.0.0.1:<port from %LOCALAPPDATA%\Downly\runtime.json>
        ▼
  DOWNLY Desktop engine (yt-dlp + FFmpeg/FFprobe) — auto-started on demand if installed
```

Finished downloads are saved by the host through the engine's existing `/save` flow into the local DOWNLY
downloads folder. Local file-system paths are never returned to web pages.

## Supported pages

| Platform | Support level | Page types |
| --- | --- | --- |
| YouTube | Primary | Standard videos (`/watch`), Shorts (`/shorts/<id>`), embeds (`youtube.com/embed/`, `youtube-nocookie.com/embed/`), `youtu.be/<id>` |
| Instagram | Primary | Reels (`/reel/`, `/reels/`) and public posts (`/p/`, `/tv/`) |
| Facebook | Best-effort | Public videos and reels |
| TikTok | Best-effort | Public videos |
| Pinterest | Best-effort | Public pins |

Direct media links (`.mp4`, `.webm`, `.m3u8`, `.mpd`, etc.), private/login-only, age-restricted or DRM-protected
content are **not** supported. DOWNLY does not bypass logins, paywalls or DRM.

## Where to go next

- [Install, update and uninstall](install.md)
- [Browser support and limitations](browser-support.md)
- [Troubleshooting](troubleshooting.md)
- [Privacy and permissions](privacy.md)
- [Testing](testing.md)
- [Chrome Web Store readiness](store-readiness.md)

## Source layout

```
browser-extension/
  manifest.json           Manifest V3 definition
  background/             service worker + native messaging bridge
  content/                Shadow DOM content script and CSS
  popup/                  toolbar popup
  settings/               options page
  shared/                 protocol + URL/platform adapters (browser + Node)
  icons/                  generated icons
  tools/                  icon generator, extension packager
  tests/                  Node unit tests + live browser (CDP) scenarios
native-messaging/
  host/                   stdlib-only Python native host (PyInstaller spec included)
  installer/              per-user registrar/uninstaller (PyInstaller spec included)
  configuration/          manifest templates for Chromium and Firefox
  tests/                  pytest suite for host and installer
  build_native.ps1        builds both frozen executables into native-messaging/dist/
  dist/                   downly_native_host.exe, downly_native_installer.exe
```
