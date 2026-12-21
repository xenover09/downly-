import React, { useEffect, useRef } from "react";

/**
 * Interactive particle-network backdrop (pure Canvas 2D, no dependencies).
 *
 * - Slow-drifting soft blue dots with thin connecting lines between nearby
 *   particles (<= 120px), fading out with distance.
 * - "Grab" mode: particles inside a 140px radius of the cursor connect to it
 *   with a fading line and lean toward the cursor, smoothly eased so the
 *   nearest dot(s) follow the pointer without any jerk or lag.
 * - The canvas is fixed behind the app (z-0, pointer-events: none) and mouse
 *   tracking listens on the window, so clicks, inputs, scrolling, and text
 *   selection are never blocked. Touch input is ignored (no cursor on touch
 *   devices; particles simply keep drifting).
 * - Respects prefers-reduced-motion (single static frame, no animation),
 *   pauses via requestAnimationFrame when the tab is hidden, uses DPR-scaled
 *   rendering capped at 2 for sharp dots on high-DPI screens, and cleans up
 *   every listener/observer on unmount.
 */

export const PARTICLE_LINK_DISTANCE = 120;
export const PARTICLE_GRAB_RADIUS = 140;
export const PARTICLE_MIN_COUNT = 35;
export const PARTICLE_MAX_COUNT = 90;
export const PARTICLE_LINK_ALPHA = 0.18;
export const PARTICLE_GRAB_ALPHA = 0.35;
export const PARTICLE_DOT_ALPHA = 0.55;

/** Slow drift: 0.3-0.6 px per 60fps frame, expressed in px per second. */
const MIN_SPEED = 0.3 * 60;
const MAX_SPEED = 0.6 * 60;
/** Particle radius in CSS pixels (1.5-2.5px). */
const MIN_RADIUS = 1.5;
const MAX_RADIUS = 2.5;
/** How strongly the nearest particles lean toward the cursor (0..1). */
const GRAB_STRENGTH = 0.85;
const MAX_DPR = 2;
const TWO_PI = Math.PI * 2;

interface Palette {
  rgb: string;
  dotAlpha: number;
  linkAlpha: number;
  grabAlpha: number;
}

/** Reference palette: rgba(59,130,246) at 0.55 dots / 0.18 links / 0.35 grab. */
export const LIGHT_PALETTE: Palette = {
  rgb: "59, 130, 246",
  dotAlpha: PARTICLE_DOT_ALPHA,
  linkAlpha: PARTICLE_LINK_ALPHA,
  grabAlpha: PARTICLE_GRAB_ALPHA,
};

/** Subtle dark-theme counterpart so dark mode stays dark and readable. */
export const DARK_PALETTE: Palette = {
  rgb: "96, 165, 250",
  dotAlpha: 0.5,
  linkAlpha: 0.16,
  grabAlpha: 0.32,
};

/** ~70 particles on a desktop width (width / 18), clamped to 35-90. */
export function particleCountForWidth(width: number): number {
  if (!Number.isFinite(width) || width <= 0) return PARTICLE_MIN_COUNT;
  return Math.max(
    PARTICLE_MIN_COUNT,
    Math.min(PARTICLE_MAX_COUNT, Math.round(width / 18))
  );
}

/** Opacity that fades linearly from baseAlpha at distance 0 to 0 at maxDistance. */
export function fadeAlpha(baseAlpha: number, distance: number, maxDistance: number): number {
  if (!(maxDistance > 0) || !Number.isFinite(distance) || distance >= maxDistance) return 0;
  if (distance <= 0) return baseAlpha;
  return baseAlpha * (1 - distance / maxDistance);
}

/** Line opacity between two particles, fading to 0 at maxDistance. */
export function particleLinkAlpha(
  distance: number,
  maxDistance: number = PARTICLE_LINK_DISTANCE
): number {
  return fadeAlpha(PARTICLE_LINK_ALPHA, distance, maxDistance);
}

/** Cursor-to-particle line opacity, fading to 0 at the grab radius. */
export function cursorLinkAlpha(
  distance: number,
  maxDistance: number = PARTICLE_GRAB_RADIUS
): number {
  return fadeAlpha(PARTICLE_GRAB_ALPHA, distance, maxDistance);
}

/**
 * Fraction (0..1) of the way a particle's base position is pulled toward the
 * cursor. Zero at the grab radius and at the centre, strongest when the cursor
 * is very close, so the nearest dot(s) feel attached to the pointer.
 */
export function grabAttachment(
  distance: number,
  radius: number = PARTICLE_GRAB_RADIUS
): number {
  if (!(radius > 0) || !Number.isFinite(distance) || distance >= radius) return 0;
  const proximity = 1 - Math.max(0, distance) / radius;
  return GRAB_STRENGTH * proximity * proximity;
}

interface Particle {
  /** Eased render position. */
  x: number;
  y: number;
  /** Base drift position (before the cursor pull). */
  bx: number;
  by: number;
  vx: number;
  vy: number;
  radius: number;
}

interface MouseState {
  targetX: number;
  targetY: number;
  x: number;
  y: number;
  active: boolean;
  /** Eased 0..1 presence so grab lines fade in/out smoothly. */
  strength: number;
}

function createParticle(width: number, height: number): Particle {
  const angle = Math.random() * TWO_PI;
  const speed = MIN_SPEED + Math.random() * (MAX_SPEED - MIN_SPEED);
  const bx = Math.random() * width;
  const by = Math.random() * height;
  return {
    x: bx,
    y: by,
    bx,
    by,
    vx: Math.cos(angle) * speed,
    vy: Math.sin(angle) * speed,
    radius: MIN_RADIUS + Math.random() * (MAX_RADIUS - MIN_RADIUS),
  };
}

function clamp(value: number, min: number, max: number): number {
  if (max < min) return (min + max) / 2;
  return Math.min(max, Math.max(min, value));
}

export const ParticleBackground: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const root = document.documentElement;
    const readPalette = (): Palette =>
      root.classList.contains("dark") ? DARK_PALETTE : LIGHT_PALETTE;
    let palette = readPalette();

    let width = 0;
    let height = 0;
    let particles: Particle[] = [];
    const mouse: MouseState = {
      targetX: 0,
      targetY: 0,
      x: 0,
      y: 0,
      active: false,
      strength: 0,
    };

    let rafId = 0;
    let lastTime = 0;
    let running = false;
    let hidden = document.hidden;
    const motionQuery =
      typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;
    let reducedMotion = Boolean(motionQuery?.matches);

    const drawConnections = () => {
      ctx.lineWidth = 1;
      ctx.lineCap = "round";

      // Particle-to-particle constellation lines.
      const linkSq = PARTICLE_LINK_DISTANCE * PARTICLE_LINK_DISTANCE;
      for (let i = 0; i < particles.length; i++) {
        const a = particles[i];
        for (let j = i + 1; j < particles.length; j++) {
          const b = particles[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          if (Math.abs(dx) > PARTICLE_LINK_DISTANCE || Math.abs(dy) > PARTICLE_LINK_DISTANCE) {
            continue;
          }
          const distSq = dx * dx + dy * dy;
          if (distSq >= linkSq) continue;
          const distance = Math.sqrt(distSq);
          const alpha = fadeAlpha(palette.linkAlpha, distance, PARTICLE_LINK_DISTANCE);
          if (alpha <= 0.001) continue;
          ctx.strokeStyle = `rgba(${palette.rgb}, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.stroke();
        }
      }

      // Grab mode: cursor-to-particle lines, fading with distance.
      if (mouse.strength > 0.01) {
        const grabSq = PARTICLE_GRAB_RADIUS * PARTICLE_GRAB_RADIUS;
        for (const p of particles) {
          const dx = p.x - mouse.x;
          const dy = p.y - mouse.y;
          if (Math.abs(dx) > PARTICLE_GRAB_RADIUS || Math.abs(dy) > PARTICLE_GRAB_RADIUS) {
            continue;
          }
          const distSq = dx * dx + dy * dy;
          if (distSq >= grabSq) continue;
          const distance = Math.sqrt(distSq);
          const alpha =
            fadeAlpha(palette.grabAlpha, distance, PARTICLE_GRAB_RADIUS) * mouse.strength;
          if (alpha <= 0.002) continue;
          ctx.strokeStyle = `rgba(${palette.rgb}, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.moveTo(mouse.x, mouse.y);
          ctx.lineTo(p.x, p.y);
          ctx.stroke();
        }
      }
    };

    const drawDots = () => {
      ctx.fillStyle = `rgba(${palette.rgb}, ${palette.dotAlpha})`;
      for (const p of particles) {
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.radius, 0, TWO_PI);
        ctx.fill();
      }
    };

    // The network always spans the full viewport behind the UI; nothing is cut
    // out of it, so lines and dots show across the whole background.
    const renderFrame = () => {
      palette = readPalette();
      ctx.clearRect(0, 0, width, height);
      drawConnections();
      drawDots();
    };

    const drawStatic = () => {
      mouse.strength = 0;
      for (const p of particles) {
        p.x = p.bx;
        p.y = p.by;
      }
      renderFrame();
    };

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const nextWidth = Math.max(1, Math.round(rect.width || window.innerWidth || 1));
      const nextHeight = Math.max(1, Math.round(rect.height || window.innerHeight || 1));
      const nextDpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
      const prevWidth = width || nextWidth;
      const prevHeight = height || nextHeight;

      width = nextWidth;
      height = nextHeight;
      canvas.width = Math.round(width * nextDpr);
      canvas.height = Math.round(height * nextDpr);
      ctx.setTransform(nextDpr, 0, 0, nextDpr, 0, 0);
      ctx.lineCap = "round";

      const targetCount = particleCountForWidth(width);
      if (particles.length === 0) {
        particles = Array.from({ length: targetCount }, () => createParticle(width, height));
        return;
      }

      // Redistribute existing dots proportionally instead of stretching, then
      // add/remove dots to match the new width.
      const scaleX = width / prevWidth;
      const scaleY = height / prevHeight;
      for (const p of particles) {
        p.bx = clamp(p.bx * scaleX, p.radius, width - p.radius);
        p.by = clamp(p.by * scaleY, p.radius, height - p.radius);
        p.x = clamp(p.x * scaleX, p.radius, width - p.radius);
        p.y = clamp(p.y * scaleY, p.radius, height - p.radius);
      }
      while (particles.length < targetCount) {
        particles.push(createParticle(width, height));
      }
      if (particles.length > targetCount) {
        particles.length = targetCount;
      }
    };

    const step = (dt: number) => {
      // Ease the cursor toward its real position for buttery-smooth lines.
      if (mouse.active) {
        const cursorEase = 1 - Math.exp(-dt * 18);
        mouse.x += (mouse.targetX - mouse.x) * cursorEase;
        mouse.y += (mouse.targetY - mouse.y) * cursorEase;
      }
      const strengthEase = 1 - Math.exp(-dt * 10);
      mouse.strength += ((mouse.active ? 1 : 0) - mouse.strength) * strengthEase;
      if (!mouse.active && mouse.strength < 0.005) mouse.strength = 0;

      const followEase = 1 - Math.exp(-dt * 10);
      const grabActive = mouse.strength > 0.01;

      for (const p of particles) {
        // Slow constant drift with soft reflections at the viewport edges.
        p.bx += p.vx * dt;
        p.by += p.vy * dt;
        if (p.bx < p.radius) {
          p.bx = p.radius;
          p.vx = Math.abs(p.vx);
        } else if (p.bx > width - p.radius) {
          p.bx = width - p.radius;
          p.vx = -Math.abs(p.vx);
        }
        if (p.by < p.radius) {
          p.by = p.radius;
          p.vy = Math.abs(p.vy);
        } else if (p.by > height - p.radius) {
          p.by = height - p.radius;
          p.vy = -Math.abs(p.vy);
        }

        let targetX = p.bx;
        let targetY = p.by;
        if (grabActive) {
          const dx = mouse.x - p.bx;
          const dy = mouse.y - p.by;
          const distance = Math.hypot(dx, dy);
          if (distance < PARTICLE_GRAB_RADIUS) {
            const attachment = grabAttachment(distance) * mouse.strength;
            targetX += dx * attachment;
            targetY += dy * attachment;
          }
        }
        p.x += (targetX - p.x) * followEase;
        p.y += (targetY - p.y) * followEase;
      }
    };

    const frame = (now: number) => {
      if (!running) return;
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
      lastTime = now;
      step(dt);
      renderFrame();
      rafId = window.requestAnimationFrame(frame);
    };

    const start = () => {
      if (running || reducedMotion || hidden) return;
      running = true;
      lastTime = performance.now();
      rafId = window.requestAnimationFrame(frame);
    };

    const stop = () => {
      running = false;
      if (rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };

    const handlePointerMove = (event: PointerEvent) => {
      // No cursor on touch devices: let touch scrolling work normally.
      if (event.pointerType === "touch" || reducedMotion) return;
      if (!mouse.active) {
        mouse.x = event.clientX;
        mouse.y = event.clientY;
      }
      mouse.targetX = event.clientX;
      mouse.targetY = event.clientY;
      mouse.active = true;
    };

    const handlePointerOut = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      if (!event.relatedTarget) mouse.active = false;
    };

    const handleWindowBlur = () => {
      mouse.active = false;
    };

    const handleResize = () => {
      resize();
      if (reducedMotion) {
        drawStatic();
      } else if (!running) {
        renderFrame();
      }
    };

    const handleVisibilityChange = () => {
      hidden = document.hidden;
      if (hidden) {
        stop();
      } else {
        start();
      }
    };

    const handleMotionPreferenceChange = () => {
      reducedMotion = Boolean(motionQuery?.matches);
      if (reducedMotion) {
        stop();
        drawStatic();
      } else {
        mouse.strength = 0;
        start();
      }
    };

    // Theme switches (html.dark <-> html.light) swap the palette. Animated mode
    // picks it up on the next frame; static mode needs an explicit redraw.
    const themeObserver = new MutationObserver(() => {
      palette = readPalette();
      if (reducedMotion) drawStatic();
      else if (!running) renderFrame();
    });

    resize();
    if (reducedMotion) {
      drawStatic();
    } else {
      renderFrame();
      start();
    }

    window.addEventListener("resize", handleResize);
    window.addEventListener("pointermove", handlePointerMove, { passive: true });
    document.addEventListener("pointerout", handlePointerOut, { passive: true });
    window.addEventListener("blur", handleWindowBlur);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    motionQuery?.addEventListener?.("change", handleMotionPreferenceChange);
    themeObserver.observe(root, { attributes: true, attributeFilter: ["class"] });

    return () => {
      stop();
      themeObserver.disconnect();
      window.removeEventListener("resize", handleResize);
      window.removeEventListener("pointermove", handlePointerMove);
      document.removeEventListener("pointerout", handlePointerOut);
      window.removeEventListener("blur", handleWindowBlur);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      motionQuery?.removeEventListener?.("change", handleMotionPreferenceChange);
      particles = [];
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      data-testid="particle-background"
      className="particle-background pointer-events-none fixed inset-0 z-0 block h-full w-full"
    />
  );
};

export default ParticleBackground;
