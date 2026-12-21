/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          'Plus Jakarta Sans',
          'Inter',
          'system-ui',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'sans-serif',
        ],
        serif: ['Newsreader', 'Georgia', 'Cambria', 'Times New Roman', 'serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        ink: {
          50: 'rgb(var(--tow-accent-50) / <alpha-value>)',
          100: 'rgb(var(--tow-accent-100) / <alpha-value>)',
          200: 'rgb(var(--tow-accent-200) / <alpha-value>)',
          300: 'rgb(var(--tow-accent-300) / <alpha-value>)',
          400: 'rgb(var(--tow-accent-400) / <alpha-value>)',
          600: 'rgb(var(--tow-accent-600) / <alpha-value>)',
          700: 'rgb(var(--tow-accent-700) / <alpha-value>)',
          800: 'rgb(var(--tow-ink-800) / <alpha-value>)',
          900: 'rgb(var(--tow-ink-900) / <alpha-value>)',
          950: 'rgb(var(--tow-ink-950) / <alpha-value>)',
        },
        paper: {
          50: 'rgb(var(--tow-light-50) / <alpha-value>)',
          100: 'rgb(var(--tow-light-100) / <alpha-value>)',
          200: 'rgb(var(--tow-light-200) / <alpha-value>)',
          300: 'rgb(var(--tow-light-300) / <alpha-value>)',
        },
        darkroom: {
          950: 'rgb(var(--tow-dark-950) / <alpha-value>)',
          900: 'rgb(var(--tow-dark-900) / <alpha-value>)',
          850: 'rgb(var(--tow-dark-850) / <alpha-value>)',
          800: 'rgb(var(--tow-dark-800) / <alpha-value>)',
          700: 'rgb(var(--tow-dark-700) / <alpha-value>)',
          600: 'rgb(var(--tow-dark-600) / <alpha-value>)',
          400: 'rgb(var(--tow-dark-400) / <alpha-value>)',
          300: 'rgb(var(--tow-dark-300) / <alpha-value>)',
          200: 'rgb(var(--tow-dark-200) / <alpha-value>)',
          100: 'rgb(var(--tow-dark-100) / <alpha-value>)',
        },
        cobalt: {
          50: 'rgb(var(--tow-accent-50) / <alpha-value>)',
          100: 'rgb(var(--tow-accent-100) / <alpha-value>)',
          200: 'rgb(var(--tow-accent-200) / <alpha-value>)',
          300: 'rgb(var(--tow-accent-300) / <alpha-value>)',
          400: 'rgb(var(--tow-accent-400) / <alpha-value>)',
          500: 'rgb(var(--tow-accent-500) / <alpha-value>)',
          600: 'rgb(var(--tow-accent-600) / <alpha-value>)',
          700: 'rgb(var(--tow-accent-700) / <alpha-value>)',
        },
      },
    },
  },
  plugins: [],
};
