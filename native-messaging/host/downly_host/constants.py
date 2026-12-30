"""Constants shared by the DOWNLY native messaging host."""

from __future__ import annotations

APP_NAME = "DOWNLY"
HOST_NAME = "com.downly.engine"
PROTOCOL_VERSION = 1
HOST_VERSION = "1.0.0"

# Unpacked/developer-mode extension ID derived from the public "key" in
# browser-extension/manifest.json. Installers can add extra IDs (for example
# the Chrome Web Store item ID) with --extension-id.
DEFAULT_EXTENSION_ID = "ncfaaamibcedbhleblhggabcehlgjock"
FIREFOX_EXTENSION_ID = "downly@downly.app"

# Native messaging framing limits. Chrome rejects host-to-browser messages
# above 1 MB, so stay safely below that; incoming requests from the extension
# are tiny (an inspect URL or a signed token).
MAX_INCOMING_MESSAGE_BYTES = 128 * 1024
MAX_OUTGOING_MESSAGE_BYTES = 900 * 1024

# Parameter limits enforced by the strict request schema.
MAX_URL_LENGTH = 2048
MAX_TOKEN_LENGTH = 8192
MAX_FORMAT_LABEL_LENGTH = 80
MAX_FORMAT_LENGTH = 16
MAX_JOB_ID_LENGTH = 64
MAX_DOWNLOAD_HISTORY = 100
DEFAULT_DOWNLOAD_HISTORY = 30

# Backend job statuses.
ACTIVE_STATUSES = frozenset({"queued", "running", "paused"})
TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})

SUPPORTED_PLATFORMS = {
    "youtube": "YouTube",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "tiktok": "TikTok",
    "pinterest": "Pinterest",
}
SUPPORTED_MEDIA_EXTENSIONS = frozenset({"mp4", "mp3", "jpg", "jpeg", "png", "webp", "gif", "avif"})

# Windows registry keys (relative to HKCU) used by Chromium browsers to find
# native messaging manifests. Values are friendly browser IDs used by the CLI.
CHROMIUM_REGISTRY_PATHS = {
    "chrome": r"Software\Google\Chrome\NativeMessagingHosts",
    "chrome_for_testing": r"Software\Google\Chrome for Testing\NativeMessagingHosts",
    "chromium": r"Software\Chromium\NativeMessagingHosts",
    "edge": r"Software\Microsoft\Edge\NativeMessagingHosts",
    "brave": r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
    "vivaldi": r"Software\Vivaldi\NativeMessagingHosts",
}
FIREFOX_REGISTRY_PATH = r"Software\Mozilla\NativeMessagingHosts"

DEFAULT_REGISTER_BROWSERS = (
    "chrome",
    "chrome_for_testing",
    "chromium",
    "edge",
    "brave",
    "vivaldi",
    "firefox",
)

# Desktop startup wait when the browser triggers an on-demand launch.
DESKTOP_START_TIMEOUT_SECONDS = 40.0
HEALTH_CHECK_TIMEOUT_SECONDS = 2.0
HTTP_TIMEOUT_SECONDS = 12.0
# yt-dlp may spend ~75s on its fast YouTube client before falling back to
# the default clients, so a legitimately failing YouTube inspection can take
# close to three minutes. Keep the HTTP budget above that worst case.
INSPECT_TIMEOUT_SECONDS = 240.0
SAVE_TIMEOUT_SECONDS = 45.0
