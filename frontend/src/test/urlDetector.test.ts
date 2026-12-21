import { describe, expect, it } from "vitest";
import { detectPlatformFromInput } from "../utils/urlDetector";

describe("detectPlatformFromInput", () => {
  it("recognizes all supported YouTube, Instagram, Pinterest, Facebook, and TikTok domains", () => {
    expect(detectPlatformFromInput("https://youtube.com/watch?v=dQw4w9WgXcQ").platform).toBe("youtube");
    expect(detectPlatformFromInput("https://www.youtube.com/watch?v=dQw4w9WgXcQ").platform).toBe("youtube");
    expect(detectPlatformFromInput("https://m.youtube.com/watch?v=dQw4w9WgXcQ").platform).toBe("youtube");
    expect(detectPlatformFromInput("https://youtu.be/dQw4w9WgXcQ").platform).toBe("youtube");

    expect(detectPlatformFromInput("https://instagram.com/reel/abc123").platform).toBe("instagram");
    expect(detectPlatformFromInput("https://www.instagram.com/p/abc123/").platform).toBe("instagram");

    expect(detectPlatformFromInput("https://pinterest.com/pin/12345/").platform).toBe("pinterest");
    expect(detectPlatformFromInput("https://www.pinterest.com/pin/12345/").platform).toBe("pinterest");
    expect(detectPlatformFromInput("https://pin.it/abc123").platform).toBe("pinterest");

    expect(detectPlatformFromInput("https://www.facebook.com/watch/?v=123456789").platform).toBe("facebook");
    expect(detectPlatformFromInput("https://fb.watch/abc123/").platform).toBe("facebook");
    expect(detectPlatformFromInput("https://m.facebook.com/reel/123456789").platform).toBe("facebook");

    expect(detectPlatformFromInput("https://www.tiktok.com/@creator/video/7312345678901234567").platform).toBe("tiktok");
    expect(detectPlatformFromInput("https://m.tiktok.com/v/7312345678901234567.html").platform).toBe("tiktok");
    expect(detectPlatformFromInput("https://vm.tiktok.com/ZMabc123/").platform).toBe("tiktok");
    expect(detectPlatformFromInput("https://vt.tiktok.com/ZSabc123/").platform).toBe("tiktok");
  });

  it("flags empty, invalid, and SSRF-like URLs properly", () => {
    expect(detectPlatformFromInput("   ").status).toBe("empty");
    expect(detectPlatformFromInput("not-a-url").status).toBe("invalid");
    expect(detectPlatformFromInput("javascript:alert(1)").status).toBe("invalid");
    expect(detectPlatformFromInput("http://127.0.0.1/test").status).toBe("invalid");
    expect(detectPlatformFromInput("http://localhost:8000").status).toBe("invalid");
    expect(detectPlatformFromInput("https://user:pass@youtube.com/watch?v=1").status).toBe("invalid");
  });

  it("marks valid non-supported domains as unsupported", () => {
    const res = detectPlatformFromInput("https://vimeo.com/123456");
    expect(res.status).toBe("unsupported");
    expect(res.platform).toBeNull();
  });
});
