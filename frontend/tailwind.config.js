/** @type {import('tailwindcss').Config} */
// Colours are semantic tokens defined as CSS variables in src/index.css
// (light + dark), from the ui-ux-pro-max "Organic Biophilic" direction:
// earth green + harvest gold, high-contrast text for outdoor use.
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "media",
  theme: {
    extend: {
      colors: {
        bg: token("bg"),
        surface: token("surface"),
        ink: token("ink"),
        muted: token("muted"),
        line: token("line"),
        primary: token("primary"),
        "on-primary": token("on-primary"),
        "primary-soft": token("primary-soft"),
        accent: token("accent"),
        "on-accent": token("on-accent"),
        safe: token("safe"),
        "safe-soft": token("safe-soft"),
        watch: token("watch"),
        "watch-soft": token("watch-soft"),
        danger: token("danger"),
        "danger-soft": token("danger-soft"),
      },
      fontFamily: {
        sans: ['"Noto Sans"', '"Noto Sans Tamil"', "system-ui", "sans-serif"],
      },
      fontSize: {
        base: ["1.0625rem", { lineHeight: "1.6" }], // 17px body
      },
      borderRadius: { card: "1.25rem" },
      boxShadow: { card: "0 1px 2px rgb(20 40 20 / 0.06), 0 4px 16px rgb(20 40 20 / 0.06)" },
    },
  },
  plugins: [],
};
