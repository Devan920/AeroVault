/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        obsidian: {
          950: "#070b14",
          900: "#0b111e",
          850: "#101829",
          800: "#152035",
        },
        aero: {
          cyan: "#38bdf8",
          teal: "#2dd4bf",
          sky: "#60a5fa",
        },
      },
      boxShadow: {
        glass: "0 12px 40px -10px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.08)",
        "aero-glow": "0 8px 26px -6px rgba(56, 189, 248, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.35)",
      },
    },
  },
  plugins: [],
};
