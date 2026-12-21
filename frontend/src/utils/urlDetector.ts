import type { PlatformName } from "../types/media";

export interface ClientUrlDetection {
  status: "empty" | "invalid" | "unsupported" | "detected";
  platform: PlatformName | null;
  hostname: string | null;
  normalizedUrl: string | null;
  reason?: string;
}

const YOUTUBE_HOSTS = new Set(["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"]);
const INSTAGRAM_HOSTS = new Set(["instagram.com", "www.instagram.com"]);
const PINTEREST_BASE_HOSTS = new Set(["pinterest.com", "www.pinterest.com", "pin.it"]);
const FACEBOOK_HOSTS = new Set(["facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch"]);
const TIKTOK_HOSTS = new Set(["tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"]);
const COUNTRY_PINTEREST_RE = /^[a-z]{2}\.pinterest\.com$/;
const IPV4_RE = /^\d{1,3}(\.\d{1,3}){3}$/;
const CONTROL_OR_SPACE_RE = /[\x00-\x1f\x7f\s]/;

export function detectPlatformFromInput(rawInput: string): ClientUrlDetection {
  const trimmed = rawInput.trim();
  if (!trimmed) {
    return { status: "empty", platform: null, hostname: null, normalizedUrl: null };
  }

  if (trimmed.length > 2048) {
    return {
      status: "invalid",
      platform: null,
      hostname: null,
      normalizedUrl: null,
      reason: "URL exceeds the 2,048 character limit.",
    };
  }

  if (CONTROL_OR_SPACE_RE.test(trimmed)) {
    return {
      status: "invalid",
      platform: null,
      hostname: null,
      normalizedUrl: null,
      reason: "URL cannot contain spaces or control characters.",
    };
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return {
      status: "invalid",
      platform: null,
      hostname: null,
      normalizedUrl: null,
      reason: "Enter a full URL starting with https:// or http://.",
    };
  }

  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return {
      status: "invalid",
      platform: null,
      hostname: null,
      normalizedUrl: null,
      reason: "Only http:// and https:// links are allowed.",
    };
  }

  if (parsed.username || parsed.password) {
    return {
      status: "invalid",
      platform: null,
      hostname: null,
      normalizedUrl: null,
      reason: "URLs containing embedded credentials are blocked for security.",
    };
  }

  const hostname = parsed.hostname.toLowerCase().replace(/\.$/, "");
  if (
    !hostname ||
    hostname === "localhost" ||
    hostname.endsWith(".localhost") ||
    hostname.endsWith(".local") ||
    hostname.endsWith(".internal") ||
    !hostname.includes(".") ||
    IPV4_RE.test(hostname) ||
    hostname.startsWith("[")
  ) {
    return {
      status: "invalid",
      platform: null,
      hostname: hostname || null,
      normalizedUrl: null,
      reason: "Local, private, or IP-literal hosts are not permitted.",
    };
  }

  if (parsed.port && parsed.port !== "80" && parsed.port !== "443") {
    return {
      status: "invalid",
      platform: null,
      hostname,
      normalizedUrl: null,
      reason: "Non-standard ports are not permitted.",
    };
  }

  if (YOUTUBE_HOSTS.has(hostname)) {
    return {
      status: "detected",
      platform: "youtube",
      hostname,
      normalizedUrl: parsed.toString(),
    };
  }

  if (INSTAGRAM_HOSTS.has(hostname)) {
    return {
      status: "detected",
      platform: "instagram",
      hostname,
      normalizedUrl: parsed.toString(),
    };
  }

  if (FACEBOOK_HOSTS.has(hostname)) {
    return {
      status: "detected",
      platform: "facebook",
      hostname,
      normalizedUrl: parsed.toString(),
    };
  }

  if (PINTEREST_BASE_HOSTS.has(hostname) || COUNTRY_PINTEREST_RE.test(hostname)) {
    return {
      status: "detected",
      platform: "pinterest",
      hostname,
      normalizedUrl: parsed.toString(),
    };
  }

  if (TIKTOK_HOSTS.has(hostname)) {
    return {
      status: "detected",
      platform: "tiktok",
      hostname,
      normalizedUrl: parsed.toString(),
    };
  }

  return {
    status: "unsupported",
    platform: null,
    hostname,
    normalizedUrl: parsed.toString(),
    reason: `'${hostname}' is not currently supported. Try YouTube, Instagram, Pinterest, Facebook, or TikTok.`,
  };
}
