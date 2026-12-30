# Privacy and Permissions

DOWNLY's browser extension is **local-only**. It has no cloud backend, no analytics, no ads, no telemetry and no
remote code. Everything happens between the browser, the native messaging host on the same PC, and the local
DOWNLY Desktop engine listening on `127.0.0.1`.

## Permissions requested

| Permission | Why it is needed |
| --- | --- |
| `nativeMessaging` | Talk to `com.downly.engine`, the small helper that forwards requests to the installed DOWNLY Desktop engine. |
| `storage` | Save the three user settings (`floatingButtonEnabled`, `buttonPosition`, `autoStartDesktop`) in `chrome.storage.local`. |
| `activeTab` | Let the toolbar popup read the current tab's URL/title when you explicitly open the popup, and send an "open panel" message to that tab. |

The extension does **not** request `cookies`, `history`, `tabs`, `webRequest`, `downloads` or broad host
permissions. Content scripts are injected only on the small HTTPS allowlist of supported platforms, and the
optional host permission set is limited to those same domains for the two web-accessible icon files.

## What is collected or stored

Stored locally on the PC:

- **Extension settings** in `chrome.storage.local` (three values listed above).
- **Short-lived in-memory caches** in the MV3 service worker: engine status (12 s / 6 s), last 20 inspection
  results (90 s), in-flight request de-duplication. These disappear when the service worker stops.
- **Host download record** in `%LOCALAPPDATA%\Downly\native-host\downloads.json`: title, platform, format label,
  job id, progress/status, saved filename (not the full local path), timestamps and error codes for downloads
  started from the browser.
- **Logs** in `%LOCALAPPDATA%\Downly\logs\native-host.log` (operation names, error codes, timings — no tokens,
  cookies or local paths).

Not collected: browsing history, cookies, login credentials, page content other than the media URL being
inspected, or any personal identifiers. There is no remote transmission of any of the above.

## Data flow for an inspection / download

1. The content script detects a supported media URL locally (`shared/platforms.js`).
2. On opening the panel it asks the service worker to inspect that URL. The service worker validates the URL, then
   sends `inspect_media` to the native host over native messaging.
3. The host reads the loopback runtime file written by DOWNLY Desktop, calls
   `http://127.0.0.1:<port>/api/v1/media/engine/inspect` (bypassing any system proxy for loopback), sanitizes the
   response, and returns only media metadata/formats (no local paths).
4. Starting a download sends the engine-issued download token to the host; the host starts the existing DOWNLY
   job, polls its status on request, and on completion saves it through the engine's normal save endpoint.
5. Only whitelisted fields reach the page: title, creator, thumbnail URL, duration, platform, format
   id/label/extension/size, job status/progress/bytes/speed/ETA, saved filename and size. **Local filesystem
   paths are never returned to content pages.**

## Network boundary

- The native host only connects to the loopback address parsed from `%LOCALAPPDATA%\Downly\runtime.json`, which
  must be a strict `http://127.0.0.1:<port>` URL. Redirects from the engine are rejected.
- The extension itself makes no network requests. The browser's content script only loads the extension's own
  icon (web-accessible resource) and displays the thumbnail URL returned by the local engine.
- Media downloading and platform access are handled by the existing DOWNLY Desktop app, not the extension. The
  extension does not bypass logins, paywalls, DRM or access controls.

## Removing local data

- Removing the extension deletes its `chrome.storage.local` settings.
- Running `downly_native_installer.exe uninstall` (or uninstalling DOWNLY Desktop) removes the registry entries,
  manifests, `host-config.json` and `downloads.json`.
- Logs under `%LOCALAPPDATA%\Downly\logs` and downloaded media are left untouched by the uninstaller and can be
  deleted manually.
