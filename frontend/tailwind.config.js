/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        alabaster: "#FAF9F6",
        navy: "#1E293B",
        slateMuted: "#475569",
        sageBg: "#D1E7DD",
        sageText: "#065F46",
        amberBg: "#FEF3C7",
        amberText: "#92400E",
        coralBg: "#FFE4E6",
        coralText: "#9F1239",
        periwinkleBg: "#E0E7FF",
        periwinkleText: "#3730A3",
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "system-ui", "-apple-system", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};
