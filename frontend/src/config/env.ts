/** Public, non-secret frontend configuration loaded via Vite env variables. */
const rawApiBase = (import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000").trim();

export const env = {
  apiBaseUrl: rawApiBase.replace(/\/+$/, ""),
  sarvamAgentId: import.meta.env.VITE_SARVAM_AGENT_ID ?? "",
  sarvamWidgetUrl: import.meta.env.VITE_SARVAM_WIDGET_URL ?? "",
} as const;
