/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./static/js/**/*.js",
    "./accounts/**/*.py",
    "./finance/**/*.py",
    "./planning/**/*.py",
    "./dashboard/**/*.py",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Plus Jakarta Sans", "system-ui", "sans-serif"],
        display: ["Outfit", "Plus Jakarta Sans", "system-ui", "sans-serif"],
      },
      colors: {
        burgundy: { 950: "#450011", 900: "#5C0017", 800: "#800020", 700: "#9B1636" },
        ivory: "#FAF7F0",
        champagne: { 400: "#D9BF93", 500: "#C5A572", 600: "#A68552" },
      },
    },
  },
  plugins: [],
};
