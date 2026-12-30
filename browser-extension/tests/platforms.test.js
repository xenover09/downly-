"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const Platforms = require("../shared/platforms.js");

function detect(url) {
  return Platforms.detectPageUrl(url);
}

test("YouTube watch URLs canonicalize and drop tracking params", () => {
  for (const url of [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&t=42s&feature=share&si=abc",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?t=10",
    "https://www.youtube.com/embed/dQw4w9WgXcQ?start=5",
    "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
    "https://www.youtube.com/live/dQw4w9WgXcQ?feature=shared",
  ]) {
    const page = detect(url);
    assert.equal(page.supported, true, url);
    assert.equal(page.platform, "youtube", url);
    assert.equal(page.id, "dQw4w9WgXcQ", url);
    assert.equal(page.inspectUrl, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", url);
    assert.ok(!page.inspectUrl.includes("nocookie"), url);
    assert.ok(!page.pageUrl.includes("#"), url);
  }
  assert.equal(detect("https://www.youtube.com/embed/dQw4w9WgXcQ").pageType, "embed");
  assert.equal(detect("https://www.youtube.com/live/dQw4w9WgXcQ").pageType, "live");
  assert.equal(detect("https://youtu.be/dQw4w9WgXcQ").pageType, "watch");
});

test("YouTube Shorts keep their shorts URL", () => {
  const page = detect("https://www.youtube.com/shorts/dQw4w9WgXcQ?feature=share");
  assert.equal(page.supported, true);
  assert.equal(page.pageType, "short");
  assert.equal(page.label, "YouTube Short");
  assert.equal(page.inspectUrl, "https://www.youtube.com/shorts/dQw4w9WgXcQ");
  assert.equal(detect("https://www.youtube.com/shorts/dQw4w9WgXcQ/").supported, true);
  assert.equal(detect("https://www.youtube.com/shorts/dQw4w9WgXcQ/extra").supported, false);
});

test("YouTube pages without a specific video are unsupported", () => {
  for (const url of [
    "https://www.youtube.com/",
    "https://www.youtube.com/results?search_query=downly",
    "https://www.youtube.com/@somechannel",
    "https://www.youtube.com/feed/subscriptions",
    "https://www.youtube.com/watch",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/embed/",
    "https://www.youtube.com/shorts/",
    "https://www.youtube.com/live/",
    "https://youtu.be/",
  ]) {
    const page = detect(url);
    assert.equal(page.supported, false, url);
    assert.equal(page.reason, "not_media_page", url);
    assert.ok(page.message.length > 0, url);
  }
});

test("Instagram Reels, posts and TV canonicalize", () => {
  const reel = detect("https://www.instagram.com/reel/CxYz12AbC/?igsh=tracking");
  assert.equal(reel.supported, true);
  assert.equal(reel.platform, "instagram");
  assert.equal(reel.pageType, "reel");
  assert.equal(reel.label, "Instagram Reel");
  assert.equal(reel.inspectUrl, "https://www.instagram.com/reel/CxYz12AbC/");

  const reels = detect("https://instagram.com/reels/CxYz12AbC/");
  assert.equal(reels.supported, true);
  assert.equal(reels.inspectUrl, "https://www.instagram.com/reel/CxYz12AbC/");

  const post = detect("https://www.instagram.com/p/CxYz12AbC/?utm_source=ig_web");
  assert.equal(post.supported, true);
  assert.equal(post.pageType, "post");
  assert.equal(post.label, "Instagram post");
  assert.equal(post.inspectUrl, "https://www.instagram.com/p/CxYz12AbC/");

  const userPost = detect("https://www.instagram.com/some.user/p/CxYz12AbC/");
  assert.equal(userPost.supported, true);
  assert.equal(userPost.inspectUrl, "https://www.instagram.com/p/CxYz12AbC/");

  const tv = detect("https://www.instagram.com/tv/CxYz12AbC/");
  assert.equal(tv.supported, true);
  assert.equal(tv.pageType, "tv");
  assert.equal(tv.inspectUrl, "https://www.instagram.com/tv/CxYz12AbC/");
});

test("Instagram profiles, explore and reserved segments are unsupported", () => {
  for (const url of [
    "https://www.instagram.com/",
    "https://www.instagram.com/some.user/",
    "https://www.instagram.com/explore/",
    "https://www.instagram.com/reel/",
    "https://www.instagram.com/reel/abc/",
    "https://www.instagram.com/reel/explore/",
    "https://www.instagram.com/p/audio/",
    "https://www.instagram.com/stories/some.user/12345/",
  ]) {
    const page = detect(url);
    assert.equal(page.supported, false, url);
    assert.equal(page.reason, "not_media_page", url);
  }
});

test("Facebook video URLs are best-effort supported", () => {
  const watch = detect("https://www.facebook.com/watch/?v=1234567890&ref=share");
  assert.equal(watch.supported, true);
  assert.equal(watch.platform, "facebook");
  assert.equal(watch.inspectUrl, "https://www.facebook.com/watch/?v=1234567890");

  const reel = detect("https://www.facebook.com/reel/1234567890/");
  assert.equal(reel.supported, true);
  assert.equal(reel.inspectUrl, "https://www.facebook.com/reel/1234567890/");

  const short = detect("https://fb.watch/AbCdEf123/");
  assert.equal(short.supported, true);
  assert.equal(short.inspectUrl, "https://fb.watch/AbCdEf123/");

  const share = detect("https://www.facebook.com/share/v/1AbCdEfGhI/");
  assert.equal(share.supported, true);
  assert.equal(share.inspectUrl, "https://www.facebook.com/share/v/1AbCdEfGhI/");

  const video = detect("https://www.facebook.com/somepage/videos/1234567890/");
  assert.equal(video.supported, true);
  assert.ok(video.inspectUrl.startsWith("https://www.facebook.com/"));

  const legacy = detect("https://www.facebook.com/video.php?v=1234567890");
  assert.equal(legacy.supported, true);
  assert.equal(legacy.inspectUrl, "https://www.facebook.com/video.php?v=1234567890");

  for (const url of [
    "https://www.facebook.com/",
    "https://www.facebook.com/somepage/",
    "https://www.facebook.com/watch/",
    "https://fb.watch/",
  ]) {
    assert.equal(detect(url).supported, false, url);
  }
});

test("TikTok video, photo and short links are best-effort supported", () => {
  const video = detect("https://www.tiktok.com/@creator/video/1234567890123456789?is_from_webapp=1");
  assert.equal(video.supported, true);
  assert.equal(video.platform, "tiktok");
  assert.equal(video.inspectUrl, "https://www.tiktok.com/@creator/video/1234567890123456789");

  const photo = detect("https://www.tiktok.com/@creator/photo/1234567890123456789");
  assert.equal(photo.supported, true);
  assert.equal(photo.pageType, "photo");

  const short = detect("https://vm.tiktok.com/ZMabcdef12/");
  assert.equal(short.supported, true);
  assert.equal(short.inspectUrl, "https://vm.tiktok.com/ZMabcdef12/");

  for (const url of ["https://www.tiktok.com/", "https://www.tiktok.com/@creator", "https://www.tiktok.com/@creator/video/123"]) {
    assert.equal(detect(url).supported, false, url);
  }
});

test("Pinterest pins and country subdomains are best-effort supported", () => {
  const pin = detect("https://www.pinterest.com/pin/123456789012345678/?utm_source=x");
  assert.equal(pin.supported, true);
  assert.equal(pin.platform, "pinterest");
  assert.equal(pin.inspectUrl, "https://www.pinterest.com/pin/123456789012345678/");

  const uk = detect("https://uk.pinterest.com/pin/123456789012345678/");
  assert.equal(uk.supported, true);
  assert.equal(uk.inspectUrl, "https://uk.pinterest.com/pin/123456789012345678/");

  assert.equal(Platforms.isPinterestHost("uk.pinterest.com"), true);
  assert.equal(Platforms.isPinterestHost("evilpinterest.com"), false);
  assert.equal(Platforms.isPinterestHost("pinterest.com.evil.com"), false);

  const short = detect("https://pin.it/AbCdEf123/");
  assert.equal(short.supported, true);
  assert.equal(short.inspectUrl, "https://pin.it/AbCdEf123/");

  for (const url of ["https://www.pinterest.com/", "https://www.pinterest.com/someuser/", "https://pin.it/"]) {
    assert.equal(detect(url).supported, false, url);
  }
});

test("direct media URLs are explicitly unsupported with a clear reason", () => {
  for (const url of [
    "https://example.com/video.mp4",
    "https://cdn.example.com/movie.webm?token=abc",
    "https://stream.example.com/live/master.m3u8",
    "https://dash.example.com/manifest.mpd",
    "https://files.example.com/song.mp3",
  ]) {
    const page = detect(url);
    assert.equal(page.supported, false, url);
    assert.equal(page.reason, "direct_media_unsupported", url);
    assert.match(page.message, /not supported/i, url);
  }
  assert.equal(Platforms.looksLikeDirectMediaUrl("https://example.com/a.mp4"), true);
  assert.equal(Platforms.looksLikeDirectMediaUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), false);
});

test("unsupported sites and invalid URLs are rejected", () => {
  const site = detect("https://example.com/page");
  assert.equal(site.supported, false);
  assert.equal(site.reason, "unsupported_site");

  const spoof = detect("https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ");
  assert.equal(spoof.supported, false);
  assert.equal(spoof.reason, "unsupported_site");

  for (const bad of ["", "   ", "not a url", null, undefined, 42]) {
    const page = detect(bad);
    assert.equal(page.supported, false);
    assert.equal(page.reason, "invalid_url");
  }
  for (const scheme of ["javascript:alert(1)", "file:///C:/video.mp4", "chrome://extensions", "data:text/html,hi"]) {
    const page = detect(scheme);
    assert.equal(page.supported, false, scheme);
    assert.equal(page.reason, "unsupported_scheme", scheme);
  }
});

test("platform display names cover known platforms", () => {
  assert.equal(Platforms.platformDisplayName("youtube"), "YouTube");
  assert.equal(Platforms.platformDisplayName("instagram"), "Instagram");
  assert.equal(Platforms.platformDisplayName("facebook"), "Facebook");
  assert.equal(Platforms.platformDisplayName("tiktok"), "TikTok");
  assert.equal(Platforms.platformDisplayName("pinterest"), "Pinterest");
  assert.equal(Platforms.platformDisplayName("unknown"), "Media");
});

test("isYouTubeEmbedUrl identifies embeds only", () => {
  assert.equal(Platforms.isYouTubeEmbedUrl("https://www.youtube.com/embed/dQw4w9WgXcQ"), true);
  assert.equal(Platforms.isYouTubeEmbedUrl("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"), true);
  assert.equal(Platforms.isYouTubeEmbedUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), false);
  assert.equal(Platforms.isYouTubeEmbedUrl("https://example.com/embed/dQw4w9WgXcQ"), false);
  assert.equal(Platforms.isYouTubeEmbedUrl("not a url"), false);
});
