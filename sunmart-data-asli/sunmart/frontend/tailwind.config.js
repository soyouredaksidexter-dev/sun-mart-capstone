/** Token desain diambil dari prototipe UI Sun Mart. */
/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "media",
  theme: {
    extend: {
      colors: {
        sidebar: "#14532D",
        accent: "#15803D",
        sun: "#FBBF24",
        mint: "#DCFCE7",
        page: "var(--bg)",
        card: "var(--card)",
        line: "var(--bd)",
        ink: "var(--tx)",
        muted: "var(--mu)",
        soft: "var(--soft)",
      },
      fontFamily: {
        head: ['"Plus Jakarta Sans"', "sans-serif"],
        sans: ["Inter", "sans-serif"],
        mono: ['"JetBrains Mono"', "monospace"],
      },
      borderRadius: { card: "16px" },
      boxShadow: { card: "var(--sh)" },
    },
  },
  plugins: [],
};
