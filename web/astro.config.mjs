import { defineConfig } from 'astro/config'
import vue from '@astrojs/vue'

// Static output. Every number on the page comes from the Python API at runtime,
// so there is nothing to server-render and nothing to deploy but files.
export default defineConfig({
  integrations: [vue()],
  // The floating dev toolbar overlaps the chart headers and adds nothing here.
  devToolbar: { enabled: false },
  server: { port: 4321 },
  vite: {
    // The API URL is the only thing the frontend needs to know about the backend.
    define: { 'import.meta.env.PUBLIC_API_URL': JSON.stringify(process.env.PUBLIC_API_URL ?? 'http://127.0.0.1:8787') },
  },
})
