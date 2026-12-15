import { useEffect, useState } from "react";
import { env } from "../config/env";

interface SamvaadCallRecord {
  call_id: string;
  caller_phone?: string;
  language?: string;
  duration_seconds?: number;
  interaction_transcript?: string;
  received_at?: string;
}

const STORAGE_KEY = "calldoc_sarvam_agent_id";

export function SarvamSamvaadPanel() {
  const [agentId, setAgentId] = useState<string>(() => {
    if (env.sarvamAgentId) return env.sarvamAgentId;
    try {
      return window.localStorage.getItem(STORAGE_KEY) ?? "";
    } catch {
      return "";
    }
  });
  const [recentCalls, setRecentCalls] = useState<SamvaadCallRecord[]>([]);
  const [widgetLoaded, setWidgetLoaded] = useState(false);
  const [copiedUrl, setCopiedUrl] = useState(false);

  const fetchCalls = async () => {
    try {
      const res = await fetch(`${env.apiBaseUrl}/api/v1/webhooks/sarvam/calls`);
      if (res.ok) {
        const body = (await res.json()) as { calls?: SamvaadCallRecord[] };
        setRecentCalls(body.calls ?? []);
      }
    } catch {
      // ignore offline backend during local static render
    }
  };

  useEffect(() => {
    void fetchCalls();
  }, []);

  useEffect(() => {
    const trimmed = agentId.trim();
    try {
      if (trimmed) {
        window.localStorage.setItem(STORAGE_KEY, trimmed);
      } else {
        window.localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // ignore storage failure
    }
  }, [agentId]);

  const loadWidget = () => {
    const scriptSrc = env.sarvamWidgetUrl.trim();
    if (!scriptSrc) return;
    if (document.querySelector(`script[src="${scriptSrc}"]`)) {
      setWidgetLoaded(true);
      return;
    }
    const script = document.createElement("script");
    script.src = scriptSrc;
    script.async = true;
    if (agentId.trim()) {
      script.setAttribute("data-agent-id", agentId.trim());
    }
    script.onload = () => setWidgetLoaded(true);
    document.body.appendChild(script);
  };

  const toolBase = `${env.apiBaseUrl}/api/v1/sarvam-tools`;

  const copyToolBase = async () => {
    try {
      await navigator.clipboard?.writeText(toolBase);
      setCopiedUrl(true);
      window.setTimeout(() => setCopiedUrl(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <section className="panel" aria-label="Sarvam Samvaad Inbuilt Voice AI" style={{ marginTop: "1rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
        <div>
          <h3 style={{ margin: 0 }}>Sarvam Inbuilt Voice AI (Samvaad) + C++ Engine</h3>
          <p className="muted-text" style={{ marginTop: "0.25rem", marginBottom: 0 }}>
            Uses Sarvam’s native noise cancellation, VAD, turn-taking, and streaming voice while every slot check, booking, reschedule, and cancel executes through <code>calldoc_cpp</code>.
          </p>
        </div>
        <span className="voice-nc-badge">C++ Engine Hooked · /api/v1/sarvam-tools</span>
      </div>

      <div style={{ marginTop: "1rem", display: "grid", gap: "0.75rem", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
        <div style={{ padding: "0.9rem", borderRadius: "12px", border: "1px solid var(--color-border)", background: "#faf9f5" }}>
          <strong style={{ fontSize: "0.92rem" }}>1. Samvaad Custom Tools Endpoint</strong>
          <p className="muted-text" style={{ fontSize: "0.84rem", margin: "0.35rem 0" }}>
            Point your Indus/Samvaad agent’s HTTP tools (<code>check-availability</code>, <code>book-appointment</code>, <code>reschedule-appointment</code>, <code>cancel-appointment</code>, <code>clinic-info</code>) to:
          </p>
          <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
            <code style={{ fontSize: "0.8rem", wordBreak: "break-all" }}>{toolBase}</code>
            <button type="button" className="btn-secondary" onClick={copyToolBase}>
              {copiedUrl ? "Copied!" : "Copy Base URL"}
            </button>
          </div>
        </div>

        <div style={{ padding: "0.9rem", borderRadius: "12px", border: "1px solid var(--color-border)", background: "#faf9f5" }}>
          <strong style={{ fontSize: "0.92rem" }}>2. Embed Samvaad Web Widget</strong>
          <p className="muted-text" style={{ fontSize: "0.84rem", margin: "0.35rem 0" }}>
            Set <code>VITE_SARVAM_WIDGET_URL</code> &amp; <code>VITE_SARVAM_AGENT_ID</code> (from Indus → Deploy with Code → Embed), or paste your Agent ID below:
          </p>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <input
              type="text"
              value={agentId}
              onChange={(e) => setAgentId(e.target.value)}
              placeholder="Samvaad Agent ID (optional)"
              aria-label="Samvaad Agent ID"
              style={{ flex: 1, minWidth: "160px" }}
            />
            {env.sarvamWidgetUrl && (
              <button type="button" className="btn-primary" onClick={loadWidget}>
                {widgetLoaded ? "Samvaad Widget Active" : "Launch Samvaad Widget"}
              </button>
            )}
          </div>
        </div>
      </div>

      <div style={{ marginTop: "1rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <strong style={{ fontSize: "0.92rem" }}>Post-Call Webhook Syncs (<code>/api/v1/webhooks/sarvam</code>)</strong>
          <button type="button" className="btn-secondary" onClick={fetchCalls}>
            Refresh Calls
          </button>
        </div>
        {recentCalls.length === 0 ? (
          <p className="muted-text" style={{ fontSize: "0.84rem", marginTop: "0.4rem", marginBottom: 0 }}>
            No Samvaad post-call webhook events recorded yet. Calls placed via Samvaad will appear here automatically.
          </p>
        ) : (
          <ul style={{ marginTop: "0.5rem", paddingLeft: "1.1rem", fontSize: "0.86rem" }}>
            {recentCalls.map((c) => (
              <li key={`${c.call_id}-${c.received_at}`} style={{ marginBottom: "0.35rem" }}>
                <strong>{c.call_id}</strong> ({c.language || "auto"}) — {c.interaction_transcript || "Call completed"}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
