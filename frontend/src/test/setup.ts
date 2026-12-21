import "@testing-library/jest-dom";

// jsdom has no 2D canvas backend; return null quietly so components that draw
// on a canvas (the particle backdrop) do not spam "Not implemented" errors.
// Dedicated canvas tests replace this prototype method with a fake recorder.
if (typeof HTMLCanvasElement !== "undefined") {
  HTMLCanvasElement.prototype.getContext = (() =>
    null) as unknown as typeof HTMLCanvasElement.prototype.getContext;
}

// Route effects call window.scrollTo when changing pages; jsdom does not
// implement it, so keep test output clean with a no-op.
if (typeof window !== "undefined") {
  window.scrollTo = (() => {}) as unknown as typeof window.scrollTo;
}
