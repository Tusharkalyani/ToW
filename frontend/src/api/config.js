/**
 * Centralized backend API base URL.
 * - Set `VITE_API_URL` in Vercel (e.g., https://<your-space>.hf.space, no trailing slash).
 * - Defaults to `http://localhost:8000` for local development.
 */
export const API_BASE_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");
