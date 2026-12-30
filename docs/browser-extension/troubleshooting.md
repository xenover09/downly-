# Troubleshooting

## Quick checks

1. **Is the extension's helper registered?**

   ```powershell
   & "$env:LOCALAPPDATA\Programs\Downly\native\downly_native_installer.exe" status --json
   ```

   (For a portable build, run `native\downly_native_installer.exe status --json` from the extracted folder.)

   Check that the browser you use is listed under `registered_browsers`, `host_exe_present` is `true` and
   `desktop_exe_present` is `true`.

2. **Is DOWNLY Desktop working on its own?** Open DOWNLY manually and inspect/download a link. The extension calls
   the same local engine; it cannot do more than the desktop app.

3. **Look at the logs:**
   - `%LOCALAPPDATA%\Downly\logs\native-host.log` — operations and error codes from the helper.
   - `%LOCALAPPDATA%\Downly\logs\downly.log` — engine startup and yt-dlp/FFmpeg activity.
   - Service worker console: open `chrome://extensions` → DOWNLY → **service worker** (or `edge://extensions`).

## Common messages

| Code shown in the panel | Meaning / fix |
| --- | --- |
| `native_host_missing` | The browser could not find/launch `com.downly.engine`. Re-run the native installer for that browser (see [Install](install.md)), confirm the manifest path exists, then reload the extension/page. |
| `native_host_forbidden` | The extension ID is not in `allowed_origins`. For unpacked builds the ID must be `ncfaaamibcedbhleblhggabcehlgjock`. For a Web Store install, add the store item ID with `--extension-id`. |
| `desktop_not_installed` | DOWNLY Desktop was not found at the registered `desktop_exe` path. Install DOWNLY, or re-run `downly_native_installer.exe install --host-exe ... --desktop-exe ...`. |
| `desktop_not_running` | DOWNLY was not running and auto-start is disabled. Enable **Start DOWNLY Desktop automatically** in settings, use **Start DOWNLY** in the popup, or open DOWNLY manually. |
| `desktop_start_failed` | DOWNLY was launched but did not become ready in time. Open it once manually; check `downly.log` for missing WebView2 or startup errors. |
| `desktop_unreachable` | The engine's loopback port did not accept a connection. DOWNLY may have just closed or restarted; click **Retry**. The host bypasses system proxies for `127.0.0.1`. |
| `desktop_timeout` | The engine accepted the request but took longer than the host's HTTP budget (up to 240 s for inspection). YouTube can take 1–3 minutes when its fast client is challenged. Wait a moment and click **Retry**. |
| `media_unavailable` (HTTP 403 / bot check) | The platform refused anonymous access for that request, commonly YouTube's "Sign in to confirm you're not a bot" on some networks/IPs. Click **Retry**; if it persists, try again later or from another network. DOWNLY does not use cookies or bypass login/anti-bot checks. |
| `rate_limit_exceeded` / `rate_limited` | The local engine rate-limits requests (30 requests per 60 s per client). Wait about a minute. |
| `download_token_expired` / `invalid_download_token` | The format token from an earlier inspection is too old. Click **Refresh formats** or reopen the panel to inspect again. |
| `job_expired` / `job_not_found` | DOWNLY Desktop restarted or the job was cleared. Start the download again from the page. |
| `job_file_expired` / `file_not_available` | The saved file was moved or deleted from the DOWNLY downloads folder. Re-download it. |
| `ffmpeg_missing` | The engine's bundled FFmpeg is missing from `_internal\bin`; reinstall DOWNLY. |

You can also click **Open file** / **Show in folder** only when the host recorded a completed, saved download. The
panel never displays local filesystem paths; use **Open downloads folder** in the Recent tab to browse saved
files.

## The floating button does not appear

- The page must be a supported **media page** (a specific YouTube video/Short/embed, Instagram public Reel/post,
  etc.). YouTube home, search, channel and feed pages are intentionally unsupported.
- Check the toolbar popup: it shows whether the current page is supported and whether the local engine is ready.
- If **Show the DOWNLY floating button** is off in Settings, turn it on.
- If the engine is unavailable, the button is hidden by design. Open the popup and check the engine status, or
  click **Reconnect**.
- After installing/updating the extension unpacked, reload the already-open tab once (content scripts are injected
  at page load).
- On unsupported pages (including direct `.mp4`/`.m3u8` links) the button is intentionally absent.

## The panel says "Reading media details" for a long time

Inspection is performed by yt-dlp inside the local engine. Usually it takes 5–40 seconds. Under a YouTube
bot-check it can take up to ~2–3 minutes before returning `media_unavailable`. The host's HTTP timeout for
inspection is 240 s and the extension waits 260 s, so the panel eventually shows an error with a **Retry** button
rather than hanging forever. If the engine is killed/restarted mid-request you will get
`desktop_unreachable`/`desktop_timeout` — click **Retry**.

## Firefox

The installer registers a Firefox native messaging manifest and per-user registry key, but the extension package
in this repository is Chromium MV3 (Chrome/Edge/Brave/Vivaldi). Firefox runtime support is not yet tested; see
[Browser support](browser-support.md).

## Fullscreen

The button is best-effort in fullscreen: it can only move into a fullscreen container element. If the site
fullscreens a raw `<video>` or `<iframe>`, browsers do not allow injecting an overlay into it, so the button is
not visible until you exit fullscreen.

## Clean removal

To remove only the native helper registrations without uninstalling DOWNLY Desktop:

```powershell
& "$env:LOCALAPPDATA\Programs\Downly\native\downly_native_installer.exe" uninstall
```

Then remove the extension from the browser. See [Install](install.md#uninstall) for details.
