/** Human-friendly byte size formatting (e.g. "12.4 MB"). */
export function formatBytes(bytes?: number | null): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes <= 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex += 1;
  }
  return `${value >= 100 || unitIndex === 0 ? Math.round(value) : value.toFixed(1)} ${units[unitIndex]}`;
}

/** Human-friendly transfer speed (e.g. "1.8 MB/s"). */
export function formatSpeed(bytesPerSecond?: number | null): string {
  const base = formatBytes(bytesPerSecond);
  return base ? `${base}/s` : "";
}

/** Human-friendly time remaining (e.g. "42s left" or "2m 5s left"). */
export function formatEta(seconds?: number | null): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "";
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))}s left`;
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = Math.round(seconds % 60);
  return `${minutes}m ${remainingSeconds}s left`;
}
