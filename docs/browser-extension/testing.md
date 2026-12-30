# Testing

This page explains how to run each test layer and records what was actually executed for this branch versus what
was not. All automated tests are local; none of them contact a DOWNLY server (there is none) or use fake media
data — live scenarios use the real desktop engine and real yt-dlp/FFmpeg.

## 1. Node unit tests (no dependencies)

Requires Node.js 22 or newer (the tests use the built-in `node:test` runner and, for the browser harness, the
built-in `WebSocket`/`fetch`).

```powershell
$files = Get-ChildItem browser-extension\tests -Filter *.test.js | ForEach-Object { $_.FullName }
node --test @files
```

Suites:

| File | Covers |
| --- | --- |
| `manifest.test.js` | MV3 manifest shape, permissions, files exist, 16/32/48/128 icons, no inline scripts, key-derived extension ID. |
| `platforms.test.js` | URL detection per platform, canonical URLs, Shorts preservation, embed/youtu.be normalization, Instagram/Facebook/TikTok/Pinterest patterns, rejection of direct media links, feeds, profiles, lookalike hosts and private IDs. |
| `protocol.test.js` | Host name, request/response shape, timeouts (including `inspect_media` 260 s), error copy for every host/backend code, settings normalization, job/format/history normalizers, byte/speed/ETA formatting. |
| `native-bridge.test.js` | Single lazy native port, request serialization, request IDs, per-operation timeouts and stale-response rejection, port closure on timeout, disconnect and `lastError` mapping, recovery on the next request. |
| `service-worker.test.js` | Status cache and invalidation (including `desktop_timeout`), auto-start policy, settings changes, status broadcasts, inspect cache/force/dedupe, local rejection of unsupported pages, RPC allowlist and parameter cleaning, inspection-cache clearing on token failures, malformed payload rejection. |

## 2. Python tests (native host + installer)

Run with the project virtualenv Python (stdlib-only host code):

```powershell
& .\backend\.venv\Scripts\python.exe -m pytest native-messaging\tests -q
```

| File | Covers |
| --- | --- |
| `test_framing.py` | Native messaging 4-byte length framing, message limits, malformed input. |
| `test_protocol.py` | Operation allowlist, parameter validation, error objects and copy, request IDs, version/protocol payloads. |
| `test_engine.py` | Runtime file parsing and strict `http://127.0.0.1:<port>` validation, proxy-bypass opener, redirect rejection, timeout mapping (`desktop_unreachable`, `desktop_timeout`), a busy engine's health timeout being reported as running only when the recorded PID is a live `DOWNLY.exe` (stale PIDs stay stopped so auto-start still runs), desktop launch and wait, host-side response sanitizing (no local paths). |
| `test_service.py` | Every host operation (`get_status`, `start_desktop`, `inspect_media`, `start_download`, `get_download_status`, `pause_download`, `resume_download`, `cancel_download`, `retry_download`, `get_download_history`, `open_file`, `reveal_file`, `open_downloads_folder`), auto-save on completion, job persistence/locking, retries of transient save errors, `job_expired` on 404 after engine restart, `desktop_timeout`, error mapping. |
| `test_store.py` | Download record store: atomic writes, locking, size limits, sanitising. |
| `test_installer.py` | Per-user install/uninstall/status in a fake registry and isolated `LOCALAPPDATA`: manifests for Chromium + Firefox, all seven browser registry keys, extension-ID accumulation/validation, browser filters, preserved IDs on update, uninstall cleanup, executable validation. |

## 3. Extension package validation

```powershell
& .\backend\.venv\Scripts\python.exe browser-extension\tools\package_extension.py
```

The packager fails on a non-MV3 manifest, a missing `key`, missing/extra/forbidden permissions, missing referenced
files, unsafe paths, inline scripts, remote scripts or a non-empty `allowed_origins` surprise. It writes the
deterministic Web Store zip and clean unpacked folder to `release\`.

## 4. Live browser end-to-end harness

`browser-extension/tests/e2e/live-browser.mjs` drives a real browser over the Chrome DevTools Protocol using
`cdp.mjs` (Node 22+ built-ins only). It talks to a browser started with the unpacked build loaded, which in turn
talks to the registered native host and the real local DOWNLY engine.

### Launching a test browser

Use a **separate profile directory**, never your daily browser profile. Recommended flags for a quiet, headless
run that does not play audio/video and does not autoplay:

```powershell
$repo   = (Get-Location).Path
$ext    = Join-Path $repo "release\downly-extension-1.0.0-unpacked"
$cft    = "C:\path\to\chrome-for-testing\chrome.exe"   # or chrome.exe / msedge.exe
$profile = Join-Path $env:TEMP "downly-e2e-profile"
Start-Process $cft -ArgumentList @(
  "--headless=new", "--mute-audio",
  "--remote-debugging-port=9339",
  "--user-data-dir=`"$profile`"",
  "--disable-extensions-except=`"$ext`"",
  "--load-extension=`"$ext`"",
  "--no-first-run", "--no-default-browser-check",
  "--autoplay-policy=document-user-activation-required",
  "--window-size=1500,1000", "about:blank"
)
```

Notes:

- Chrome for Testing / Chromium accept `--load-extension` reliably. Recent branded Google Chrome builds may ignore
  it unless developer mode / policy allows sideloading; Edge 159 accepted the same flags in testing.
- The test browser must be started **after** the native host is registered for that browser family (the packaged
  installer registers Chrome, Chrome for Testing, Chromium, Edge, Brave, Vivaldi and Firefox under `HKCU`).
- In an automated/headless session where no one can dismiss the app's WebView2 dialogs, the windowed DOWNLY
  process may close itself during long tests. For the long download scenarios the engine can be started without
  its UI (`DOWNLY.exe --no-window`, the packaged app's own testing flag). It is the same server, yt-dlp, FFmpeg
  and `/save` flow. Windowed cold auto-start was exercised separately: the host launched the installed
  `DOWNLY.exe` without `--no-window` and the engine became ready, but the windowed launcher closed itself about
  10 s later in this automated session — see [section 5](#cold-auto-start-with-the-windowed-app-partially-verified).

### Scenarios

All scenarios print logs and a final `E2E_RESULT <json>` line; pass `--report <file>` to also save the JSON and
exit code 0 only when `ok` is true.

```powershell
# Inspect a page: floating button, panel, real title/thumbnail/formats/sizes
node browser-extension\tests\e2e\live-browser.mjs --port 9339 --scenario inspect `
  --url "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --expect loaded

# Download the selected format, wait for completion and the saved file line
node browser-extension\tests\e2e\live-browser.mjs --port 9339 --scenario download `
  --url "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --format height_360 --timeout 480000 --recent

# SPA navigation: supported -> another supported page -> unsupported page -> back
node browser-extension\tests\e2e\live-browser.mjs --port 9339 --scenario spa `
  --url "https://www.youtube.com/watch?v=dQw4w9WgXcQ" `
  --next-url "https://www.youtube.com/shorts/dQw4w9WgXcQ" `
  --unsupported-url "https://www.youtube.com/feed/subscriptions"

# No host/no button on a non-media page of an allowlisted site
node browser-extension\tests\e2e\live-browser.mjs --port 9339 --scenario unsupported `
  --url "https://www.youtube.com/feed/subscriptions"

# Fullscreen best-effort on the YouTube player container
# (the scenario calls Page.bringToFront + Emulation.setFocusEmulationEnabled first,
# because headless targets are not focused and refuse requestFullscreen otherwise)
node browser-extension\tests\e2e\live-browser.mjs --port 9339 --scenario fullscreen `
  --url "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# Settings page + toolbar popup + live settings propagation
node browser-extension\tests\e2e\live-browser.mjs --port 9339 --scenario ui `
  --url "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

Download/recent options:

- `--recent` switches to the **Recent** tab after completion and snapshots the rows.
- `--click-show-folder` and `--click-downloads-folder` click **Show in folder** and **Open downloads folder** and
  wait for the host response. They open File Explorer windows.
- `--click-open-file` clicks **Open file**, which makes Windows open the saved media in your default player.
  **Do not pass this flag if you do not want media playback.** It was intentionally not used in the headless
  runs recorded below; `open_file` is covered by the Python host suite and by the same RPC/UI path as
  **Show in folder**.
- `--keep-open` leaves the page open; a follow-up `--reuse` download run reuses it. This is how the expired-token
  refresh was verified: inspect with `--keep-open`, restart the engine, then run
  `--scenario download --reuse --format height_360`.

The harness refuses to fail only on ordinary page console noise (ads, DRM, network); extension exceptions are
still treated as failures.

## 5. Test results for this branch

Executed on 2026-12-30 on Windows 10 (10.0.19045) with Chrome for Testing 159.0.8154.112, Microsoft Edge
159.0.4402.78, Node.js v24.15.0, Python 3.12.10 (`backend\.venv`) and DOWNLY Desktop 1.4.1 installed per-user from
`release\DOWNLY-Setup.exe`.

No media playback occurred during any test: test browsers were launched with `--mute-audio` and
`--autoplay-policy=document-user-activation-required`, the harness injects `NO_MEDIA_PLAYBACK` into every page
(overrides `HTMLMediaElement.play()`, mutes and pauses media elements, blocks autoplay), and `--click-open-file`
was never passed to any run.

### Automated suites

| Check | Command | Result |
| --- | --- | --- |
| Node unit tests | `node --test <browser-extension\tests\*.test.js>` | **56 passed, 0 failed** (5 files) |
| Host + installer pytest | `backend\.venv\Scripts\python.exe -m pytest native-messaging\tests -q` | **214 passed, 0 failed** (9.9 s; rerun 14.4 s) |
| Extension package validation | `backend\.venv\Scripts\python.exe browser-extension\tools\package_extension.py` | **Passed** — `release\downly-extension-1.0.0.zip` (84,153 bytes, 17 files) + clean `release\downly-extension-1.0.0-unpacked\` |
| Frozen helper build | `native-messaging\build_native.ps1` | `downly_native_host.exe` 8,018,125 bytes (version 1.0.0), `downly_native_installer.exe` 7,349,229 bytes |
| Windows installer compile | `ISCC.exe /DAppVersion=1.4.1 packaging\downly.iss` | `release\DOWNLY-Setup.exe` 149,517,771 bytes (149.5 MB) built with the final native helpers (compile 279.7 s) |
| Silent install / upgrade of the installer | `DOWNLY-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` | Exit 0; installed `native\downly_native_host.exe` (8,018,125 bytes) and `downly_native_installer.exe` (7,349,229 bytes) SHA-256 match `native-messaging\dist`; `downly_native_installer.exe status --json` → `installed: true`, `manifest_valid: true`, `host_exe_present: true`, `desktop_exe_present: true`, all 7 browser registrations present; uninstall entry "Downly 1.4.1" present |
| Silent uninstall | `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` | Exit 0; `%LOCALAPPDATA%\Programs\Downly` removed; all 7 HKCU `NativeMessagingHosts\com.downly.engine` values and the Windows uninstall entry removed; `%LOCALAPPDATA%\Downly\NativeMessaging` and `native-host` removed; only `logs`, `webview2`, `library.json`, `runtime.json` and saved downloads kept (as documented) |

### Live browser scenarios (executed)

Each run used the real unpacked extension (`release\downly-extension-1.0.0-unpacked\`), the registered frozen
`downly_native_host.exe`, and the real local DOWNLY engine with yt-dlp/FFmpeg/FFprobe. Raw reports were written
outside the repository.

| Browser | Scenario | Result | Observed |
| --- | --- | --- | --- |
| Chrome for Testing (headless) | Inspect YouTube watch `dQw4w9WgXcQ` | **PASS** | Floating button top-right; title "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)", "YouTube · YouTube video · by Rick Astley", 3:33; thumbnail 1280×720; 8 engine formats: `best` 78.3 MB, `height_360` 9.2 MB, `height_480` 14.6 MB, `height_720` 26.4 MB, `height_1080` 78.3 MB, `height_1440` 145 MB, `height_2160` 343 MB, `audio_mp3`; no extension errors. |
| Chrome for Testing (headless) | Download watch `height_360`, `--recent --click-show-folder --click-downloads-folder` | **PASS** | Real progress with bytes/speed/ETA (e.g. `511 KB / 8.0 MB · 1.5 MB/s · 5s left`), `completed 100%`, saved `Rick_Astley_-_Never_Gonna_Give_You_Up_Official_Video_4K_Remaster.mp4 · 11.4 MB` (11,903,240 bytes; ffprobe: MP4, 213.09 s). **Show in folder** and **Open downloads folder** were clicked and responded ok; **Open file** was not clicked. Recent tab listed the saved item. |
| Chrome for Testing (headless) | Expired download token after engine restart (`--keep-open`, engine stopped and restarted on a new port) | **PASS** | First `start_download` was rejected by the engine with `invalid_download_token` (HTTP 403, host log 12:13:13). The extension cleared the inspection cache, re-inspected and retried once; the new job progressed (8% → 74% observed while attached) and the engine finished it after the harness was stopped; the host auto-saved `..._4K_Remaster (2).mp4` (11,903,240 bytes) and the popup Recent tab showed it as saved. |
| Chrome for Testing (headless) | Inspect real Short `youtube.com/shorts/NiWdCFVpq3c` | **PASS** | URL kept as `/shorts/...`; title "POV: Mummy Ne Reels Pakad Li 😂 Akhir Mein Twist! 💀 #shorts #funny #relatable", "YouTube Short · by S.R's Hub", 0:24; formats `best` 9.2 MB, `height_1080` 2.6 MB, `audio_mp3`; thumbnail 1280×720. |
| Chrome for Testing (headless) | Download real Short `height_1080` | **PASS** | Progress → `completed 100%`; saved `POV_Mummy_Ne_Reels_Pakad_Li_Akhir_Mein_Twist_shorts_funny_relatable.mp4 · 2.6 MB` (2,713,212 bytes); Recent tab listed it. |
| Chrome for Testing (headless) | SPA navigation: watch → `pushState` `/shorts/...` → `pushState` `/feed/subscriptions` → back | **PASS** | Single root through every step: 1 → 1 (top-right, fab at x=1336,y=84) → 0 → 1; no duplicate hosts and no extension errors. |
| Chrome for Testing (headless) | Unsupported page `youtube.com/feed/subscriptions` | **PASS** | `rootCount: 0`, no shadow host mounted. |
| Chrome for Testing (headless) | Inspect YouTube embed `/embed/dQw4w9WgXcQ` | **PASS** | Loaded with label "YouTube embed"; same 8 real formats and sizes. |
| Chrome for Testing (headless) | Inspect short link `youtu.be/dQw4w9WgXcQ` | **PASS** | Redirected to the watch page and loaded as "YouTube video"; 8 formats. |
| Chrome for Testing (headless) | UI scenario: settings page, live settings propagation, popup | **PASS** | Settings page: "DOWNLY Desktop v1.4.1 is ready", "yt-dlp ready · FFmpeg ready · JS runtime: node", Extension v1.0.0. Changing position to `bottom-left` moved the live fab; disabling the floating button removed the root, re-enabling remounted it; restoring `top-right` placed the fab at x=1336,y=84. Popup loaded and listed recent downloads. No extension/page errors. |
| Chrome for Testing (headless) | Fullscreen best-effort (`#movie_player` container) | **PASS** | After `Page.bringToFront` + `Emulation.setFocusEmulationEnabled`, `#movie_player.requestFullscreen()` was granted; `#downly-extension-root` moved inside the fullscreen `<div id="movie_player">` (`parentIsFullscreen: true`, single root, fab 130×44, open panel 392×264 still visible). `exitFullscreen()` returned the host to `<html>` (`parentIsDocumentElement: true`, fab 130×44). Without focus emulation headless Chrome refuses the request ("not granted"); one headful attempt in this automated session lost its DevTools socket before the overlay mounted. |
| Microsoft Edge 159 (headless) | Host/extension probe from the service worker | **PASS** | `available: true`, `hostConnected: true`, desktop running v1.4.1 with yt-dlp/FFmpeg/FFprobe. |
| Microsoft Edge 159 (headless) | Inspect YouTube watch `dQw4w9WgXcQ` | **PASS** | Same title, 1280×720 thumbnail, 8 formats/sizes, single root, no extension errors. |
| Microsoft Edge 159 (headless) | Inspect public Instagram Reel `instagram.com/reel/DhXkmilv2MU/` | **PASS** | Title "Video by astro_anil", "Instagram · Instagram Reel · by Anil \| Astronaut Space Doctor"; formats `best` (MP4 · Best quality (up to 1080p)), `height_1280`, `height_1920`, `audio_mp3` (no sizes — the engine supplied none); thumbnail 720×1280. |
| Microsoft Edge 159 (headless) | Download public Instagram Reel (`best`) + `--recent` | **PASS** | Real progress (`739 KB / 14.4 MB · 584 KB/s` … `13.0 MB / 14.4 MB · 1.2 MB/s · 1s left`), FFmpeg stage (`Finalizing media file…`, VP9 → H.264/AAC transcode), `completed 100%`, saved `Video_by_astro_anil.mp4 · 26.8 MB` (28,138,028 bytes; ffprobe: MP4, 40.15 s). Recent tab showed the saved item first and listed 5 records; no extension errors. |
| Host helper lifecycle | `downly_native_installer.exe status --json` and registry inspection | **PASS** | `installed: true`, `host_exe_present: true`, `desktop_exe_present: true`; HKCU `NativeMessagingHosts` values for Chrome, Chrome for Testing, Chromium, Edge, Brave, Vivaldi and Firefox point at the per-user manifest files; manifest `path` points at the installed host exe. |

### Cold auto-start with the windowed app (partially verified)

With the final host installed and **no DOWNLY process running** (stale `runtime.json` pointing at a dead PID, closed
port), opening a YouTube watch page in Chrome for Testing triggered the on-demand launch:

- host log: `12:40:17 Starting DOWNLY Desktop on demand` → `12:40:26 DOWNLY Desktop local engine is ready` (9 s);
- `downly.log`: the installed windowed `DOWNLY.exe` started uvicorn and loaded its UI;
- the extension received the available status and mounted the floating button.

The windowed launcher then closed itself at `12:40:36` (`Window event closing after 10.4s` → `Shutting down DOWNLY`)
just before its paint confirmation finished (`Paint + DOM confirmed` at `12:40:36.922`). This is the pre-existing
v1.4.1 paint-watchdog race in this automated session, not extension or host code. The inspection that followed
failed with `desktop_unreachable` because its engine had just shut down.

- **Verified:** dead-PID detection, the host launching the installed `DOWNLY.exe`, the local engine becoming ready,
  and the button mounting after auto-start.
- **Not verified end-to-end:** a completed inspect or download from a cold auto-start under automation, because
  the windowed launcher did not stay open in this session. With the engine started via `DOWNLY.exe --no-window`,
  every inspect/download scenario above passed. On a normal interactive desktop the window stays open; a manual
  cold start in an interactive session is recommended before Store submission.

### Fixes made during live testing

- **Expired download tokens:** restarting the engine invalidates its inspection tokens. The service worker now
  clears the inspection cache on `invalid_download_token` / `download_token_expired`, and the content script
  re-inspects once and retries the download with a fresh format. Covered by a Node unit test and the live
  restart test above.
- **Busy engine vs. stale `runtime.json`:** while the engine was finalizing media, its health check could exceed
  the host's 2 s timeout; the host then reported DOWNLY as stopped and auto-started a second desktop window. A
  first fix (treat any health timeout as "busy") broke cold auto-start, because Windows can take ~2 s to refuse a
  closed loopback port, so a stale runtime file also produced a timeout. The final host checks that the PID in
  `runtime.json` is a live `DOWNLY.exe` (`_runtime_process_alive`) before treating a health timeout as a busy
  engine; dead PIDs still count as stopped and trigger auto-start. Covered by pytest
  (`test_ping_runtime_treats_health_timeout_as_busy_not_stopped`,
  `test_runtime_process_alive_rejects_invalid_and_foreign_pids`) and the cold auto-start runs above (the cold run
  before the PID check ended in `desktop_unreachable` because the dead engine was treated as merely busy; after the
  fix the host launched `DOWNLY.exe`).

### Not executed or not verified

- **Platforms without a live run:** Facebook, TikTok and Pinterest are covered by URL detection/canonicalization unit
  tests only; no live inspect or download was attempted. Instagram was verified live for one public Reel only —
  feed posts (`/p/...`, `/tv/...`) were not tested live. These platforms remain best-effort.
- **Browsers without a live run:** Brave, Vivaldi, branded Google Chrome, Chromium and Firefox. Registration was
  verified in HKCU; only Chrome for Testing and Microsoft Edge were driven live. Firefox has no extension build yet.
- **Other unsupported-page live checks:** direct media URLs (`.mp4`, `.m3u8`, …) and non-allowlisted sites are
  rejected by unit tests; live unsupported checks used YouTube feed pages only.
- **Pause / Resume / Cancel / Retry clicks in the live panel:** the host operations are covered by pytest, and the
  buttons were observed while a job was running, but they were not clicked in the live browser runs.
- **Open file in a live run:** intentionally never clicked, because it launches the default media player. The host
  RPC is covered by pytest and uses the same response/UI path as the two folder actions that were clicked live.
- **Fullscreen variants:** only the YouTube `#movie_player` container in headless Chrome for Testing was verified.
  Headful fullscreen, Instagram/TikTok players and replaced-element fullscreen (raw `<video>`, `<iframe>`,
  `<canvas>`, where the browser does not allow an overlay) were not verified; treat fullscreen as best-effort.
- **Windowed DOWNLY app under automation:** the windowed app's WebView2 startup is unstable in this automated
  session (pre-existing v1.4.1 behavior; paint-watchdog close around 10 s), so long-running inspect/download
  scenarios used the installed `DOWNLY.exe --no-window` engine flag. Cold auto-start with the windowed app is
  described above: launch and engine-ready were verified, but the app closed itself before an inspect completed.
- **Chrome Web Store submission:** not performed. The zip and listing material are prepared; see
  [Store readiness](store-readiness.md).
- **Non-Windows platforms:** the desktop engine and the native messaging helper are Windows-only.
