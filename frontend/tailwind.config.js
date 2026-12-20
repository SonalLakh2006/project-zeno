/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["'Plus Jakarta Sans'", "'Inter'", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "monospace"],
      },
      colors: {
        zeno: {
          bg: "rgb(var(--zeno-bg-rgb) / <alpha-value>)",
          surface: "rgb(var(--zeno-surface-rgb) / <alpha-value>)",
          elevated: "rgb(var(--zeno-elevated-rgb) / <alpha-value>)",
          border: "rgb(var(--zeno-border-rgb) / <alpha-value>)",
          ink: "rgb(var(--zeno-ink-rgb) / <alpha-value>)",
          muted: "rgb(var(--zeno-muted-rgb) / <alpha-value>)",
          accent: "rgb(var(--zeno-accent-rgb) / <alpha-value>)",
          "accent-soft": "var(--zeno-accent-soft)",
          teal: "rgb(var(--zeno-teal-rgb) / <alpha-value>)",
          amber: "rgb(var(--zeno-amber-rgb) / <alpha-value>)",
          rose: "rgb(var(--zeno-rose-rgb) / <alpha-value>)",
        },
      },
    },
  },
  plugins: [],
};
