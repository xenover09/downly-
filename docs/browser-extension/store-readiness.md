# Chrome Web Store Readiness

The extension is packaged as a **Web Store-ready upload archive**, but it has **not** been submitted or published to
any store. This page lists what the package contains, what the store listing needs, and what is intentionally
outside the package.

## Package

Build the release archive and clean unpacked folder from the repository root:

```powershell
& .\backend\.venv\Scripts\python.exe .\browser-extension\tools\package_extension.py
```

Outputs in `release\`:

| Artifact | Purpose |
| --- | --- |
| `downly-extension-1.0.0.zip` | Upload archive for the Chrome Web Store Developer Dashboard (also installable as an unpacked build after extracting). |
| `downly-extension-1.0.0-unpacked\` | Clean unpacked build for `Load unpacked` and live tests. |

The packager refuses to build if the manifest is not MV3, if the `key` is missing, if the permission set is not
exactly `nativeMessaging`, `storage` and `activeTab`, if forbidden permissions/keys appear, if referenced files are
missing, or if HTML introduces inline `<script>` or remote `<script src>` content. Only the 17 production files are
included; tests, tools, docs and the native host source are not shipped in the extension archive. The zip is
deterministic (fixed timestamps and ordering) and has `manifest.json` at the archive root.

## Manifest and listing facts

| Field | Value |
| --- | --- |
| Name | `DOWNLY – Local Media Downloader` |
| Short name | `DOWNLY` |
| Version | `1.0.0` |
| Manifest | V3, minimum Chrome 102 |
| Extension ID (unpacked / self-hosted) | `ncfaaamibcedbhleblhggabcehlgjock` (public `key` in `manifest.json`) |
| Homepage | `https://github.com/xenover09/downly-` |
| Permissions | `nativeMessaging`, `storage`, `activeTab` |
| Host permissions | None. Content scripts run only on the allowlisted platform domains declared in `manifest.json`. |
| Remote code | None. All scripts are packaged; there is no `eval`, remote script, or remote API call. |

### Suggested single-purpose statement

> DOWNLY adds a floating button and download panel to supported public media pages and sends the selected media
> to the DOWNLY Desktop application installed on the same computer through a local native messaging host.

### Suggested permission justifications

- **nativeMessaging** — Sends inspection, download and job-status requests to the user's locally installed DOWNLY
  Desktop engine via `com.downly.engine`. No remote server is contacted by the extension.
- **storage** — Stores three local settings (floating button on/off, button position, auto-start desktop) using
  `chrome.storage.local`.
- **activeTab** — Lets the toolbar popup show whether the currently open tab is a supported media page and ask
  that tab to open the DOWNLY panel when the user clicks the popup.
- **Host access / content scripts** — Required only to place the DOWNLY button and panel on YouTube, Instagram,
  Facebook, TikTok and Pinterest pages. The content script only parses the current URL locally and never reads
  cookies, passwords or form data.

### Privacy practices questionnaire (suggested answers)

- Does the extension collect or transmit user data? **No.** No analytics, telemetry, ads, or remote requests. The
  media URL the user chooses to inspect is sent only to the local DOWNLY Desktop engine on `127.0.0.1` through
  the native host.
- Does it use remote code? **No.**
- Does it sell data to third parties? **No.**
- Does it use or transfer data for purposes unrelated to its single purpose? **No.**
- Data stored locally: three settings, short-lived in-memory caches, and host-side download metadata (no local
  file paths). See [Privacy and permissions](privacy.md).

### Store assets still needed before submitting

These are listing assets, not code blockers, and are not included in this repository:

- At least one screenshot (1280×800 or 640×400) showing the floating button and panel on a supported page.
- Small promo tile 440×280 (optional but recommended); marquee 1400×560 (optional).
- Store icon 128×128 is already included as `icons/icon-128.png`.
- Privacy policy URL — the repository docs can be hosted, or the text in [privacy.md](privacy.md) reused.
- Test instructions for reviewers: the extension requires DOWNLY Desktop for Windows installed on the same
  machine plus the native host registration from `DOWNLY-Setup.exe`. Without the desktop app the UI shows a
  "DOWNLY Desktop is not installed" message. Reviewers without the desktop app can still verify that no button
  appears on unsupported pages, that the popup/settings pages render, and that no network requests originate from
  the extension. Explain the native-host requirement clearly in the "Test instructions" field.

## Native host and store ID

The Web Store assigns its own item ID when the extension is published. Unpacked/self-hosted builds use the ID
derived from the manifest `key`. The native host allows both:

- Default registered IDs: `ncfaaamibcedbhleblhggabcehlgjock` (this build).
- Extra IDs can be added before or after store publication with
  `downly_native_installer.exe install --extension-id <store-item-id> ...`. The installer preserves
  previously registered IDs across updates and re-installs, so the already-installed host keeps working once the
  store ID is added.

## Out of scope / not done here

- No Chrome Web Store developer account, submission, review or publication was performed.
- No paid items, in-app purchases, analytics or remote configuration are implemented.
- The native host is a separate Windows installer component; it is not part of the Web Store archive.
