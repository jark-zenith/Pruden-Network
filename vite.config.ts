import process from 'node:process'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // '/' when served by the PRUDEN core; the GitHub Pages workflow sets VITE_BASE=/Pruden-Network/
  base: process.env.VITE_BASE || '/',
})
