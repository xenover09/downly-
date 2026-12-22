import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { RecentDownloadsPage } from "../pages/RecentDownloadsPage";
import { SettingsPage } from "../pages/SettingsPage";
import { AboutPage } from "../pages/AboutPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const sampleEntry = {
  id: "lib-1",
  filename: "Sample Clip.mp4",
  title: "Sample Clip",
  platform: "youtube",
  mime_type: "video/mp4",
  size_bytes: 2048,
  saved_at: 1_700_000_000,
  path: "C:\\Users\\Test\\Downloads\\DOWNLY\\Sample Clip.mp4",
};

const secondEntry = {
  id: "lib-2",
  filename: "TikTok Photo.jpg",
  title: "TikTok Photo",
  platform: "tiktok",
  mime_type: "image/jpeg",
  size_bytes: 1024,
  saved_at: 1_699_000_000,
  path: "C:\\Users\\Test\\Downloads\\DOWNLY\\TikTok Photo.jpg",
};

describe("RecentDownloadsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("lists local downloads and opens, reveals, opens folder, and deletes files", async () => {
    let entries = [sampleEntry, secondEntry];
    const calls: Array<{ url: string; method: string }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();
      calls.push({ url, method });
      if (url.endsWith("/api/v1/desktop/library") && method === "GET") {
        return jsonResponse({
          downloads_dir: "C:\\Users\\Test\\Downloads\\DOWNLY",
          entries,
          total_bytes: 3072,
        });
      }
      if (url.endsWith("/api/v1/desktop/library/open-folder") && method === "POST") {
        return jsonResponse({ opened: true });
      }
      if (url.endsWith("/api/v1/desktop/library/lib-1/open") && method === "POST") {
        return jsonResponse({ opened: true, id: "lib-1" });
      }
      if (url.endsWith("/api/v1/desktop/library/lib-1/reveal") && method === "POST") {
        return jsonResponse({ revealed: true, id: "lib-1" });
      }
      if (url.endsWith("/api/v1/desktop/library/lib-1") && method === "DELETE") {
        entries = entries.filter((entry) => entry.id !== "lib-1");
        return jsonResponse({ deleted: true, id: "lib-1" });
      }
      throw new Error(`Unexpected fetch: ${method} ${url}`);
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RecentDownloadsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("Sample Clip")).toBeInTheDocument();
    expect(screen.getByText("Sample Clip.mp4")).toBeInTheDocument();
    expect(screen.getByText("TikTok Photo")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(screen.getByText("C:\\Users\\Test\\Downloads\\DOWNLY")).toBeInTheDocument();
    expect(screen.getByText(/2 files · 3\.0 KB/)).toBeInTheDocument();

    // Left-side history filters: All + one button per supported platform with counts.
    const filterRail = screen.getByRole("navigation", { name: /filter downloads by platform/i });
    const filterButtons = within(filterRail).getAllByRole("button");
    expect(filterButtons.map((button) => button.textContent?.replace(/\d+/g, "").trim())).toEqual([
      "All",
      "YouTube",
      "TikTok",
      "Instagram",
      "Pinterest",
      "Facebook",
    ]);
    expect(within(filterRail).getByRole("button", { name: /^all/i })).toHaveAttribute(
      "aria-pressed",
      "true"
    );

    await user.click(within(filterRail).getByRole("button", { name: /youtube/i }));
    expect(within(filterRail).getByRole("button", { name: /youtube/i })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    expect(screen.getByText("Sample Clip.mp4")).toBeInTheDocument();
    expect(screen.queryByText("TikTok Photo.jpg")).not.toBeInTheDocument();

    await user.click(within(filterRail).getByRole("button", { name: /tiktok/i }));
    expect(screen.queryByText("Sample Clip.mp4")).not.toBeInTheDocument();
    expect(screen.getByText("TikTok Photo.jpg")).toBeInTheDocument();

    await user.click(within(filterRail).getByRole("button", { name: /facebook/i }));
    expect(screen.getByText(/No Facebook downloads yet/i)).toBeInTheDocument();
    expect(screen.queryByText("Sample Clip.mp4")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /show all downloads/i }));
    expect(screen.getByText("Sample Clip.mp4")).toBeInTheDocument();
    expect(screen.getByText("TikTok Photo.jpg")).toBeInTheDocument();
    expect(within(filterRail).getByRole("button", { name: /^all/i })).toHaveAttribute(
      "aria-pressed",
      "true"
    );

    await user.click(screen.getByRole("button", { name: /open folder/i }));
    await user.click(screen.getByRole("button", { name: /^open sample clip\.mp4$/i }));
    await user.click(
      screen.getByRole("button", { name: /show sample clip\.mp4 in folder/i })
    );

    // Two-step delete confirmation protects local files from accidental removal.
    await user.click(screen.getByRole("button", { name: /^delete sample clip\.mp4$/i }));
    expect(
      screen.getByRole("button", { name: /confirm delete sample clip\.mp4/i })
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /confirm delete sample clip\.mp4/i }));

    await waitFor(() => {
      expect(screen.queryByText("Sample Clip.mp4")).not.toBeInTheDocument();
    });
    expect(screen.getByText("TikTok Photo.jpg")).toBeInTheDocument();
    expect(await screen.findByText(/Deleted Sample Clip\.mp4 from your PC\./)).toBeInTheDocument();

    expect(
      calls.some((c) => c.method === "POST" && c.url.endsWith("/desktop/library/open-folder"))
    ).toBe(true);
    expect(
      calls.some((c) => c.method === "POST" && c.url.endsWith("/desktop/library/lib-1/open"))
    ).toBe(true);
    expect(
      calls.some((c) => c.method === "POST" && c.url.endsWith("/desktop/library/lib-1/reveal"))
    ).toBe(true);
    expect(
      calls.some((c) => c.method === "DELETE" && c.url.endsWith("/desktop/library/lib-1"))
    ).toBe(true);
  });

  it("shows an empty state linking back to the downloader when there are no saved files", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({
        downloads_dir: "C:\\Users\\Test\\Downloads\\DOWNLY",
        entries: [],
        total_bytes: 0,
      })
    );

    render(
      <MemoryRouter>
        <RecentDownloadsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText("No downloads yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /go to downloader/i })).toHaveAttribute("href", "/");
  });
});

describe("SettingsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("switches theme, saves the default format preference, and opens the downloads folder", async () => {
    const calls: Array<{ url: string; method: string }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();
      calls.push({ url, method });
      if (url.endsWith("/api/v1/desktop/library") && method === "GET") {
        return jsonResponse({
          downloads_dir: "C:\\Users\\Test\\Downloads\\DOWNLY",
          entries: [],
          total_bytes: 0,
        });
      }
      if (url.endsWith("/api/v1/desktop/library/open-folder") && method === "POST") {
        return jsonResponse({ opened: true });
      }
      if (url.endsWith("/api/v1/desktop/library/choose-folder") && method === "POST") {
        return jsonResponse({
          downloads_dir: "D:\\Clips\\DOWNLY",
          entries: [],
          total_bytes: 0,
          selected: true,
          changed: true,
        });
      }
      throw new Error(`Unexpected fetch: ${method} ${url}`);
    });

    const onToggleTheme = vi.fn();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/", "/settings"]} initialIndex={1}>
        <Routes>
          <Route path="/" element={<div>Home page marker</div>} />
          <Route
            path="/settings"
            element={<SettingsPage theme="dark" onToggleTheme={onToggleTheme} />}
          />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("C:\\Users\\Test\\Downloads\\DOWNLY")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /local library/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^settings$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^back$/i })).toBeInTheDocument();
    expect(screen.getByText(/0 files/i)).toBeInTheDocument();
    expect(screen.getByText(/No tracking\. Pasted URLs are never stored permanently\./)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^light/i }));
    expect(onToggleTheme).toHaveBeenCalledTimes(1);

    // Clicking the already-active theme does not fire an unnecessary toggle.
    await user.click(screen.getByRole("button", { name: /^dark/i }));
    expect(onToggleTheme).toHaveBeenCalledTimes(1);

    await user.selectOptions(
      screen.getByRole("combobox", { name: /default download format/i }),
      "smallest"
    );
    expect(window.localStorage.getItem("downly.defaultFormatPreference")).toBe("smallest");
    expect(screen.getByText(/Prefer the lightest downloadable format/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /open downloads folder/i }));
    await waitFor(() => {
      expect(
        calls.some((c) => c.method === "POST" && c.url.endsWith("/desktop/library/open-folder"))
      ).toBe(true);
    });

    // Choosing a custom folder updates the path shown in Settings.
    await user.click(screen.getByRole("button", { name: /change folder/i }));
    expect(await screen.findByText("D:\\Clips\\DOWNLY")).toBeInTheDocument();
    expect(
      await screen.findByText(/New downloads will now be saved to D:\\Clips\\DOWNLY\./)
    ).toBeInTheDocument();
    expect(
      calls.some((c) => c.method === "POST" && c.url.endsWith("/desktop/library/choose-folder"))
    ).toBe(true);

    // Back navigates to the previous in-app page.
    await user.click(screen.getByRole("button", { name: /^back$/i }));
    expect(await screen.findByText("Home page marker")).toBeInTheDocument();
  });
});

describe("AboutPage", () => {
  it("shows the injected app version instead of a stale hardcoded fallback", () => {
    render(
      <MemoryRouter initialEntries={["/about"]}>
        <Routes>
          <Route path="/about" element={<AboutPage />} />
        </Routes>
      </MemoryRouter>
    );
    expect(screen.getByText(/^Version 1\.4\.1$/)).toBeInTheDocument();
    expect(screen.queryByText(/Version 1\.3\.0/)).not.toBeInTheDocument();
  });
});
