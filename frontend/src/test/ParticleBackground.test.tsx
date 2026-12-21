import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../App";
import {
  DARK_PALETTE,
  LIGHT_PALETTE,
  PARTICLE_DOT_ALPHA,
  PARTICLE_GRAB_ALPHA,
  PARTICLE_GRAB_RADIUS,
  PARTICLE_LINK_ALPHA,
  PARTICLE_LINK_DISTANCE,
  ParticleBackground,
  cursorLinkAlpha,
  fadeAlpha,
  grabAttachment,
  particleCountForWidth,
  particleLinkAlpha,
} from "../components/ParticleBackground";

interface FakeContext {
  ctx: CanvasRenderingContext2D;
  calls: Record<string, unknown[][]>;
  state: Record<string, unknown>;
}

function createFakeContext(): FakeContext {
  const calls: Record<string, unknown[][]> = {};
  const state: Record<string, unknown> = {};
  const target: Record<string, unknown> = {};
  const methods = [
    "setTransform",
    "clearRect",
    "save",
    "restore",
    "beginPath",
    "rect",
    "arcTo",
    "clip",
    "moveTo",
    "lineTo",
    "stroke",
    "arc",
    "fill",
  ];
  for (const name of methods) {
    target[name] = (...args: unknown[]) => {
      (calls[name] ??= []).push(args);
    };
  }
  const ctx = new Proxy(target, {
    set(obj, prop, value) {
      state[String(prop)] = value;
      obj[prop as string] = value;
      return true;
    },
  }) as unknown as CanvasRenderingContext2D;
  return { ctx, calls, state };
}

function rectFor(width: number, height: number): DOMRect {
  return {
    x: 0,
    y: 0,
    width,
    height,
    top: 0,
    left: 0,
    right: width,
    bottom: height,
    toJSON: () => ({ x: 0, y: 0, width, height, top: 0, left: 0, right: width, bottom: height }),
  } as DOMRect;
}

const originalGetContext = HTMLCanvasElement.prototype.getContext;
const originalGetBoundingClientRect = Element.prototype.getBoundingClientRect;
const originalRequestAnimationFrame = window.requestAnimationFrame;
const originalCancelAnimationFrame = window.cancelAnimationFrame;
const originalMatchMedia = Object.getOwnPropertyDescriptor(window, "matchMedia");

let fake: FakeContext;
let mockWidth = 900;
let mockHeight = 600;
let rafQueue = new Map<number, FrameRequestCallback>();
let rafRequests = 0;
let nextRafId = 1;
let frameNow = 0;
let cancelRafSpy: ReturnType<typeof vi.fn>;

function clearCalls() {
  for (const key of Object.keys(fake.calls)) delete fake.calls[key];
}

function flushFrame(advanceMs = 16) {
  frameNow = Math.max(frameNow + advanceMs, performance.now() + 1);
  const batch = [...rafQueue.entries()];
  rafQueue.clear();
  for (const [, cb] of batch) cb(frameNow);
}

function dispatchPointerMove(
  target: Window | Document,
  type: "pointermove" | "pointerout",
  options: { x?: number; y?: number; pointerType?: string; relatedTarget?: EventTarget | null } = {}
) {
  const event = new MouseEvent(type, {
    bubbles: true,
    clientX: options.x ?? 0,
    clientY: options.y ?? 0,
    relatedTarget: options.relatedTarget ?? null,
  });
  if (options.pointerType !== undefined) {
    Object.defineProperty(event, "pointerType", { value: options.pointerType });
  }
  target.dispatchEvent(event);
  return event;
}

function installReducedMotion(matches: boolean) {
  const addEventListener = vi.fn();
  const removeEventListener = vi.fn();
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches,
      media: query,
      onchange: null,
      addEventListener,
      removeEventListener,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  return { addEventListener, removeEventListener };
}

beforeEach(() => {
  document.documentElement.className = "";
  fake = createFakeContext();
  mockWidth = 900;
  mockHeight = 600;
  rafQueue = new Map();
  rafRequests = 0;
  nextRafId = 1;
  frameNow = performance.now();

  HTMLCanvasElement.prototype.getContext = function () {
    return fake.ctx;
  } as unknown as typeof HTMLCanvasElement.prototype.getContext;

  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    if (this.tagName === "CANVAS") return rectFor(mockWidth, mockHeight);
    return originalGetBoundingClientRect.call(this);
  });

  window.requestAnimationFrame = ((cb: FrameRequestCallback) => {
    rafRequests += 1;
    const id = nextRafId++;
    rafQueue.set(id, cb);
    return id;
  }) as typeof window.requestAnimationFrame;

  cancelRafSpy = vi.fn((id: number) => {
    rafQueue.delete(id);
  });
  window.cancelAnimationFrame = cancelRafSpy as unknown as typeof window.cancelAnimationFrame;
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  document.documentElement.className = "";
  HTMLCanvasElement.prototype.getContext = originalGetContext;
  window.requestAnimationFrame = originalRequestAnimationFrame;
  window.cancelAnimationFrame = originalCancelAnimationFrame;
  if (originalMatchMedia) {
    Object.defineProperty(window, "matchMedia", originalMatchMedia);
  } else {
    delete (window as unknown as { matchMedia?: unknown }).matchMedia;
  }
});

describe("ParticleBackground math", () => {
  it("uses the reference light palette and exposes a subtle dark palette", () => {
    expect(LIGHT_PALETTE).toEqual({
      rgb: "59, 130, 246",
      dotAlpha: PARTICLE_DOT_ALPHA,
      linkAlpha: PARTICLE_LINK_ALPHA,
      grabAlpha: PARTICLE_GRAB_ALPHA,
    });
    expect(PARTICLE_DOT_ALPHA).toBe(0.55);
    expect(PARTICLE_LINK_ALPHA).toBe(0.18);
    expect(PARTICLE_GRAB_ALPHA).toBe(0.35);
    expect(PARTICLE_LINK_DISTANCE).toBe(120);
    expect(PARTICLE_GRAB_RADIUS).toBe(140);
    expect(DARK_PALETTE.rgb).toBe("96, 165, 250");
    expect(DARK_PALETTE.dotAlpha).toBeLessThan(PARTICLE_DOT_ALPHA);
  });

  it("scales particle count with width (width / 18, clamped to 35-90)", () => {
    expect(particleCountForWidth(0)).toBe(35);
    expect(particleCountForWidth(320)).toBe(35);
    expect(particleCountForWidth(630)).toBe(35);
    expect(particleCountForWidth(900)).toBe(50);
    expect(particleCountForWidth(1000)).toBe(56);
    expect(particleCountForWidth(1260)).toBe(70);
    expect(particleCountForWidth(1620)).toBe(90);
    expect(particleCountForWidth(2560)).toBe(90);
    expect(particleCountForWidth(Number.NaN)).toBe(35);
  });

  it("fades link and cursor-grab lines linearly with distance", () => {
    expect(fadeAlpha(0.18, 0, 120)).toBeCloseTo(0.18);
    expect(fadeAlpha(0.18, 60, 120)).toBeCloseTo(0.09);
    expect(fadeAlpha(0.18, 120, 120)).toBe(0);
    expect(fadeAlpha(0.18, 200, 120)).toBe(0);
    expect(fadeAlpha(0.18, 10, 0)).toBe(0);

    expect(particleLinkAlpha(0)).toBeCloseTo(0.18);
    expect(particleLinkAlpha(60)).toBeCloseTo(0.09);
    expect(particleLinkAlpha(120)).toBe(0);
    expect(cursorLinkAlpha(0)).toBeCloseTo(0.35);
    expect(cursorLinkAlpha(70)).toBeCloseTo(0.175);
    expect(cursorLinkAlpha(140)).toBe(0);
  });

  it("attracts the nearest particles toward the cursor, strongest when closest", () => {
    expect(grabAttachment(0)).toBeCloseTo(0.85);
    expect(grabAttachment(PARTICLE_GRAB_RADIUS)).toBe(0);
    expect(grabAttachment(PARTICLE_GRAB_RADIUS + 20)).toBe(0);
    expect(grabAttachment(20)).toBeGreaterThan(grabAttachment(70));
    expect(grabAttachment(70)).toBeGreaterThan(grabAttachment(120));
    expect(grabAttachment(70)).toBeCloseTo(0.85 * 0.25);
  });
});

describe("ParticleBackground component", () => {
  it("renders a fixed, pointer-events-none canvas at z-0 behind the app shell", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppShell />
      </MemoryRouter>
    );

    const canvas = screen.getByTestId("particle-background");
    expect(canvas.tagName).toBe("CANVAS");
    expect(canvas).toHaveAttribute("aria-hidden", "true");
    expect(canvas.className).toContain("fixed");
    expect(canvas.className).toContain("inset-0");
    expect(canvas.className).toContain("z-0");
    expect(canvas.className).toContain("pointer-events-none");

    const shell = canvas.nextElementSibling as HTMLElement;
    expect(shell.className).toContain("relative");
    expect(shell.className).toContain("z-10");
    expect(shell.className).not.toContain("bg-downly-");
    expect(shell.contains(canvas)).toBe(false);
  });

  it("draws the light reference colors across the full canvas, resizes cleanly, and swaps palette for dark theme", () => {
    render(<ParticleBackground />);
    const canvas = screen.getByTestId("particle-background") as HTMLCanvasElement;

    // 900px wide -> round(900 / 18) = 50 particles, DPR 1 backing store.
    expect(canvas.width).toBe(900);
    expect(canvas.height).toBe(600);
    expect(fake.calls.setTransform?.[0]).toEqual([1, 0, 0, 1, 0, 0]);
    expect(fake.calls.clearRect?.[0]).toEqual([0, 0, 900, 600]);
    expect(fake.calls.arc?.length).toBe(50);
    expect(fake.state.fillStyle).toBe("rgba(59, 130, 246, 0.55)");
    expect(fake.state.lineWidth).toBe(1);
    expect(fake.calls.stroke?.length ?? 0).toBeGreaterThan(0);

    // Widen: bitmap resizes and particle count follows width / 18 (capped at 90).
    const arcsBefore = fake.calls.arc?.length ?? 0;
    mockWidth = 1800;
    mockHeight = 700;
    act(() => {
      window.dispatchEvent(new Event("resize"));
      flushFrame();
    });
    expect(canvas.width).toBe(1800);
    expect(canvas.height).toBe(700);
    expect((fake.calls.arc?.length ?? 0) - arcsBefore).toBe(90);

    // Narrow to mobile width: clamped to the 35-particle minimum.
    const arcsBeforeMobile = fake.calls.arc?.length ?? 0;
    mockWidth = 320;
    mockHeight = 640;
    act(() => {
      window.dispatchEvent(new Event("resize"));
      flushFrame();
    });
    expect(canvas.width).toBe(320);
    expect((fake.calls.arc?.length ?? 0) - arcsBeforeMobile).toBe(35);

    // Dark theme switches to the muted dark palette on the next frame.
    act(() => {
      document.documentElement.classList.add("dark");
      flushFrame();
    });
    expect(fake.state.fillStyle).toBe("rgba(96, 165, 250, 0.5)");

    act(() => {
      document.documentElement.classList.remove("dark");
      document.documentElement.classList.add("light");
      flushFrame();
    });
    expect(fake.state.fillStyle).toBe("rgba(59, 130, 246, 0.55)");
  });

  it("grab mode: connects nearby dots to the cursor and eases them smoothly toward it", () => {
    // Constant random puts every particle at (405, 270) inside the 900x600 canvas.
    vi.spyOn(Math, "random").mockReturnValue(0.45);
    render(<ParticleBackground />);
    clearCalls();

    act(() => {
      dispatchPointerMove(window, "pointermove", { x: 405, y: 270, pointerType: "mouse" });
      flushFrame();
    });

    // Every nearby particle is connected to the exact cursor position.
    const grabLines = (fake.calls.moveTo ?? []).filter(
      (args) => Math.abs(Number(args[0]) - 405) < 1e-6 && Math.abs(Number(args[1]) - 270) < 1e-6
    );
    expect(grabLines.length).toBe(50);

    // Moving the pointer eases the cursor anchor instead of snapping in one frame.
    clearCalls();
    act(() => {
      dispatchPointerMove(window, "pointermove", { x: 500, y: 300, pointerType: "mouse" });
      flushFrame();
    });
    const eased = (fake.calls.moveTo ?? []).some((args) => {
      const x = Number(args[0]);
      const y = Number(args[1]);
      return x > 406 && x < 499 && y > 271 && y < 299;
    });
    expect(eased).toBe(true);

    // After a few more frames the eased anchor reaches the cursor target.
    clearCalls();
    act(() => {
      for (let i = 0; i < 40; i++) flushFrame();
    });
    const settled = (fake.calls.moveTo ?? []).some((args) => {
      const x = Number(args[0]);
      const y = Number(args[1]);
      return Math.abs(x - 500) < 1 && Math.abs(y - 300) < 1;
    });
    expect(settled).toBe(true);
  });

  it("ignores touch pointers and releases grabbed dots when the cursor leaves", () => {
    vi.spyOn(Math, "random").mockReturnValue(0.45);
    render(<ParticleBackground />);
    clearCalls();

    // Touch has no cursor: no grab lines are drawn.
    act(() => {
      dispatchPointerMove(window, "pointermove", { x: 410, y: 280, pointerType: "touch" });
      flushFrame();
    });
    let cursorAnchored = (fake.calls.moveTo ?? []).some(
      (args) => args[0] === 410 && args[1] === 280
    );
    expect(cursorAnchored).toBe(false);

    // A real mouse pointer does create the grab lines.
    act(() => {
      dispatchPointerMove(window, "pointermove", { x: 410, y: 280, pointerType: "mouse" });
      flushFrame();
    });
    cursorAnchored = (fake.calls.moveTo ?? []).some((args) => args[0] === 410 && args[1] === 280);
    expect(cursorAnchored).toBe(true);

    // Pointer leaves the window: grab strength eases out and lines disappear.
    act(() => {
      dispatchPointerMove(document, "pointerout", { pointerType: "mouse", relatedTarget: null });
      for (let i = 0; i < 90; i++) flushFrame();
    });
    clearCalls();
    act(() => {
      flushFrame();
    });
    cursorAnchored = (fake.calls.moveTo ?? []).some((args) => args[0] === 410 && args[1] === 280);
    expect(cursorAnchored).toBe(false);
  });

  it("pauses on visibilitychange and cleans up listeners, animation, and observers on unmount", () => {
    const removeWindowListener = vi.spyOn(window, "removeEventListener");
    const { unmount } = render(<ParticleBackground />);
    expect(rafQueue.size).toBe(1);

    act(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(rafQueue.size).toBe(0);
    expect(cancelRafSpy).toHaveBeenCalled();

    act(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(rafQueue.size).toBe(1);

    unmount();
    delete (document as unknown as { hidden?: unknown }).hidden;

    expect(rafQueue.size).toBe(0);
    expect(removeWindowListener).toHaveBeenCalledWith("resize", expect.any(Function));
    expect(removeWindowListener).toHaveBeenCalledWith("pointermove", expect.any(Function));
    expect(removeWindowListener).toHaveBeenCalledWith("blur", expect.any(Function));
  });

  it("draws static dots only (no animation, no cursor grab) when reduced motion is requested", () => {
    installReducedMotion(true);
    vi.spyOn(Math, "random").mockReturnValue(0.45);
    render(<ParticleBackground />);

    expect(rafQueue.size).toBe(0);
    expect(rafRequests).toBe(0);
    expect(fake.calls.arc?.length).toBe(50);
    expect(fake.calls.stroke?.length ?? 0).toBeGreaterThan(0);

    clearCalls();
    act(() => {
      dispatchPointerMove(window, "pointermove", { x: 410, y: 280, pointerType: "mouse" });
    });
    const cursorAnchored = (fake.calls.moveTo ?? []).some(
      (args) => args[0] === 410 && args[1] === 280
    );
    expect(cursorAnchored).toBe(false);
    expect(rafQueue.size).toBe(0);
  });
});
