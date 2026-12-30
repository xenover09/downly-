# Install, Update and Uninstall

Everything here is **per-user** and needs no administrator rights. The browser extension lives in the browser and
talks to the DOWNLY Desktop app on the same PC through a native messaging host registered under `HKCU`.

## Option A — DOWNLY Desktop installer (recommended)

1. Run `DOWNLY-Setup.exe` (a build that includes `native\downly_native_installer.exe` and
   `native\downly_native_host.exe`).
2. The installer copies DOWNLY to `%LOCALAPPDATA%\Programs\Downly` and runs:

   ```
   {app}\native\downly_native_installer.exe install ^
       --host-exe "{app}\native\downly_native_host.exe" ^
       --desktop-exe "{app}\DOWNLY.exe"
   ```

   This writes the native messaging manifests and registry values for **Chrome, Chrome for Testing, Chromium,
   Edge, Brave, Vivaldi and Firefox** for the current user. Browsers that are not installed are harmless to
   register; the keys are ignored until that browser is used.
3. Install the extension in your browser:
   - **From the Web Store zip:** extract `downly-extension-1.0.0.zip` or load the unpacked folder from
     `downly-extension-1.0.0-unpacked/` (see below).
   - **Developer / unpacked:** open `chrome://extensions` (or `edge://extensions`, `brave://extensions`), enable
     **Developer mode**, choose **Load unpacked**, and select `release\downly-extension-1.0.0-unpacked\` or the
     `browser-extension\` source folder. The extension ID must be `ncfaaamibcedbhleblhggabcehlgjock` (the
     `key` in `manifest.json` keeps it stable regardless of folder path).
4. Open a supported YouTube or Instagram media page. The purple **DOWNLY** floating button appears at the top-right
   when the local engine is ready. Clicking it opens the download panel.

If the extension was installed from the Chrome Web Store, its item ID differs from the unpacked ID. Add it once
with the installer CLI and re-register:

```powershell
& "$env:LOCALAPPDATA\Programs\Downly\native\downly_native_installer.exe" install `
  --host-exe "$env:LOCALAPPDATA\Programs\Downly\native\downly_native_host.exe" `
  --desktop-exe "$env:LOCALAPPDATA\Programs\Downly\DOWNLY.exe" `
  --extension-id <chrome-web-store-item-id>
```

Previously registered extension IDs are kept on every re-install/update, so you do not need to repeat this after
upgrades.

## Option B — portable build / manual registration

If you use the portable DOWNLY folder, run the bundled registrar once (adjust paths to your extracted folder):

```powershell
$native = (Resolve-Path .\native\downly_native_host.exe).Path
$desktop = (Resolve-Path .\DOWNLY.exe).Path
.\native\downly_native_installer.exe install --host-exe $native --desktop-exe $desktop
```

> `--desktop-exe` must be an absolute path to `DOWNLY.exe` (as shown above) so it is stored correctly in the
> per-user configuration; when omitted, the installer auto-detects the standard `%LOCALAPPDATA%\Programs\Downly`
> install location and the development `release\DOWNLY\DOWNLY.exe` checkout.

Useful options:

| Option | Meaning |
| --- | --- |
| `--browsers chrome,edge,firefox` | Limit registration to specific browsers (default: all supported). Values: `chrome`, `chrome_for_testing`, `chromium`, `edge`, `brave`, `vivaldi`, `firefox`, `all`. |
| `--extension-id ID` | Extra Chromium extension ID (repeatable), e.g. a Web Store item ID. |
| `--firefox-extension-id ID` | Firefox add-on ID (default `downly@downly.app`). |
| `status --json` | Show detected manifests, config, registry entries and whether host/desktop binaries exist. |
| `uninstall` | Remove all native messaging registrations and host metadata for the current user. |

## What gets created

| Path | Purpose |
| --- | --- |
| `%LOCALAPPDATA%\Downly\NativeMessaging\com.downly.engine.json` | Chromium-browser native messaging manifest (`allowed_origins` lists registered extension IDs). |
| `%LOCALAPPDATA%\Downly\NativeMessaging\com.downly.engine.firefox.json` | Firefox manifest (`allowed_extensions`). |
| `HKCU\Software\Google\Chrome\NativeMessagingHosts\com.downly.engine` | Chrome registration (and equivalent keys for Chrome for Testing, Chromium, Edge, Brave, Vivaldi, Firefox). |
| `%LOCALAPPDATA%\Downly\native-host\host-config.json` | Installer configuration (host/desktop exe paths, extension IDs). |
| `%LOCALAPPDATA%\Downly\native-host\downloads.json` | Host-side record of downloads started from the browser (no local file paths). |
| `%LOCALAPPDATA%\Downly\logs\native-host.log` | Host log. |

The host reads `%LOCALAPPDATA%\Downly\runtime.json` (written by DOWNLY Desktop) to find the local engine's
`http://127.0.0.1:<port>` address. If DOWNLY is installed but not running and **Start DOWNLY Desktop
automatically** is enabled in extension settings (default), the host starts `DOWNLY.exe` on demand.

## Update

- **DOWNLY Desktop:** run the newer `DOWNLY-Setup.exe`. Its `PrepareToInstall` step stops any running DOWNLY and
  native host processes, replaces the app files including `native\`, and re-runs the native installer with the
  new paths. Existing extension IDs are preserved. Finish by reloading the extension in the browser only if the
  extension itself was updated.
- **Browser extension:** in the Web Store, updates are automatic. For unpacked builds, replace the unpacked files
  (or extract the new `downly-extension-<version>.zip`) and click **Reload** on the browser's extensions page.
  The extension ID stays the same because it is derived from `manifest.json`'s `key`.

## Uninstall

- **Installed DOWNLY Desktop:** uninstall from **Settings → Apps → DOWNLY** (or the Start Menu uninstaller). The
  Inno Setup uninstaller stops `downly_native_host.exe`, runs `downly_native_installer.exe uninstall`, and removes
  `{app}\native`. Unregistering deletes every `NativeMessagingHosts\com.downly.engine` value for the current user,
  the generated manifests, `host-config.json` and `downloads.json`, and removes the metadata folders if empty.
  Logs and already-downloaded media are kept.
- **Manual / portable:** run

  ```powershell
  .\native\downly_native_installer.exe uninstall
  ```

- **Extension:** remove it from the browser's extensions page (`chrome://extensions` → Remove). This does not
  touch DOWNLY Desktop.

## Building the installable artifacts

```powershell
# 1. Frozen native host + installer (PyInstaller via backend\.venv)
powershell -ExecutionPolicy Bypass -File .\native-messaging\build_native.ps1

# 2. Chrome-ready extension zip + clean unpacked folder in release\
& .\backend\.venv\Scripts\python.exe .\browser-extension\tools\package_extension.py

# 3. Full desktop build (also copies the native helpers into release\DOWNLY\native\)
powershell -ExecutionPolicy Bypass -File .\build_windows_exe.ps1
```

`-OneFile` desktop builds skip the browser extension helpers; use the default one-directory build.
`packaging\downly.iss` expects `release\DOWNLY\native\downly_native_host.exe` and
`release\DOWNLY\native\downly_native_installer.exe` to be present.
