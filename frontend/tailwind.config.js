export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#f6eee4",
        ink: "#24170f",
        muted: "#6c5d51",
        accent: { DEFAULT: "#b86436", deep: "#8f4a23" },
      },
      fontFamily: {
        sans: ['"Sora"', '"Segoe UI"', "sans-serif"],
        serif: ['"Cormorant Garamond"', "serif"],
      },
      boxShadow: {
        panel: "0 28px 70px rgba(89, 56, 28, 0.12)",
        card: "0 14px 40px rgba(77, 52, 26, 0.1)",
        glass: "0 10px 28px rgba(80, 56, 31, 0.08)",
      },
      borderRadius: {
        "4xl": "2rem",
      },
      animation: {
        "panel-in": "panel-in 420ms ease both",
        "card-in": "card-in 500ms ease both",
      },
      keyframes: {
        "panel-in": {
          from: { opacity: "0", transform: "translateY(12px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "card-in": {
          from: { opacity: "0", transform: "translateY(18px) scale(0.97)" },
          to: { opacity: "1", transform: "translateY(0) scale(1)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
      },
    },
  },
  plugins: [],
};
