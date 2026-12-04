import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
  // fs.allow: the SLO Lab reads the organisers' raw fixtures from ../fixtures (served as files).
  server: { port: 5173, fs: { allow: [path.resolve(__dirname, '..')] } },
})
