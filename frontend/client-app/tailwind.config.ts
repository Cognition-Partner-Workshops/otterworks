import type { Config } from "tailwindcss";

// Customer concept skin: atmosphere blue, sky-blue accent, open grotesque font.
const config: Config = {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    borderRadius: {
      none: "0",
      sm: "1px",
      DEFAULT: "2px",
      md: "2px",
      lg: "2px",
      xl: "2px",
      "2xl": "2px",
      "3xl": "2px",
      full: "9999px",
    },
    extend: {
      colors: {
        otter: {
          50: "#f2f2f5",
          100: "#e5e5ec",
          200: "#ccccd8",
          300: "#b3b3c5",
          400: "#66668b",
          500: "#333364",
          600: "#1e2f46",
          700: "#0d0d47",
          800: "#00003d",
          900: "#00003d",
        },
        accent: {
          400: "#7aa7ff",
          500: "#4181ff",
          600: "#3467cc",
        },
        link: "#3467cc",
        gray: { 500: "#4a4a78", 600: "#333364", 700: "#262657", 800: "#14144a", 900: "#00003d" },
      },
      fontSize: {
        xs: ["0.8125rem", { lineHeight: "1.125rem" }],
        sm: ["0.9375rem", { lineHeight: "1.375rem" }],
      },
      fontFamily: {
        sans: ['"Hanken Grotesk Variable"', '"Helvetica Neue"', "Helvetica", "Arial", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
