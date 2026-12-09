import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { PhoneIcon, ShieldCheckIcon } from "../components/Icons";
import { env } from "../config/env";
import { DEMO_CLINIC } from "../data/mockClinicData";

type CallStatus = "idle" | "connecting" | "speaking" | "listening" | "ended" | "error";

const TARGET_SAMPLE_RATE = 8000;
const CHUNK_SAMPLES = 1600; // 3200 bytes (200 ms @ 8 kHz, 16-bit mono PCM)

export function downsampleFloat32ToInt16(
  input: Float32Array,
  inputRate: number,
  targetRate = TARGET_SAMPLE_RATE,
): Int16Array {
  if (input.length === 0) return new Int16Array(0);
  if (inputRate <= targetRate) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i += 1) {
      const clamped = Math.max(-1, Math.min(1, input[i]));
      out[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    }
    return out;
  }

  const ratio = inputRate / targetRate;
  const outLength = Math.floor(input.length / ratio);
  const out = new Int16Array(outLength);

  let offsetBuffer = 0;
  for (let i = 0; i < outLength; i += 1) {
    const nextOffset = Math.min(input.length, Math.round((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = offsetBuffer; j < nextOffset; j += 1) {
      sum += input[j];
      count += 1;
    }
    const sample = count > 0 ? sum / count : 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    out[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    offsetBuffer = nextOffset;
  }
  return out;
}

export function int16ToBase64(samples: Int16Array): string {
  const bytes = new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

export function base64ToFloat32(b64: string): Float32Array {
  const binary = atob(b64);
  const byteLen = binary.length - (binary.length % 2);
  const out = new Float32Array(byteLen / 2);
  for (let i = 0; i < byteLen; i += 2) {
    const lo = binary.charCodeAt(i);
    const hi = binary.charCodeAt(i + 1);
    let val = (hi << 8) | lo;
    if (val >= 0x8000) val -= 0x10000;
    out[i / 2] = val / 32768;
  }
  return out;
}

export function VoiceCallPage() {
  const [status, setStatus] = useState<CallStatus>("idle");
  const [muted, setMuted] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [packetsSent, setPacketsSent] = useState(0);
  const [packetsReceived, setPacketsReceived] = useState(0);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const activeSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const nextPlayTimeRef = useRef(0);
  const aiSpeakingUntilRef = useRef(0);
  const pendingSamplesRef = useRef<number[]>([]);
  const streamSidRef = useRef("web-stream-1");
  const mutedRef = useRef(false);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  const cleanupMedia = () => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // Ignore already-stopped nodes
      }
    }
    activeSourcesRef.current.clear();

    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current.onaudioprocess = null;
      processorRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close();
      audioCtxRef.current = null;
    }
    pendingSamplesRef.current = [];
    setMicLevel(0);
  };

  const endCall = () => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ event: "stop", stream_sid: streamSidRef.current }));
      ws.close();
    }
    wsRef.current = null;
    cleanupMedia();
    setStatus("ended");
  };

  useEffect(() => {
    return () => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close();
      }
      cleanupMedia();
    };
  }, []);

  const scheduleInboundAudio = (payloadB64: string) => {
    const ctx = audioCtxRef.current;
    if (!ctx) return;
    const samples = base64ToFloat32(payloadB64);
    if (samples.length === 0) return;

    const buffer = ctx.createBuffer(1, samples.length, TARGET_SAMPLE_RATE);
    buffer.getChannelData(0).set(samples);

    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);

    const startAt = Math.max(ctx.currentTime + 0.02, nextPlayTimeRef.current);
    source.start(startAt);
    nextPlayTimeRef.current = startAt + buffer.duration;
    aiSpeakingUntilRef.current = performance.now() + (nextPlayTimeRef.current - ctx.currentTime) * 1000 + 250;

    setStatus("speaking");
    activeSourcesRef.current.add(source);
    source.onended = () => {
      activeSourcesRef.current.delete(source);
      if (activeSourcesRef.current.size === 0 && wsRef.current?.readyState === WebSocket.OPEN) {
        setStatus("listening");
      }
    };
  };

  const startCall = async () => {
    setErrorMsg(null);
    setPacketsSent(0);
    setPacketsReceived(0);
    setStatus("connecting");

    try {
      const mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = mediaStream;

      const ctx = new AudioContext();
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
      audioCtxRef.current = ctx;
      nextPlayTimeRef.current = ctx.currentTime;

      const callSid = `web-call-${Date.now()}`;
      const streamSid = `web-stream-${Date.now()}`;
      streamSidRef.current = streamSid;

      const wsUrl = `${env.apiBaseUrl.replace(/^http/i, "ws")}/ws/exotel`;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        ws.send(JSON.stringify({ event: "connected" }));
        ws.send(
          JSON.stringify({
            event: "start",
            stream_sid: streamSid,
            start: { call_sid: callSid, stream_sid: streamSid },
          }),
        );
        setStatus("listening");
      };

      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(String(evt.data));
          if (data.event === "media" && data.media?.payload) {
            setPacketsReceived((n) => n + 1);
            scheduleInboundAudio(data.media.payload);
          }
        } catch {
          // Ignore non-JSON frames
        }
      };

      ws.onerror = () => {
        setErrorMsg(`Could not connect to voice WebSocket at ${wsUrl}. Make sure FastAPI is running on port 8000.`);
        setStatus("error");
        cleanupMedia();
      };

      ws.onclose = () => {
        cleanupMedia();
        setStatus((prev) => (prev === "error" ? "error" : "ended"));
      };

      const sourceNode = ctx.createMediaStreamSource(mediaStream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      const silentSink = ctx.createGain();
      silentSink.gain.value = 0;

      processor.onaudioprocess = (event) => {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;

        const input = event.inputBuffer.getChannelData(0);
        let peak = 0;
        for (let i = 0; i < input.length; i += 1) {
          const abs = Math.abs(input[i]);
          if (abs > peak) peak = abs;
        }
        setMicLevel(Math.min(100, Math.round(peak * 180)));

        // Pause mic transmission while AI TTS is speaking (prevents speaker feedback)
        if (mutedRef.current || performance.now() < aiSpeakingUntilRef.current) {
          return;
        }

        const pcm8k = downsampleFloat32ToInt16(input, ctx.sampleRate, TARGET_SAMPLE_RATE);
        for (let i = 0; i < pcm8k.length; i += 1) {
          pendingSamplesRef.current.push(pcm8k[i]);
        }

        while (pendingSamplesRef.current.length >= CHUNK_SAMPLES) {
          const chunkArr = Int16Array.from(pendingSamplesRef.current.splice(0, CHUNK_SAMPLES));
          wsRef.current.send(
            JSON.stringify({
              event: "media",
              stream_sid: streamSid,
              media: { payload: int16ToBase64(chunkArr) },
            }),
          );
          setPacketsSent((n) => n + 1);
        }
      };

      sourceNode.connect(processor);
      processor.connect(silentSink);
      silentSink.connect(ctx.destination);
      processorRef.current = processor;
    } catch (err) {
      cleanupMedia();
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Microphone access was denied or unavailable.",
      );
      setStatus("error");
    }
  };

  const sendTurnNow = () => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    if (pendingSamplesRef.current.length > 0) {
      const remaining = Int16Array.from(pendingSamplesRef.current.splice(0));
      ws.send(
        JSON.stringify({
          event: "media",
          stream_sid: streamSidRef.current,
          media: { payload: int16ToBase64(remaining) },
        }),
      );
    }
    ws.send(JSON.stringify({ event: "mark", stream_sid: streamSidRef.current }));
  };

  const isActive = status === "connecting" || status === "speaking" || status === "listening";

  const statusLabel: Record<CallStatus, string> = {
    idle: "Ready to connect",
    connecting: "Connecting to CallDoc Voice AI...",
    speaking: "AI receptionist is speaking...",
    listening: "Listening — speak naturally now",
    ended: "Call ended",
    error: "Connection error",
  };

  return (
    <div className="dashboard-container">
      <div className="workspace-header">
        <div>
          <h1>Live Voice Call</h1>
          <p className="muted-text">
            Speak directly to {DEMO_CLINIC.name} ({DEMO_CLINIC.doctorName}) over the live Exotel WebSocket + Sarvam AI pipeline.
          </p>
        </div>
        <span className="demo-pill">{statusLabel[status]}</span>
      </div>

      <section className="panel" aria-label="Browser voice call controls">
        <div className="hero-actions" style={{ marginTop: 0 }}>
          {!isActive ? (
            <button type="button" className="btn-primary" onClick={startCall}>
              <PhoneIcon />
              <span>Start Voice Call</span>
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setMuted((m) => !m)}
              >
                {muted ? "Unmute Mic" : "Mute Mic"}
              </button>
              <button type="button" className="btn-secondary" onClick={sendTurnNow}>
                Finish Turn Now
              </button>
              <button type="button" className="btn-primary" onClick={endCall}>
                End Call
              </button>
            </>
          )}
          <Link className="btn-secondary" to="/dashboard">
            View Bookings on Dashboard
          </Link>
        </div>

        {isActive && (
          <div style={{ marginTop: "1rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.85rem", marginBottom: "0.35rem" }}>
              <span>Microphone level {muted ? "(Muted)" : status === "speaking" ? "(Paused while AI speaks)" : ""}</span>
              <span>Sent: {packetsSent} frames · Received: {packetsReceived} frames</span>
            </div>
            <div
              style={{
                height: "10px",
                borderRadius: "999px",
                background: "#e4eff0",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  height: "100%",
                  width: `${muted || status === "speaking" ? 0 : micLevel}%`,
                  background: "var(--color-primary)",
                  transition: "width 80ms linear",
                }}
              />
            </div>
          </div>
        )}

        {errorMsg && (
          <p role="alert" style={{ color: "#b42318", marginTop: "1rem", fontWeight: 600 }}>
            {errorMsg}
          </p>
        )}

        <ul className="trust-list" style={{ marginTop: "1.25rem" }}>
          <li>
            <ShieldCheckIcon />
            <span>Try saying: “Book an appointment tomorrow at 11 AM. My name is Asha Sharma, phone 9876543210.” then confirm “Yes”.</span>
          </li>
          <li>
            <PhoneIcon />
            <span>Pause ~1 second after speaking (or click “Finish Turn Now”) so the receptionist responds immediately.</span>
          </li>
        </ul>
      </section>
    </div>
  );
}
