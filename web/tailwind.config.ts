import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#E8E8E8",
        shell: "#FBFBFB",
        surface: "#FFFFFF",
        ink: "#101010",
        muted: "#8B8B8B",
        line: "#ECECEC",
        accent: {
          DEFAULT: "#FF5A1F",
          soft: "#FFF1EA",
          dark: "#E64A12",
        },
        success: "#16A34A",
        danger: "#EF4444",
      },
      borderRadius: {
        card: "24px",
        pill: "999px",
        shell: "32px",
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,16,16,0.03), 0 4px 12px rgba(16,16,16,0.03), 0 12px 32px rgba(16,16,16,0.03)",
        float: "-4px 0 16px rgba(16,16,16,0.03), -16px 0 48px rgba(16,16,16,0.06)",
        rail: "0 2px 8px rgba(16,16,16,0.03), 0 12px 40px rgba(16,16,16,0.05)",
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "sans-serif",
        ],
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(10px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.45s ease-out both",
      },
    },
  },
  plugins: [],
};

export default config;
