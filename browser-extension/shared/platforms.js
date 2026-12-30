/* URL detection for DOWNLY's supported platforms.
 *
 * This mirrors the desktop engine's host allowlist so the floating button is
 * only offered on pages the local engine can actually inspect. We never claim
 * support for arbitrary sites, direct video files, HLS or DASH.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.DownlyPlatforms = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const PLATFORMS = Object.freeze({
    youtube: Object.freeze({ id: "youtube", displayName: "YouTube" }),
    instagram: Object.freeze({ id: "instagram", displayName: "Instagram" }),
    facebook: Object.freeze({ id: "facebook", displayName: "Facebook" }),
    tiktok: Object.freeze({ id: "tiktok", displayName: "TikTok" }),
    pinterest: Object.freeze({ id: "pinterest", displayName: "Pinterest" }),
  });

  const YOUTUBE_HOSTS = new Set([
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
  ]);
  const INSTAGRAM_HOSTS = new Set(["instagram.com", "www.instagram.com"]);
  const FACEBOOK_HOSTS = new Set([
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "web.facebook.com",
    "fb.watch",
  ]);
  const TIKTOK_HOSTS = new Set([
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
  ]);
  const PINTEREST_HOSTS = new Set(["pinterest.com", "www.pinterest.com", "pin.it"]);
  const PINTEREST_COUNTRY_RE = /^[a-z]{2}\.pinterest\.com$/;
  const YOUTUBE_ID_RE = /^[A-Za-z0-9_-]{6,20}$/;
  const INSTAGRAM_RESERVED_IDS = new Set(["audio", "explore", "saved", "liked", "direct"]);
  const DIRECT_MEDIA_RE = /\.(mp4|webm|m3u8|mpd|mov|mkv|m4v|mp3|m4a|aac|flac|wav)$/i;

  function platformDisplayName(platform) {
    return (PLATFORMS[platform] && PLATFORMS[platform].displayName) || "Media";
  }

  function isPinterestHost(hostname) {
    const host = String(hostname || "").toLowerCase().replace(/\.$/, "");
    return PINTEREST_HOSTS.has(host) || PINTEREST_COUNTRY_RE.test(host);
  }

  function unsupported(reason, message) {
    return { supported: false, reason, message: message || "" };
  }

  function cleanUrlString(url) {
    const copy = new URL(url.toString());
    copy.hash = "";
    return copy.toString();
  }

  function youtubeWatchUrl(id) {
    return `https://www.youtube.com/watch?v=${id}`;
  }

  function detectYouTube(url) {
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    const parts = url.pathname.split("/").filter(Boolean);
    const first = parts[0] || "";

    if (/^embed$/i.test(first)) {
      const id = parts[1] || "";
      if (!YOUTUBE_ID_RE.test(id)) return unsupported("not_media_page", "This YouTube embed has no valid video id.");
      return {
        supported: true,
        platform: "youtube",
        pageType: "embed",
        label: "YouTube embed",
        id,
        inspectUrl: youtubeWatchUrl(id),
        pageUrl: cleanUrlString(url),
      };
    }

    if (host === "youtu.be") {
      const id = first;
      if (!YOUTUBE_ID_RE.test(id)) return unsupported("not_media_page", "This YouTube link has no valid video id.");
      return {
        supported: true,
        platform: "youtube",
        pageType: "watch",
        label: "YouTube video",
        id,
        inspectUrl: youtubeWatchUrl(id),
        pageUrl: cleanUrlString(url),
      };
    }

    if (/^watch$/i.test(first)) {
      const id = url.searchParams.get("v") || "";
      if (!YOUTUBE_ID_RE.test(id)) return unsupported("not_media_page", "Open a specific YouTube video to download it.");
      return {
        supported: true,
        platform: "youtube",
        pageType: "watch",
        label: "YouTube video",
        id,
        inspectUrl: youtubeWatchUrl(id),
        pageUrl: cleanUrlString(url),
      };
    }

    if (/^shorts$/i.test(first)) {
      const id = parts[1] || "";
      if (!YOUTUBE_ID_RE.test(id) || parts.length > 2) {
        return unsupported("not_media_page", "Open a specific YouTube Short to download it.");
      }
      return {
        supported: true,
        platform: "youtube",
        pageType: "short",
        label: "YouTube Short",
        id,
        inspectUrl: `https://www.youtube.com/shorts/${id}`,
        pageUrl: cleanUrlString(url),
      };
    }

    if (/^live$/i.test(first)) {
      const id = parts[1] || "";
      if (!YOUTUBE_ID_RE.test(id)) return unsupported("not_media_page", "Open a specific YouTube video to download it.");
      return {
        supported: true,
        platform: "youtube",
        pageType: "live",
        label: "YouTube live video",
        id,
        inspectUrl: youtubeWatchUrl(id),
        pageUrl: cleanUrlString(url),
      };
    }

    return unsupported("not_media_page", "Open a YouTube video, Short or embed to download it.");
  }

  function detectInstagram(url) {
    const rawPath = url.pathname;
    const match = /^\/(?:([^/]+)\/)?(p|reel|reels|tv)\/([A-Za-z0-9_-]{5,32})\/?$/.exec(rawPath);
    if (!match) return unsupported("not_media_page", "Open an Instagram Reel or public post to download it.");
    const kind = match[2];
    const code = match[3];
    if (INSTAGRAM_RESERVED_IDS.has(code.toLowerCase())) {
      return unsupported("not_media_page", "Open an Instagram Reel or public post to download it.");
    }
    const normalizedKind = kind === "reels" ? "reel" : kind;
    const pageType = normalizedKind === "p" ? "post" : normalizedKind === "reel" ? "reel" : "tv";
    const label = pageType === "reel" ? "Instagram Reel" : pageType === "tv" ? "Instagram TV" : "Instagram post";
    return {
      supported: true,
      platform: "instagram",
      pageType,
      label,
      id: code,
      inspectUrl: `https://www.instagram.com/${normalizedKind}/${code}/`,
      pageUrl: cleanUrlString(url),
    };
  }

  function detectFacebook(url) {
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    const parts = url.pathname.split("/").filter(Boolean);
    if (host === "fb.watch") {
      const code = parts[0] || "";
      if (parts.length !== 1 || !/^[A-Za-z0-9_-]{4,64}$/.test(code)) {
        return unsupported("not_media_page", "Open a Facebook video to download it.");
      }
      return {
        supported: true,
        platform: "facebook",
        pageType: "short",
        label: "Facebook video",
        id: code,
        inspectUrl: `https://fb.watch/${code}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    const path = url.pathname.replace(/\/+$/, "") || "/";
    if (path === "/watch" || path === "/watch/") {
      const videoId = url.searchParams.get("v") || "";
      if (/^[A-Za-z0-9_-]{3,64}$/.test(videoId)) {
        return {
          supported: true,
          platform: "facebook",
          pageType: "watch",
          label: "Facebook video",
          id: videoId,
          inspectUrl: `https://www.facebook.com/watch/?v=${encodeURIComponent(videoId)}`,
          pageUrl: cleanUrlString(url),
        };
      }
      return unsupported("not_media_page", "Open a specific Facebook video to download it.");
    }
    const reel = /^\/reel\/([A-Za-z0-9_-]{3,64})\/?$/.exec(url.pathname);
    if (reel) {
      return {
        supported: true,
        platform: "facebook",
        pageType: "reel",
        label: "Facebook Reel",
        id: reel[1],
        inspectUrl: `https://www.facebook.com/reel/${reel[1]}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    const share = /^\/share\/(v|r)\/([A-Za-z0-9_-]{4,64})\/?$/.exec(url.pathname);
    if (share) {
      return {
        supported: true,
        platform: "facebook",
        pageType: "video",
        label: share[1] === "r" ? "Facebook Reel" : "Facebook video",
        id: share[2],
        inspectUrl: `https://www.facebook.com/share/${share[1]}/${share[2]}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    const videos = /^\/(?:[^/]+\/)?videos\/([^/]+)\/?$/.exec(url.pathname);
    if (videos) {
      return {
        supported: true,
        platform: "facebook",
        pageType: "video",
        label: "Facebook video",
        id: decodeURIComponent(videos[1]).slice(0, 64),
        inspectUrl: `https://www.facebook.com${url.pathname.replace(/\/+$/, "")}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    if (/^\/video\.php\/?$/.test(url.pathname)) {
      const videoId = url.searchParams.get("v") || "";
      if (/^[A-Za-z0-9_-]{3,64}$/.test(videoId)) {
        return {
          supported: true,
          platform: "facebook",
          pageType: "video",
          label: "Facebook video",
          id: videoId,
          inspectUrl: `https://www.facebook.com/video.php?v=${encodeURIComponent(videoId)}`,
          pageUrl: cleanUrlString(url),
        };
      }
    }
    return unsupported("not_media_page", "Open a Facebook video or Reel to download it.");
  }

  function detectTikTok(url) {
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    const parts = url.pathname.split("/").filter(Boolean);
    if (host === "vm.tiktok.com" || host === "vt.tiktok.com") {
      const code = parts[0] || "";
      if (parts.length !== 1 || !/^[A-Za-z0-9_-]{4,64}$/.test(code)) {
        return unsupported("not_media_page", "Open a TikTok video to download it.");
      }
      return {
        supported: true,
        platform: "tiktok",
        pageType: "short",
        label: "TikTok video",
        id: code,
        inspectUrl: `https://${host}/${code}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    const video = /^\/@([^/]+)\/(video|photo)\/(\d{5,25})\/?$/.exec(url.pathname);
    if (video) {
      const kind = video[2] === "photo" ? "photo" : "video";
      return {
        supported: true,
        platform: "tiktok",
        pageType: kind,
        label: kind === "photo" ? "TikTok photo post" : "TikTok video",
        id: video[3],
        inspectUrl: `https://www.tiktok.com/@${video[1]}/${kind}/${video[3]}`,
        pageUrl: cleanUrlString(url),
      };
    }
    const short = /^\/(v|t)\/([A-Za-z0-9_-]{4,64})\/?$/.exec(url.pathname);
    if (short) {
      return {
        supported: true,
        platform: "tiktok",
        pageType: "video",
        label: "TikTok video",
        id: short[2],
        inspectUrl: `https://www.tiktok.com/${short[1]}/${short[2]}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    return unsupported("not_media_page", "Open a TikTok video to download it.");
  }

  function detectPinterest(url) {
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    if (host === "pin.it") {
      const code = url.pathname.replace(/^\/+|\/+$/g, "");
      if (!/^[A-Za-z0-9_-]{3,32}$/.test(code)) {
        return unsupported("not_media_page", "Open a Pinterest Pin to download it.");
      }
      return {
        supported: true,
        platform: "pinterest",
        pageType: "short",
        label: "Pinterest Pin",
        id: code,
        inspectUrl: `https://pin.it/${code}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    const match = /^\/pin\/([A-Za-z0-9_-]{2,128})\/?$/.exec(url.pathname);
    if (match) {
      return {
        supported: true,
        platform: "pinterest",
        pageType: "pin",
        label: "Pinterest Pin",
        id: match[1],
        inspectUrl: `https://${host}/pin/${match[1]}/`,
        pageUrl: cleanUrlString(url),
      };
    }
    return unsupported("not_media_page", "Open a Pinterest Pin to download it.");
  }

  /**
   * Inspect a URL (normally location.href) and return either a supported page
   * descriptor or an unsupported result with a user-facing reason.
   */
  function detectPageUrl(rawUrl) {
    if (typeof rawUrl !== "string" || !rawUrl.trim()) {
      return unsupported("invalid_url", "This page has no usable address.");
    }
    let url;
    try {
      url = new URL(rawUrl);
    } catch (_error) {
      return unsupported("invalid_url", "This page address is not valid.");
    }
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return unsupported("unsupported_scheme", "DOWNLY only works on regular http(s) web pages.");
    }
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    if (YOUTUBE_HOSTS.has(host)) return detectYouTube(url);
    if (INSTAGRAM_HOSTS.has(host)) return detectInstagram(url);
    if (FACEBOOK_HOSTS.has(host)) return detectFacebook(url);
    if (TIKTOK_HOSTS.has(host)) return detectTikTok(url);
    if (isPinterestHost(host)) return detectPinterest(url);
    if (DIRECT_MEDIA_RE.test(url.pathname)) {
      return unsupported(
        "direct_media_unsupported",
        "Direct video or audio file links (MP4, WebM, HLS, DASH and similar) are not supported by this extension. Use a supported YouTube, Instagram, Facebook, TikTok or Pinterest page."
      );
    }
    return unsupported(
      "unsupported_site",
      "DOWNLY works on YouTube, Instagram, Facebook, TikTok and Pinterest media pages. This site is not supported."
    );
  }

  /** Only top-level supported pages get the floating button; embeds work too. */
  function isYouTubeEmbedUrl(rawUrl) {
    try {
      const url = new URL(rawUrl);
      const host = url.hostname.toLowerCase().replace(/\.$/, "");
      return YOUTUBE_HOSTS.has(host) && /^\/embed\/[^/]+/.test(url.pathname);
    } catch (_error) {
      return false;
    }
  }

  return {
    PLATFORMS,
    detectPageUrl,
    platformDisplayName,
    isPinterestHost,
    isYouTubeEmbedUrl,
    looksLikeDirectMediaUrl(rawUrl) {
      try {
        const url = new URL(rawUrl);
        const host = url.hostname.toLowerCase().replace(/\.$/, "");
        return !(
          YOUTUBE_HOSTS.has(host) ||
          INSTAGRAM_HOSTS.has(host) ||
          FACEBOOK_HOSTS.has(host) ||
          TIKTOK_HOSTS.has(host) ||
          isPinterestHost(host)
        ) && DIRECT_MEDIA_RE.test(url.pathname);
      } catch (_error) {
        return false;
      }
    },
  };
});
