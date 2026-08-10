/** @type {import('tailwindcss').Config} */
import { palette } from './src/styles/theme.ts'

export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        // Deep navy base — single source: frontend/src/styles/theme.ts
        navy: palette.navy,
        amber: palette.amber,
        red: palette.red,
        teal: palette.teal,
        cyan: palette.cyan,
        severity: palette.severity,
      },
      fontFamily: {
        sans: [
          'system-ui',
          '-apple-system',
          'Segoe UI',
          'Roboto',
          'Helvetica Neue',
          'Arial',
          'sans-serif',
        ],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      boxShadow: {
        panel: '0 1px 3px 0 rgb(2 6 23 / 0.4), 0 1px 2px -1px rgb(2 6 23 / 0.4)',
        'panel-hover': '0 4px 12px 0 rgb(2 6 23 / 0.5)',
        glow: '0 0 0 1px rgb(251 191 36 / 0.25), 0 0 16px rgb(251 191 36 / 0.15)',
      },
    },
  },
  plugins: [],
}