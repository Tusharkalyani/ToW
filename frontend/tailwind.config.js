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
          50: '#f3f6fb',
          100: '#e4ebf5',
          200: '#c5d2e8',
          400: '#6482b3',
          600: '#244577',
          700: '#1b365d',
          800: '#142947',
          900: '#0d1b31',
        },
        paper: {
          50: '#fcfaf5',
          100: '#f5f1e8',
          200: '#eae3d4',
          300: '#dad1bd',
        },
        darkroom: {
          950: '#0b0d12',
          900: '#0f1218',
          850: '#141821',
          800: '#1a1f2b',
          700: '#262d3d',
          600: '#374157',
          400: '#949eb2',
          300: '#b8c0cf',
          100: '#f3efe6',
        },
        vermilion: {
          50: '#fdf3ef',
          100: '#fbe2d6',
          200: '#f3c1ab',
          500: '#c85a32',
          600: '#b84a27',
          700: '#94381c',
        },
        cobalt: {
          300: '#9dbbff',
          400: '#76a2ff',
          500: '#5c8df6',
          600: '#3b6fe0',
        },
      },
    },
  },
  plugins: [],
};
