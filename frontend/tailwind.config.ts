import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Segoe UI Variable Text",
          "Segoe UI",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Roboto",
          "sans-serif",
        ],
        mono: ["Cascadia Mono", "Consolas", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        downly: {
          bg: "rgb(var(--downly-bg-rgb) / <alpha-value>)",
          bgSecondary: "rgb(var(--downly-bg-secondary-rgb) / <alpha-value>)",
          card: "rgb(var(--downly-card-rgb) / <alpha-value>)",
          cardHover: "rgb(var(--downly-card-hover-rgb) / <alpha-value>)",
          accent: "rgb(var(--downly-accent-rgb) / <alpha-value>)",
          accent2: "rgb(var(--downly-accent-2-rgb) / <alpha-value>)",
          cyan: "rgb(var(--downly-cyan-rgb) / <alpha-value>)",
          text: "rgb(var(--downly-text-rgb) / <alpha-value>)",
          textSecondary: "rgb(var(--downly-text-secondary-rgb) / <alpha-value>)",
          border: "rgb(var(--downly-border-rgb) / <alpha-value>)",
          borderSoft: "var(--downly-border-soft)",
        },
      },
      boxShadow: {
        "downly-glow": "0 18px 48px -18px rgba(124, 92, 252, 0.55)",
        "downly-card": "0 1px 0 0 rgba(255,255,255,0.05) inset, 0 30px 60px -36px rgba(0,0,0,0.75)",
        "downly-soft": "0 14px 36px -24px rgba(8, 12, 28, 0.35)",
      },
    },
  },
  plugins: [],
} satisfies Config;
