import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { DownloaderWorkspace } from "../components/DownloaderWorkspace";
import { AppShell } from "../App";

const pinterestPreview = {
  platform: "pinterest",
  platform_display_name: "Pinterest",
  original_url: "https://pin.it/abc123",
  canonical_url: "https://www.pinterest.com/pin/12345/",
  media_id: "12345",
  title: "Minimal SaaS Card Grid",
  creator_name: "Design Lab",
  thumbnail_url: "https://i.pinimg.com/originals/test.jpg",
  thumbnail_download_token: "thumb-pin-token",
  media_type: "image",
  formats: [],
  download_capability: "unavailable",
  limitation_reason: "Public Pin image previews are shown where Pinterest exposes them.",
  authorized_alternative_label: "Open on Pinterest",
  authorized_alternative_url: "https://www.pinterest.com/pin/12345/",
  metadata_source: "Pinterest Official oEmbed",
};

const youtubePreviewWithThumbFormat = {
  platform: "youtube",
  platform_display_name: "YouTube",
  original_url: "https://youtu.be/dQw4w9WgXcQ",
  canonical_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  media_id: "dQw4w9WgXcQ",
  title: "Rick Astley - Never Gonna Give You Up",
  creator_name: "Rick Astley",
  creator_url: "https://www.youtube.com/@RickAstleyYT",
  thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
  thumbnail_download_token: "thumb-fallback-token",
  embed_url: "https://www.youtube.com/embed/dQw4w9WgXcQ",
  duration_seconds: 213,
  duration_formatted: "3:33",
  media_type: "video",
  formats: [
    {
      id: "yt-thumb-jpg",
      label: "JPG — Official Video Thumbnail",
      format: "jpg",
      quality: "Official Preview",
      mime_type: "image/jpeg",
      downloadable: true,
      download_token: "preview-thumb-token",
      source_note: "Permitted public thumbnail image from YouTube's CDN.",
    },
  ],
  download_capability: "partial",
  limitation_reason: "Basic preview only on this endpoint.",
  authorized_alternative_label: "Watch on YouTube",
  authorized_alternative_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  metadata_source: "YouTube oEmbed",
};

const engineInspect = {
  platform: "youtube",
  platform_display_name: "YouTube",
  original_url: "https://youtu.be/dQw4w9WgXcQ",
  canonical_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  media_id: "dQw4w9WgXcQ",
  title: "Rick Astley - Never Gonna Give You Up (Official Video)",
  creator_name: "Rick Astley",
  creator_url: "https://www.youtube.com/@RickAstleyYT",
  thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
  thumbnail_download_token: "thumb-preview-token",
  duration_seconds: 213,
  duration_formatted: "3:33",
  media_type: "video",
  formats: [
    {
      id: "best",
      label: "Best quality — MP4",
      format: "mp4",
      quality: "Best",
      mime_type: "video/mp4",
      file_size_bytes: 5_000_000,
      downloadable: true,
      download_token: "tok-best",
      source_note: "Best available merged video + audio.",
    },
    {
      id: "height_720",
      label: "720p — MP4",
      format: "mp4",
      quality: "720p",
      mime_type: "video/mp4",
      file_size_bytes: 2_000_000,
      downloadable: true,
      download_token: "tok-720",
      source_note: "Progressive video stream.",
    },
    {
      id: "audio_mp3",
      label: "Audio — MP3",
      format: "mp3",
      quality: "192 kbps",
      mime_type: "audio/mpeg",
      file_size_bytes: 500_000,
      downloadable: true,
      download_token: "tok-mp3",
      source_note: "Requires FFmpeg.",
    },
  ],
  download_capability: "available",
  limitation_reason: "Merged qualities need FFmpeg on the server.",
  authorized_alternative_label: "Watch on YouTube",
  authorized_alternative_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  metadata_source: "yt-dlp Extraction Engine",
};

const baseJob = {
  job_id: "job-1",
  filename: "Rick Astley - Never Gonna Give You Up.mp4",
  mime_type: "video/mp4",
  file_size_bytes: 4,
  created_at: 1,
  updated_at: 1,
  expires_at: 999999999,
  download_url: "/api/v1/media/engine/jobs/job-1/file",
};

const runningJob = {
  ...baseJob,
  status: "running",
  stage: "downloading",
  progress: 35,
  status_text: "Downloading video…",
  downloaded_bytes: 2,
  total_bytes: 4,
  speed_bytes_per_sec: 1024,
  eta_seconds: 2,
};

const completedJob = {
  ...baseJob,
  status: "completed",
  stage: "completed",
  progress: 100,
  status_text: "Download ready.",
  downloaded_bytes: 4,
  total_bytes: 4,
};

const failedJob = {
  ...baseJob,
  status: "failed",
  stage: "failed",
  progress: 0,
  status_text: "Download failed.",
  error: {
    code: "extractor_error",
    message: "Extractor failed to download this media.",
    detail: "The source CDN rejected the request.",
  },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function fileResponse(): Response {
  return new Response(new Uint8Array([1, 2, 3, 4]), {
    status: 200,
    headers: {
      "Content-Type": "video/mp4",
      "Content-Length": "4",
      "Content-Disposition": 'attachment; filename="rick-astley.mp4"',
    },
  });
}

function mockFileSave() {
  const clickedDownloads: string[] = [];
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    value: vi.fn(() => "blob:downly-test-url"),
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    value: vi.fn(),
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement
  ) {
    clickedDownloads.push(this.download);
  });
  return clickedDownloads;
}

describe("DownloaderWorkspace", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("shows invalid error when submitting empty input", async () => {
    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.click(screen.getByRole("button", { name: /get media/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /please paste a youtube, instagram, pinterest, facebook, or tiktok url/i
    );
  });

  it("shows unsupported error for non-supported domains without calling backend", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    const input = screen.getByLabelText(/media url/i);
    await user.type(input, "https://vimeo.com/1234567");
    await user.click(screen.getByRole("button", { name: /get media/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/not currently supported/i);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("inspects with the engine, selects a format, downloads the job file, and cleans up", async () => {
    const clickedDownloads = mockFileSave();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/v1/media/engine/inspect")) {
          return jsonResponse(engineInspect);
        }
        if (url.endsWith("/api/v1/media/engine/jobs") && method === "POST") {
          return jsonResponse(runningJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1") && method === "GET") {
          return jsonResponse(completedJob);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/file") && method === "GET") {
          return fileResponse();
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    expect(screen.getByText(/detected: youtube/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /get media/i }));

    expect(
      await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)")
    ).toBeInTheDocument();

    const formatSelect = screen.getByLabelText(/download format/i) as HTMLSelectElement;
    expect(formatSelect.value).toBe("best");
    expect(screen.getByRole("button", { name: /^download$/i })).toBeEnabled();

    await user.selectOptions(formatSelect, "height_720");
    expect(formatSelect.value).toBe("height_720");
    await user.click(screen.getByRole("button", { name: /^download$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Saved rick-astley\.mp4 to your device\./)).toBeInTheDocument();
    });
    expect(clickedDownloads).toEqual(["rick-astley.mp4"]);

    const createCall = fetchSpy.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/api/v1/media/engine/jobs") &&
        (init?.method || "GET").toUpperCase() === "POST"
    );
    expect(createCall).toBeTruthy();
    expect(JSON.parse(String(createCall?.[1]?.body))).toEqual({ token: "tok-720" });
    expect(
      fetchSpy.mock.calls.some(([input]) =>
        String(input).endsWith("/api/v1/media/engine/jobs/job-1/file")
      )
    ).toBe(true);
  });

  it("saves a completed desktop download into the local Recent Downloads library", async () => {
    const clickedDownloads = mockFileSave();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/v1/media/engine/inspect")) return jsonResponse(engineInspect);
        if (url.endsWith("/api/v1/media/engine/jobs") && method === "POST") {
          return jsonResponse(runningJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1") && method === "GET") {
          return jsonResponse(completedJob);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/save") && method === "POST") {
          return jsonResponse({
            id: "lib-1",
            filename: "Rick Astley - Saved.mp4",
            title: "Rick Astley - Never Gonna Give You Up (Official Video)",
            platform: "youtube",
            mime_type: "video/mp4",
            size_bytes: 4,
            saved_at: 1700000000,
            path: "C:\\Users\\Test\\Downloads\\DOWNLY\\Rick Astley - Saved.mp4",
          });
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));
    await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)");
    await user.click(screen.getByRole("button", { name: /^download$/i }));

    await waitFor(() => {
      expect(
        screen.getAllByText(/Saved Rick Astley - Saved\.mp4 to Recent Downloads\./).length
      ).toBeGreaterThan(0);
    });
    // Desktop save used the local library; no browser blob save or file stream was needed.
    expect(clickedDownloads).toEqual([]);
    const saveCall = fetchSpy.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/api/v1/media/engine/jobs/job-1/save") &&
        (init?.method || "GET").toUpperCase() === "POST"
    );
    expect(saveCall).toBeTruthy();
    expect(JSON.parse(String(saveCall?.[1]?.body))).toEqual({
      title: "Rick Astley - Never Gonna Give You Up (Official Video)",
      platform: "youtube",
    });
    expect(
      fetchSpy.mock.calls.some(([input]) => String(input).endsWith("/jobs/job-1/file"))
    ).toBe(false);
  });

  it("downloads the thumbnail image from below the thumbnail preview", async () => {
    const clickedDownloads = mockFileSave();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/v1/media/engine/inspect")) {
          return jsonResponse(engineInspect);
        }
        if (url.includes("/api/v1/media/download?token=thumb-preview-token") && method === "GET") {
          return new Response(new Uint8Array([0xff, 0xd8, 0xff]), {
            status: 200,
            headers: {
              "Content-Type": "image/jpeg",
              "Content-Length": "3",
              "Content-Disposition": 'attachment; filename="Rick_Astley_thumbnail.jpg"',
            },
          });
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));
    await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)");

    const thumbButton = screen.getByRole("button", { name: /download thumbnail/i });
    expect(thumbButton).toBeEnabled();
    await user.click(thumbButton);

    expect(
      await screen.findByText(/Saved Rick_Astley_thumbnail\.jpg to your device\./)
    ).toBeInTheDocument();
    expect(clickedDownloads).toEqual(["Rick_Astley_thumbnail.jpg"]);
    expect(
      fetchSpy.mock.calls.some(([input]) =>
        String(input).includes("/api/v1/media/download?token=thumb-preview-token")
      )
    ).toBe(true);
  });

  it("shows an error and keeps the thumbnail option usable when the thumbnail download fails", async () => {
    const clickedDownloads = mockFileSave();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/v1/media/engine/inspect")) {
          return jsonResponse(engineInspect);
        }
        if (url.includes("/api/v1/media/download?token=thumb-preview-token") && method === "GET") {
          return jsonResponse(
            {
              code: "upstream_error",
              message: "The upstream media CDN declined the download request.",
              detail: "CDN returned HTTP 503.",
            },
            502
          );
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));
    await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)");

    await user.click(await screen.findByRole("button", { name: /download thumbnail/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /the upstream media cdn declined the download request/i
    );
    expect(screen.getByRole("button", { name: /download thumbnail/i })).toBeEnabled();
    expect(clickedDownloads).toEqual([]);
    expect(
      fetchSpy.mock.calls.some(([input]) =>
        String(input).includes("/api/v1/media/download?token=thumb-preview-token")
      )
    ).toBe(true);
  });

  it("retries a failed download job and shows diagnostics", async () => {
    mockFileSave();
    let pollCount = 0;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/v1/media/engine/inspect")) return jsonResponse(engineInspect);
        if (url.endsWith("/api/v1/media/engine/jobs") && method === "POST") {
          return jsonResponse(runningJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/retry") && method === "POST") {
          return jsonResponse(runningJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1") && method === "GET") {
          pollCount += 1;
          return jsonResponse(pollCount === 1 ? failedJob : completedJob);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/file") && method === "GET") {
          return fileResponse();
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));
    await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)");

    await user.click(screen.getByRole("button", { name: /^download$/i }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Extractor failed to download this media\./i);
    expect(alert).toHaveTextContent(/source CDN rejected the request/i);

    await user.click(screen.getByRole("button", { name: /^retry$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Saved rick-astley\.mp4 to your device\./)).toBeInTheDocument();
    });
    expect(
      fetchSpy.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith("/api/v1/media/engine/jobs/job-1/retry") &&
          (init?.method || "GET").toUpperCase() === "POST"
      )
    ).toBe(true);
  });

  it("pauses and resumes an active download job and completes it", async () => {
    const pausedJob = {
      ...baseJob,
      status: "paused",
      stage: "paused",
      progress: 35,
      status_text: "Download paused.",
      downloaded_bytes: 2,
      total_bytes: 4,
      download_url: null,
    };
    let phase: "running" | "paused" | "completed" = "running";
    const calls: Array<{ url: string; method: string }> = [];
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        calls.push({ url, method });
        if (url.endsWith("/api/v1/media/engine/inspect")) return jsonResponse(engineInspect);
        if (url.endsWith("/api/v1/media/engine/jobs") && method === "POST") {
          return jsonResponse(runningJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/pause") && method === "POST") {
          phase = "paused";
          return jsonResponse(pausedJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/resume") && method === "POST") {
          phase = "completed";
          return jsonResponse(
            { ...runningJob, status: "queued", stage: "queued", status_text: "Resuming download…" },
            202
          );
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1") && method === "GET") {
          if (phase === "paused") return jsonResponse(pausedJob);
          if (phase === "completed") return jsonResponse(completedJob);
          return jsonResponse(runningJob);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/save") && method === "POST") {
          return jsonResponse({
            id: "lib-1",
            filename: "Rick Astley - Resumed.mp4",
            title: "Rick Astley - Never Gonna Give You Up (Official Video)",
            platform: "youtube",
            mime_type: "video/mp4",
            size_bytes: 4,
            saved_at: 1700000000,
            path: "C:\\Users\\Test\\Downloads\\DOWNLY\\Rick Astley - Resumed.mp4",
          });
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));
    await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)");
    await user.click(screen.getByRole("button", { name: /^download$/i }));

    const pauseButton = await screen.findByRole("button", { name: /^pause$/i });
    await user.click(pauseButton);

    const resumeButton = await screen.findByRole("button", { name: /^resume$/i });
    expect(resumeButton).toBeEnabled();
    expect(screen.getByText("Download paused.")).toBeInTheDocument();
    expect(screen.getByText(/partial data is kept safe/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^pause$/i })).not.toBeInTheDocument();
    expect(
      fetchSpy.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith("/api/v1/media/engine/jobs/job-1/pause") &&
          (init?.method || "GET").toUpperCase() === "POST"
      )
    ).toBe(true);

    await user.click(resumeButton);

    await waitFor(
      () => {
        expect(
          screen.getAllByText(/Saved Rick Astley - Resumed\.mp4 to Recent Downloads\./).length
        ).toBeGreaterThan(0);
      },
      { timeout: 3000 }
    );
    expect(
      calls.some(
        (call) => call.method === "POST" && call.url.endsWith("/api/v1/media/engine/jobs/job-1/resume")
      )
    ).toBe(true);
  });

  it("cancels an active download job", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        const method = (init?.method || "GET").toUpperCase();
        if (url.endsWith("/api/v1/media/engine/inspect")) return jsonResponse(engineInspect);
        if (url.endsWith("/api/v1/media/engine/jobs") && method === "POST") {
          return jsonResponse(runningJob, 202);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1") && method === "DELETE") {
          return jsonResponse({ ...runningJob, status: "cancelled", progress: 0 });
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1") && method === "GET") {
          return jsonResponse(runningJob);
        }
        if (url.endsWith("/api/v1/media/engine/jobs/job-1/file")) {
          return fileResponse();
        }
        throw new Error(`Unexpected fetch: ${method} ${url}`);
      });

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));
    await screen.findByText("Rick Astley - Never Gonna Give You Up (Official Video)");

    await user.click(screen.getByRole("button", { name: /^download$/i }));
    const cancelButton = await screen.findByRole("button", { name: /^cancel$/i });
    await user.click(cancelButton);

    await waitFor(() => {
      expect(screen.getByText(/Download cancelled/i)).toBeInTheDocument();
    });
    expect(
      fetchSpy.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith("/api/v1/media/engine/jobs/job-1") &&
          (init?.method || "GET").toUpperCase() === "DELETE"
      )
    ).toBe(true);
    expect(screen.getByRole("button", { name: /^download$/i })).toBeEnabled();
  });

  it("falls back to public preview metadata when engine routes are disabled", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({ code: "not_found", message: "Not found." }, 404)
      )
      .mockResolvedValueOnce(jsonResponse(youtubePreviewWithThumbFormat));

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));

    expect(
      await screen.findByText("Rick Astley - Never Gonna Give You Up")
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^download$/i })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/download format/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /download thumbnail/i })).toBeEnabled();
    expect(screen.getByText(/Direct downloads are not available for this link right now/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /watch on youtube|open original|original media/i })
    ).not.toBeInTheDocument();

    const calledUrls = fetchSpy.mock.calls.map(([input]) => String(input));
    expect(calledUrls[0]).toContain("/api/v1/media/engine/inspect");
    expect(calledUrls[1]).toContain("/api/v1/media/inspect");
    expect(calledUrls[1]).not.toContain("/engine/");
  });

  it("renders public preview fallback for Pinterest without download controls", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({ code: "not_found", message: "Not found." }, 404)
      )
      .mockResolvedValueOnce(jsonResponse(pinterestPreview));

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://pin.it/abc123");
    expect(screen.getByText(/detected: pinterest/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /get media/i }));

    expect(await screen.findByText("Minimal SaaS Card Grid")).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /open on pinterest|open original|original media/i })
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /download thumbnail/i })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /^download$/i })).not.toBeInTheDocument();
  });

  it("detects TikTok and renders preview with thumbnail download only", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({ code: "not_found", message: "Not found." }, 404)
      )
      .mockResolvedValueOnce(
        jsonResponse({
          platform: "tiktok",
          platform_display_name: "TikTok",
          original_url: "https://vm.tiktok.com/ZMabc123/",
          canonical_url: "https://www.tiktok.com/@creator/video/7312345678901234567",
          media_id: "7312345678901234567",
          title: "Public TikTok Test Post",
          creator_name: "Creator Studio",
          creator_url: "https://www.tiktok.com/@creator",
          thumbnail_url: "https://p16-sign-va.tiktokcdn.com/tos-maliva-p-0068/thumb.jpeg",
          thumbnail_download_token: "thumb-tiktok-token",
          media_type: "video",
          formats: [],
          download_capability: "unavailable",
          limitation_reason: "Private, login-gated, or region-restricted posts are unavailable.",
          authorized_alternative_label: "Open on TikTok",
          authorized_alternative_url: "https://www.tiktok.com/@creator/video/7312345678901234567",
          metadata_source: "TikTok Official oEmbed API",
        })
      );

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://vm.tiktok.com/ZMabc123/");
    expect(screen.getByText(/detected: tiktok/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /tiktok/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /get media/i }));

    expect(await screen.findByText("Public TikTok Test Post")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /download thumbnail/i })).toBeEnabled();
    expect(
      screen.queryByRole("link", { name: /open on tiktok|open original|original media/i })
    ).not.toBeInTheDocument();
  });

  it("handles unavailable previews honestly without download controls", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({
        platform: "instagram",
        platform_display_name: "Instagram",
        original_url: "https://www.instagram.com/reel/C12345/",
        canonical_url: "https://www.instagram.com/reel/C12345/",
        media_id: "C12345",
        title: "Instagram Reel (C12345)",
        media_type: "video",
        formats: [],
        download_capability: "unavailable",
        limitation_reason:
          "Instagram's official Graph API provides authorized preview metadata only.",
        authorized_alternative_label: "Open on Instagram",
        authorized_alternative_url: "https://www.instagram.com/reel/C12345/",
        metadata_source: "URL Validation",
      })
    );

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://www.instagram.com/reel/C12345/");
    await user.click(screen.getByRole("button", { name: /get media/i }));

    expect(await screen.findByText("Instagram Reel (C12345)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^download$/i })).not.toBeInTheDocument();
    expect(screen.getByText(/authorized preview metadata only/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /open on instagram|open original|original media/i })
    ).not.toBeInTheDocument();
  });

  it("handles network failures gracefully", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("Failed to fetch"));

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/unable to reach the downly server/i);
    });
  });

  it("shows a clear diagnostic when the backend is not connected", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response("<!doctype html><html><body>Not Found</body></html>", {
        status: 404,
        headers: { "Content-Type": "text/html; charset=utf-8" },
      })
    );

    const user = userEvent.setup();
    render(<DownloaderWorkspace />);

    await user.type(screen.getByLabelText(/media url/i), "https://youtu.be/dQw4w9WgXcQ");
    await user.click(screen.getByRole("button", { name: /get media/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/downly server is not connected/i);
    });
    expect(screen.getByRole("alert")).toHaveTextContent(/vite_api_base_url/i);
  });

  it("renders one full-width top bar with the pill navbar, a floating bottom-left Settings button, and no sidebar", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppShell />
      </MemoryRouter>
    );

    expect(
      screen.getByRole("heading", { name: /download your favorite media/i })
    ).toBeInTheDocument();

    // There is no left sidebar column anymore; everything lives in the single top strip.
    expect(document.querySelector("aside")).toBeNull();
    expect(screen.queryByRole("navigation", { name: /^sidebar$/i })).not.toBeInTheDocument();

    const topBar = screen.getByRole("banner");

    // Brand + current page title + the original pill navbar.
    const brandLink = within(topBar).getByRole("link", { name: /downly home/i });
    expect(brandLink).toHaveAttribute("href", "/");
    expect(within(topBar).getByText(/desktop studio/i)).toBeInTheDocument();

    const primaryNav = within(topBar).getByRole("navigation", { name: /primary navigation/i });
    const navLinks = within(primaryNav)
      .getAllByRole("link")
      .map((link) => link.textContent?.trim());
    expect(navLinks).toEqual(["Home", "Recent Downloads", "Supported Platforms"]);
    expect(within(primaryNav).getByRole("link", { name: /^home$/i })).toHaveAttribute("href", "/");
    expect(within(primaryNav).getByRole("link", { name: /recent downloads/i })).toHaveAttribute(
      "href",
      "/recent"
    );
    expect(within(primaryNav).getByRole("link", { name: /supported platforms/i })).toHaveAttribute(
      "href",
      "/platforms"
    );
    expect(within(primaryNav).queryByRole("link", { name: /how it works/i })).not.toBeInTheDocument();
    expect(within(primaryNav).queryByRole("link", { name: /faq/i })).not.toBeInTheDocument();
    expect(within(primaryNav).queryByRole("link", { name: /settings/i })).not.toBeInTheDocument();

    // Settings moved out of the top bar to a floating bottom-left button; About stays.
    const aboutLink = within(topBar).getByRole("link", { name: /^about$/i });
    expect(aboutLink).toHaveAttribute("href", "/about");
    expect(aboutLink.className).toContain("rounded-full");
    expect(aboutLink.className).toContain("text-xs");
    expect(within(topBar).queryByRole("link", { name: /^settings$/i })).not.toBeInTheDocument();
    expect(within(topBar).getAllByRole("link")).toHaveLength(5);
    expect(within(topBar).queryByRole("link", { name: /how it works|faq/i })).not.toBeInTheDocument();

    const settingsLink = screen.getByRole("link", { name: /^settings$/i });
    expect(settingsLink).toHaveAttribute("href", "/settings");
    expect(settingsLink.className).toContain("rounded-full");
    expect(settingsLink.className).toContain("bottom-3");
    expect(settingsLink.className).toContain("left-3");
    expect(within(topBar).queryByRole("link", { name: /^settings$/i })).not.toBeInTheDocument();

    // The old web-style footer strip is intentionally removed from the desktop UI.
    expect(screen.queryByRole("contentinfo")).not.toBeInTheDocument();
    expect(screen.queryByText(/privacy-first learning project/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^No sign-up$/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Zero tracking/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Built for learning and respectful downloads/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^contact$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /privacy policy/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /copyright \/ takedown/i })).not.toBeInTheDocument();

    // Home is the main downloader page and does not show the library card anymore.
    // Hero, URL card, and platform pills sit directly on the app-wide particle
    // backdrop with no card fill and no border outline around them.
    const heroPanel = screen.getByTestId("home-hero-panel");
    expect(heroPanel.className).not.toMatch(/(^|\s)border(\b|-)/);
    expect(heroPanel.className).not.toMatch(/\bbg-\S+/);
    expect(heroPanel.className).not.toContain("rounded-");
    expect(heroPanel.className).not.toContain("backdrop-blur");
    expect(
      within(heroPanel).getByRole("heading", { name: /download your favorite media/i })
    ).toBeInTheDocument();
    expect(within(heroPanel).getByRole("textbox", { name: /media url/i })).toBeInTheDocument();
    expect(within(heroPanel).getByRole("button", { name: /get media/i })).toBeInTheDocument();
    for (const platform of ["YouTube", "Instagram", "Pinterest", "Facebook", "TikTok"]) {
      expect(within(heroPanel).getByRole("button", { name: platform })).toBeInTheDocument();
    }
    expect(screen.queryByText(/How it works/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Saves to your PC/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /local library/i })).not.toBeInTheDocument();

    // Theme switching and Local Library live inside Settings, which has a Back button.
    expect(
      screen.queryByRole("button", { name: /switch to (light|dark) mode/i })
    ).not.toBeInTheDocument();
    await user.click(settingsLink);
    expect(await screen.findByRole("heading", { name: /^settings$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /local library/i })).toBeInTheDocument();
    const lightButton = await screen.findByRole("button", { name: /^light/i });
    await user.click(lightButton);
    expect(document.documentElement.classList.contains("light")).toBe(true);

    // Back returns to the previous page (Home).
    await user.click(screen.getByRole("button", { name: /^back$/i }));
    expect(
      await screen.findByRole("heading", { name: /download your favorite media/i })
    ).toBeInTheDocument();
    expect(screen.getByTestId("home-hero-panel")).toBeInTheDocument();
  });

  it("keeps old extra home sections off the fixed desktop workspace", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppShell />
      </MemoryRouter>
    );

    expect(screen.queryByText(/Why DOWNLY/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Three simple steps/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/How it works/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/No tracking/i)).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /media url/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /get media/i })).toBeInTheDocument();
  });

  it("sets a unique title per route and switches views through the top bar and About", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppShell />
      </MemoryRouter>
    );

    expect(document.title).toBe("DOWNLY — Media Preview & Downloader");
    const primaryNav = screen.getByRole("navigation", { name: /primary navigation/i });

    await user.click(within(primaryNav).getByRole("link", { name: /supported platforms/i }));
    expect(
      await screen.findByRole("heading", { name: /supported platforms & capabilities/i })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(document.title).toBe("Supported Platforms — DOWNLY");

    await user.click(within(primaryNav).getByRole("link", { name: /recent downloads/i }));
    expect(
      await screen.findByRole("heading", { name: /^recent downloads$/i })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(document.title).toBe("Recent Downloads — DOWNLY");

    const topBar = screen.getByRole("banner");
    const settingsLink = screen.getByRole("link", { name: /^settings$/i });
    expect(within(topBar).queryByRole("link", { name: /^settings$/i })).not.toBeInTheDocument();
    await user.click(settingsLink);
    expect(await screen.findByRole("heading", { name: /^settings$/i })).toBeInTheDocument();
    expect(document.title).toBe("Settings — DOWNLY");

    await user.click(within(topBar).getByRole("link", { name: /^about$/i }));
    expect(await screen.findByRole("heading", { name: /preview & download public media/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(document.title).toBe("About — DOWNLY");

    await user.click(within(primaryNav).getByRole("link", { name: /home/i }));
    expect(
      screen.getByRole("heading", { name: /download your favorite media/i })
    ).toBeInTheDocument();
    expect(document.title).toBe("DOWNLY — Media Preview & Downloader");
  });

  it("shows a Back button on every inner page and falls back to Home when opened directly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));

    for (const route of [
      "/about",
      "/platforms",
      "/recent",
      "/settings",
      "/how-it-works",
      "/privacy",
      "/terms",
      "/faq",
      "/contact",
    ]) {
      const { unmount } = render(
        <MemoryRouter initialEntries={[route]}>
          <AppShell />
        </MemoryRouter>
      );
      expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
      unmount();
    }

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/about"]}>
        <AppShell />
      </MemoryRouter>
    );
    await user.click(screen.getByRole("button", { name: /^back$/i }));
    expect(
      await screen.findByRole("heading", { name: /download your favorite media/i })
    ).toBeInTheDocument();
  });
});
