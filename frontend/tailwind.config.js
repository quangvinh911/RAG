/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        darkBg: '#090a0f',
        cardBg: 'rgba(20, 22, 33, 0.65)',
        borderBg: 'rgba(255, 255, 255, 0.08)',
        primaryGlow: '#6366f1',
        secondaryGlow: '#3b82f6',
      },
    },
  },
  plugins: [],
}
