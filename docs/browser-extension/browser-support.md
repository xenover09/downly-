# Browser Support and Limitations

## Browsers

| Browser | Status | Notes |
| --- | --- | --- |
| **Google Chrome** | Primary target | Tested live with Chrome for Testing (Chromium 159) using the unpacked build and the frozen native host (inspect, download, SPA, UI, fullscreen). Minimum manifest requirement: Chrome 102. |
| **Microsoft Edge** | Supported (Chromium) | Tested live with Edge 159 headless (inspect, Instagram Reel inspect + download). Uses the same extension and native manifest; registered under `Software\Microsoft\Edge\NativeMessagingHosts`. |
| **Brave** | Supported (Chromium) | Registered under `Software\BraveSoftware\Brave-Browser\NativeMessagingHosts`. |
| **Vivaldi** | Supported (Chromium) | Registered under `Software\Vivaldi\NativeMessagingHosts`. |
| **Chromium / Chrome for Testing** | Supported | Registered separately so test browsers can load the helper. |
| **Firefox** | Registration only, not packaged or runtime-tested | The installer writes a Firefox manifest (`allowed_extensions`) and the per-user registry key. A Firefox-specific extension build is not included yet; use a Chromium browser for now. |

All Chromium browsers share the normalized extension UI and RPC protocol. If a browser is not installed during
setup, its registry value is simply unused.

## Supported page detection

The content script only runs on the HTTPS allowlist declared in `manifest.json` (YouTube, Instagram, Facebook,
TikTok, Pinterest and their short-link domains). Within those hosts, URLs are matched by `shared/platforms.js`:

| Platform | Accepted pages | Inspected as |
| --- | --- | --- |
| YouTube | `/watch?v=ID`, `/shorts/ID`, `/live/ID`, `/embed/ID`, `youtu.be/ID` | Canonical `https://www.youtube.com/watch?v=ID` (Shorts stay `/shorts/ID` for the engine) |
| Instagram | `/<user>/reel/CODE`, `/reels/CODE`, `/<user>/p/CODE`, `/tv/CODE` | Canonical Instagram URL for the same post |
| Facebook | Public video / reel / watch / fb.watch links | Original cleaned URL |
| TikTok | Public video links, short links | Original cleaned URL |
| Pinterest | Public pin links, country subdomains (`xx.pinterest.com`), `pin.it` | Original cleaned URL |

YouTube Shorts keep their `/shorts/<id>` URL when inspected so the engine uses Shorts-specific metadata; watch,
embed and `youtu.be` links are canonicalized to the watch URL. Instagram URLs are normalized to
`https://www.instagram.com/<kind>/<code>/`.

### Explicitly unsupported

- Direct media files: `.mp4`, `.webm`, `.m3u8`, `.mpd`, `.mov`, `.mkv`, `.m4v`, `.mp3`, `.m4a`, `.aac`, `.flac`, `.wav`.
- Private, login-only, age-restricted, region-locked or DRM-protected content.
- Profile pages, search pages, feeds, playlists and any URL without a specific public media item.
- Any site outside the five allowlisted platforms.

The floating button is never mounted on unsupported pages, and nothing is sent to the host for them (the
content script only checks the URL locally).

## Floating button behaviour

- **Placement:** top-right by default; configurable in Settings to top-right, top-left, bottom-right or bottom-left.
- **Visibility:** only on supported pages and only while the local DOWNLY engine is reported available. If the
  engine stops, the button is removed; when it becomes available again it remounts (without duplicates).
- **Auto-start:** if DOWNLY Desktop is installed but not running, opening a supported page asks the background
  worker to start it (enabled by default via **Start DOWNLY Desktop automatically**).
- **SPA navigation:** YouTube and Instagram change URLs without a full reload. The script listens for the
  Navigation API (`currententrychange`), `popstate`, `hashchange` and YouTube's `yt-navigate-finish` events;
  the old host is removed, in-flight inspections are ignored, and the UI remounts for the new media URL. A
  low-frequency URL check (1.2 s, paused while the tab is hidden) is used only in browsers without the Navigation
  API.
- **Shadow DOM isolation:** the entire UI lives in `#downly-extension-root` with a Shadow DOM and event
  isolation, so page styles and page scripts do not interfere with the panel (and vice versa).

## Fullscreen (best-effort)

When an element enters fullscreen via the Fullscreen API, the browser only renders the fullscreen element and its
descendants. On `fullscreenchange`, the content script moves the host root into the fullscreen element if that
element can contain children (for example, a player container `<div>`). When the element is a replaced element
such as a raw `<video>`, `<iframe>` or `<canvas>`, the browser offers no way to inject an overlay, so the button
is not visible in that fullscreen view. Exiting fullscreen moves the host back to `<html>`.

This was verified live in headless Chrome for Testing on a YouTube watch page using the `fullscreen` harness
scenario: requesting fullscreen on `#movie_player` moved `#downly-extension-root` inside the fullscreen `<div>`
(single root, floating button 130×44, open panel 392×264 still visible) and exiting returned it to `<html>`.
Headless targets need `Page.bringToFront` and `Emulation.setFocusEmulationEnabled` before the request is granted;
the harness does this. Headful runs, other players and replaced-element fullscreen were not verified, so treat
fullscreen elsewhere as best-effort. See [Testing](testing.md) for the full list of what was and was not executed.

## Resource and privacy design

- No background polling while idle. Status is cached in the service worker for 12 s when available / 6 s when
  unavailable; inspection results are cached for 90 s (max 20 entries) and de-duplicated while in flight.
- Job status is polled only while a panel is open, the tab is visible, and a job is queued/running/paused (or
  completed but still being saved). Polling stops when the panel closes or the tab is hidden.
- No remote code, no remote API calls, no cookies/history permissions. Only `nativeMessaging`, `storage` and
  `activeTab` are requested.
