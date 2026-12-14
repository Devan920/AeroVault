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
        canvas: "#0B0C0E",
        surface: "#13151A",
        surfaceHover: "#191C23",
        surfaceModal: "#161920",
        hairline: "#1F222A",
        ink: "#F0F2F5",
        inkMuted: "#8B92A0",
        inkSubtle: "#5C6270",
        accent: "#4F8BFF",
        accentHover: "#6297FF",
      },
    },
  },
  plugins: [],
};
