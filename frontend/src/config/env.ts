/** Public, non-secret frontend configuration loaded via Vite env variables. */
export const env = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000",
} as const;
