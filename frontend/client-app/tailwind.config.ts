import type { Config } from "tailwindcss";

// Customer concept skin: near-black text, red actions, Poppins headlines, Source Sans body.
const config: Config = {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    borderRadius: {
      none: "0",
      sm: "2px",
      DEFAULT: "4px",
      md: "6px",
      lg: "6px",
      xl: "8px",
      "2xl": "8px",
      "3xl": "8px",
      full: "9999px",
    },
    extend: {
      colors: {
        otter: {
          50: "#f7f7f7",
          100: "#f3f2f2",
          200: "#e8e6e6",
          300: "#c5c0c0",
          400: "#8a8181",
          500: "#6b6060",
          600: "#504343",
          700: "#332626",
          800: "#150404",
          900: "#150404",
        },
        accent: {
          400: "#e05252",
          500: "#cc0000",
          600: "#8b0809",
        },
        link: "#0070bc",
      },
      fontFamily: {
        sans: ['"Source Sans 3"', '"Source Sans Pro"', "Arial", "sans-serif"],
        display: ["Poppins", '"Source Sans 3"', "Arial", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
