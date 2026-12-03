/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#17243b',
        canvas: '#f5f7fb',
        brand: '#4f46e5',
      },
      boxShadow: {
        soft: '0 12px 40px -20px rgb(15 23 42 / 20%)',
      },
    },
  },
  plugins: [],
}
