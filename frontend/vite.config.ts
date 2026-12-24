import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// strictPort: the backend only allows the frontend on 5173, so fail clearly instead of silently switching ports.
export default defineConfig({ plugins: [react(), tailwindcss()], server: { port: 5173, strictPort: true } });
