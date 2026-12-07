/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        milk: "var(--bg)",
        card: "var(--card)",
        accent: "var(--accent)",
        mist: "var(--accent-soft)",
        ink: "var(--text)",
        mute: "var(--muted)",
      },
      fontFamily: {
        sans: ["Manrope", "system-ui", "sans-serif"],
      },
      boxShadow: {
        card: "0 10px 30px rgba(80, 38, 56, 0.06)",
      },
    },
  },
  plugins: [],
};
