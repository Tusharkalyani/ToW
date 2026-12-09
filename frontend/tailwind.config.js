/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        ink: {
          50: '#f4f6fa',
          100: '#e6ebf3',
          200: '#c7d3e6',
          600: '#2b4c7e',
          700: '#1f3a63',
          800: '#172b4a',
          900: '#101d33',
        },
        paper: {
          50: '#fdfcf9',
          100: '#f8f6f0',
          200: '#efece3',
          300: '#e2ddd0',
        },
      },
    },
  },
  plugins: [],
};
