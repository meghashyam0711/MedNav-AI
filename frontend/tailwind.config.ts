import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: {
          950: "#070b14",
          900: "#0b1220",
          850: "#111a27",
          800: "#172232",
          700: "#243041",
          600: "#334155",
        },
        accent: {
          DEFAULT: "#22d3ee",
          muted: "#0e7490",
        },
        // Phase 3 human-centred palette
        mn: {
          ivory: "#F5F2EB",
          stone: "#DDD8CE",
          sage: "#A6B1A6",
          teal: "#476B68",
          charcoal: "#333C3A",
          terracotta: "#C68D62",
          paper: "#FBFAF6",
        },
      },
      fontFamily: {
        sans: ["ui-sans-serif", "system-ui", "Segoe UI", "Roboto", "Helvetica", "Arial"],
        mono: ["ui-monospace", "SFMono-Regular", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
