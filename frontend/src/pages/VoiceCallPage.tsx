import { useCallback, useEffect, useRef, useState } from "react";
import { AcousticHalo } from "../components/AcousticHalo";
import { BookingReceiptCard, type BookingReceipt } from "../components/BookingReceiptCard";
import { PhoneIcon, ShieldCheckIcon } from "../components/Icons";
import { ThinkingOrb, type OrbState } from "../components/ThinkingOrb";
import { env } from "../config/env";
import { DEMO_CLINIC } from "../data/mockClinicData";
import { AdaptiveNoiseGate, createVoiceFilterChain } from "../utils/audioNoiseFilter";

type CallStatus =
  | "idle"
  | "connecting"
  | "listening"
  | "thinking"
  | "speaking"
  | "ended"
  | "error";

type TurnSpeedMode = "fast" | "balanced" | "manual";
type EngineMode = "local" | "samvaad";

interface TranscriptEntry {
  id: string;
  role: "user" | "assistant";
  text: string;
  pendingConfirmation?: boolean;
  escalated?: boolean;
}

interface SamvaadAgentHandle {
  start: () => Promise<void>;
  stop: () => Promise<void>;
  waitForConnect: (timeout?: number) => Promise<boolean>;
  sendText: (text: string) => Promise<void>;
  mute: () => void;
  unmute: () => void;
}

const FLUSH_MS_BY_SPEED: Record<TurnSpeedMode, number> = {
  fast: 1100,
  balanced: 1800,
  manual: 15000,
};

const CAPTURE_SAMPLE_RATE = 16000;
const PLAYBACK_SAMPLE_RATE = 8000;
const CHUNK_SAMPLES = 1920; // 120 ms @ 16 kHz

const LS_ORG_KEY = "calldoc_sarvam_org_id";
const LS_WS_KEY = "calldoc_sarvam_workspace_id";
const LS_APP_KEY = "calldoc_sarvam_app_id";

function readStorage(key: string, fallback = ""): string {
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function writeStorage(key: string, val: string): void {
  try {
    if (val.trim()) window.localStorage.setItem(key, val.trim());
  } catch {
    // ignore storage limits
  }
}

export function downsampleFloat32ToInt16(
  input: Float32Array,
  inputRate: number,
  targetRate = CAPTURE_SAMPLE_RATE,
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
  const [typedTurn, setTypedTurn] = useState("");
  const [turnSpeed, setTurnSpeed] = useState<TurnSpeedMode>("balanced");
  const [transcripts, setTranscripts] = useState<TranscriptEntry[]>([]);
  const [bookingReceipt, setBookingReceipt] = useState<BookingReceipt | null>(null);
  const [checkingReceipt, setCheckingReceipt] = useState(false);
  const [voiceActive, setVoiceActive] = useState(false);
  const [suppressedDb, setSuppressedDb] = useState(0);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);

  const [engineMode, setEngineMode] = useState<EngineMode>("local");
  const [samvaadConfigured, setSamvaadConfigured] = useState(false);
  const [samvaadOrgId, setSamvaadOrgId] = useState(() => readStorage(LS_ORG_KEY, ""));
  const [samvaadWorkspaceId, setSamvaadWorkspaceId] = useState(() => readStorage(LS_WS_KEY, ""));
  const [samvaadAppId, setSamvaadAppId] = useState(() =>
    readStorage(LS_APP_KEY, "Conversatio-8eea4363-2ed3"),
  );
  const [showSamvaadConfig, setShowSamvaadConfig] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const samvaadAgentRef = useRef<SamvaadAgentHandle | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const filterCleanupRef = useRef<(() => void) | null>(null);
  const noiseGateRef = useRef<AdaptiveNoiseGate | null>(null);
  const hadSpeechThisTurnRef = useRef(false);
  const lastVoiceAtRef = useRef(0);
  const turnSpeedRef = useRef<TurnSpeedMode>("balanced");
  const activeSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set());
  const nextPlayTimeRef = useRef(0);
  const aiSpeakingUntilRef = useRef(0);
  const pendingSamplesRef = useRef<number[]>([]);
  const streamSidRef = useRef("web-stream-1");
  const mutedRef = useRef(false);
  const callStartedAtRef = useRef<string | null>(null);
  const receiptPollTimerRef = useRef<number | null>(null);
  const autoEndTimersRef = useRef<number[]>([]);
  const logEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    turnSpeedRef.current = turnSpeed;
  }, [turnSpeed]);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    logEndRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [transcripts, status]);

  useEffect(() => {
    writeStorage(LS_ORG_KEY, samvaadOrgId);
  }, [samvaadOrgId]);

  useEffect(() => {
    writeStorage(LS_WS_KEY, samvaadWorkspaceId);
  }, [samvaadWorkspaceId]);

  useEffect(() => {
    writeStorage(LS_APP_KEY, samvaadAppId);
  }, [samvaadAppId]);

  useEffect(() => {
    let active = true;
    const loadSarvamConfig = async () => {
      try {
        const res = await fetch(`${env.apiBaseUrl}/api/v1/sarvam-proxy/config`);
        if (!res.ok || !active) return;
        const body = (await res.json()) as {
          configured?: boolean;
          orgId?: string;
          workspaceId?: string;
          appId?: string;
        };
        if (!active) return;
        setSamvaadConfigured(Boolean(body.configured));
        const org = body.orgId || readStorage(LS_ORG_KEY, "");
        const ws = body.workspaceId || readStorage(LS_WS_KEY, "");
        const app = body.appId || readStorage(LS_APP_KEY, "Conversatio-8eea4363-2ed3");
        if (body.orgId) setSamvaadOrgId(body.orgId);
        if (body.workspaceId) setSamvaadWorkspaceId(body.workspaceId);
        if (body.appId) setSamvaadAppId(body.appId);
        if (body.configured && org && ws && app) {
          setEngineMode("samvaad");
        }
      } catch {
        // Offline or unit test mock — keep local fallback cleanly
      }
    };
    void loadSarvamConfig();
    return () => {
      active = false;
    };
  }, []);

  const fetchLatestReceiptFromDb = useCallback(async (showSpinner = false) => {
    if (showSpinner) setCheckingReceipt(true);
    try {
      const qs = new URLSearchParams();
      if (callStartedAtRef.current) {
        qs.set("since", callStartedAtRef.current);
      }
      const res = await fetch(
        `${env.apiBaseUrl}/api/v1/sarvam-tools/latest-receipt${qs.toString() ? `?${qs.toString()}` : ""}`,
      );
      if (!res.ok) return null;
      const body = (await res.json()) as { found?: boolean; receipt?: BookingReceipt | null };
      if (body.found && body.receipt) {
        setBookingReceipt(body.receipt);
        return body.receipt;
      }
    } catch {
      // Ignore offline errors
    } finally {
      if (showSpinner) setCheckingReceipt(false);
    }
    return null;
  }, []);

  const stopReceiptPolling = useCallback(() => {
    if (receiptPollTimerRef.current !== null) {
      window.clearInterval(receiptPollTimerRef.current);
      receiptPollTimerRef.current = null;
    }
  }, []);

  const stopAiPlayback = () => {
    for (const src of activeSourcesRef.current) {
      try {
        src.stop();
      } catch {
        // Ignore already-stopped nodes
      }
    }
    activeSourcesRef.current.clear();
    if (audioCtxRef.current) {
      nextPlayTimeRef.current = audioCtxRef.current.currentTime;
    }
    aiSpeakingUntilRef.current = 0;
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      setStatus("listening");
    }
  };

  const cleanupMedia = useCallback(() => {
    stopAiPlayback();

    if (filterCleanupRef.current) {
      filterCleanupRef.current();
      filterCleanupRef.current = null;
    }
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
    noiseGateRef.current = null;
    hadSpeechThisTurnRef.current = false;
    lastVoiceAtRef.current = 0;
    pendingSamplesRef.current = [];
    setMicLevel(0);
    setVoiceActive(false);
    setSuppressedDb(0);
  }, []);

  const endCall = useCallback(async () => {
    stopReceiptPolling();
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ event: "stop", stream_sid: streamSidRef.current }));
      ws.close();
    }
    wsRef.current = null;

    if (samvaadAgentRef.current) {
      try {
        await samvaadAgentRef.current.stop();
      } catch {
        // ignore stop errors
      }
      samvaadAgentRef.current = null;
    }

    cleanupMedia();
    setStatus("ended");

    // Fetch confirmed booking receipt from database after conversation ends
    const found = await fetchLatestReceiptFromDb(true);
    if (!found && callStartedAtRef.current) {
      const retryTimer = window.setTimeout(() => {
        void fetchLatestReceiptFromDb(false);
      }, 900);
      autoEndTimersRef.current.push(retryTimer);
    }
  }, [cleanupMedia, fetchLatestReceiptFromDb, stopReceiptPolling]);

  useEffect(() => {
    return () => {
      stopReceiptPolling();
      autoEndTimersRef.current.forEach((t) => window.clearTimeout(t));
      autoEndTimersRef.current = [];
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close();
      }
      if (samvaadAgentRef.current) {
        void samvaadAgentRef.current.stop().catch(() => {});
      }
      cleanupMedia();
    };
  }, [cleanupMedia, stopReceiptPolling]);

  const appendTranscript = useCallback((role: "user" | "assistant", text: string, extra?: Partial<TranscriptEntry>) => {
    const clean = text.trim();
    if (!clean) return;
    setTranscripts((prev) => [
      ...prev,
      {
        id: `${Date.now()}-${prev.length}`,
        role,
        text: clean,
        ...extra,
      },
    ]);
  }, []);

  const scheduleInboundAudio = (payloadB64: string) => {
    const ctx = audioCtxRef.current;
    if (!ctx) return;
    const samples = base64ToFloat32(payloadB64);
    if (samples.length === 0) return;

    const buffer = ctx.createBuffer(1, samples.length, PLAYBACK_SAMPLE_RATE);
    buffer.getChannelData(0).set(samples);

    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);

    const startAt = Math.max(ctx.currentTime + 0.02, nextPlayTimeRef.current);
    source.start(startAt);
    nextPlayTimeRef.current = startAt + buffer.duration;
    aiSpeakingUntilRef.current =
      performance.now() + (nextPlayTimeRef.current - ctx.currentTime) * 1000 + 80;

    setStatus("speaking");
    activeSourcesRef.current.add(source);
    source.onended = () => {
      activeSourcesRef.current.delete(source);
      if (activeSourcesRef.current.size === 0 && wsRef.current?.readyState === WebSocket.OPEN) {
        setStatus("listening");
      }
    };
  };

  const startSamvaadCall = async () => {
    if (!samvaadOrgId.trim() || !samvaadWorkspaceId.trim() || !samvaadAppId.trim()) {
      setShowSamvaadConfig(true);
      setErrorMsg(
        "Enter your Sarvam Org ID and Workspace ID (from indus.sarvam.ai Settings / URL) to connect directly to Sarvam Samvaad, or switch to Built-in 16 kHz Voice AI.",
      );
      return;
    }
    setErrorMsg(null);
    setTranscripts([]);
    setBookingReceipt(null);
    setMuted(false);
    callStartedAtRef.current = new Date().toISOString();
    setStatus("connecting");

    try {
      const { ConversationAgent, BrowserAudioInterface, InteractionType, AgentState } =
        await import("sarvam-conv-ai-sdk/browser");

      const audioInterface = new BrowserAudioInterface();
      const agent = new ConversationAgent({
        apiKey: "server-proxied",
        platform: "browser",
        baseUrl: `${env.apiBaseUrl.replace(/\/$/, "")}/api/v1/sarvam-proxy/`,
        config: {
          user_identifier_type: "custom",
          user_identifier: `calldoc-web-${Date.now()}`,
          org_id: samvaadOrgId.trim(),
          workspace_id: samvaadWorkspaceId.trim(),
          app_id: samvaadAppId.trim(),
          interaction_type: InteractionType.CALL,
          input_sample_rate: 16000,
          output_sample_rate: 16000,
        },
        audioInterface,
        stateCallback: (nextState) => {
          if (nextState === AgentState.CONNECTING || nextState === AgentState.CONNECTED) {
            setStatus("connecting");
          } else if (nextState === AgentState.LISTENING) {
            setStatus("listening");
          } else if (nextState === AgentState.SPEAKING) {
            setStatus("speaking");
          } else if (nextState === AgentState.ERROR) {
            setStatus("error");
          }
        },
        audioLevelCallback: (level) => {
          const scaled = Math.min(100, Math.round((level.rms || 0) * 280));
          setMicLevel(scaled);
          if (level.direction === "input") {
            setVoiceActive(scaled > 8);
          }
        },
        transcriptCallback: async (msg) => {
          const maybeText =
            (msg as { user_transcript?: string; text?: string }).user_transcript ||
            (msg as { text?: string }).text ||
            "";
          if (maybeText) appendTranscript("user", maybeText);
        },
        textCallback: async (msg) => {
          const maybeText = (msg as { text?: string }).text || "";
          if (maybeText) appendTranscript("assistant", maybeText);
        },
        eventCallback: async (event) => {
          const evtType = String((event as { type?: string }).type || "");
          if (evtType === "server.event.user_speech_end") {
            setStatus("thinking");
          } else if (evtType === "server.event.tool_call" || evtType === "server.event.variable_update") {
            void fetchLatestReceiptFromDb(false);
          } else if (evtType === "server.action.interaction_end") {
            setStatus("ended");
            stopReceiptPolling();
            void fetchLatestReceiptFromDb(true);
          }
        },
        startCallback: async () => {
          setStatus("listening");
        },
        endCallback: async () => {
          stopReceiptPolling();
          samvaadAgentRef.current = null;
          setStatus("ended");
          await fetchLatestReceiptFromDb(true);
        },
      });

      samvaadAgentRef.current = agent;
      await agent.start();
      const connected = await agent.waitForConnect(12);
      if (!connected) {
        throw new Error("Timed out connecting to Sarvam Samvaad voice session.");
      }
      setStatus("listening");
      stopReceiptPolling();
      receiptPollTimerRef.current = window.setInterval(() => {
        void fetchLatestReceiptFromDb(false);
      }, 2500);
    } catch (err) {
      samvaadAgentRef.current = null;
      stopReceiptPolling();
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Could not connect to Sarvam Samvaad session.",
      );
      setStatus("error");
    }
  };

  const startLocalCall = async () => {
    autoEndTimersRef.current.forEach((t) => window.clearTimeout(t));
    autoEndTimersRef.current = [];
    setErrorMsg(null);
    setPacketsSent(0);
    setPacketsReceived(0);
    setTranscripts([]);
    setBookingReceipt(null);
    setLastLatencyMs(null);
    hadSpeechThisTurnRef.current = false;
    lastVoiceAtRef.current = 0;
    callStartedAtRef.current = new Date().toISOString();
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
            start: {
              call_sid: callSid,
              stream_sid: streamSid,
              emit_transcripts: true,
              emit_status: true,
              sample_rate: CAPTURE_SAMPLE_RATE,
              noise_suppress: false,
              language_code: "unknown",
              silence_flush_ms: FLUSH_MS_BY_SPEED[turnSpeed],
            },
          }),
        );
        setStatus("listening");
      };

      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(String(evt.data));
          if (data.event === "status" && data.status) {
            if (typeof data.latency_ms === "number") {
              setLastLatencyMs(data.latency_ms);
            }
            if (data.status === "thinking") {
              hadSpeechThisTurnRef.current = false;
              setStatus("thinking");
            } else if (data.status === "listening") {
              if (activeSourcesRef.current.size === 0) {
                setStatus("listening");
              }
            } else if (data.status === "speaking") {
              setStatus("speaking");
            }
          } else if (data.event === "media" && data.media?.payload) {
            setPacketsReceived((n) => n + 1);
            scheduleInboundAudio(data.media.payload);
          } else if (data.event === "transcript" && data.text) {
            appendTranscript(
              data.role === "user" ? "user" : "assistant",
              String(data.text),
              {
                pendingConfirmation: Boolean(data.pending_confirmation),
                escalated: Boolean(data.escalated),
              },
            );
          } else if (data.event === "booking_receipt" && data.receipt) {
            setBookingReceipt(data.receipt as BookingReceipt);
          } else if (data.event === "call_ended") {
            const playbackRemainingMs =
              activeSourcesRef.current.size > 0
                ? Math.max(0, Math.min(8000, aiSpeakingUntilRef.current - performance.now()))
                : 0;
            const hangupDelay = playbackRemainingMs + 250;
            const tHangup = window.setTimeout(() => {
              void endCall();
            }, hangupDelay);
            autoEndTimersRef.current.push(tHangup);
          }
        } catch {
          // Ignore non-JSON frames
        }
      };

      ws.onerror = () => {
        setErrorMsg(
          `Could not connect to voice WebSocket at ${wsUrl}. Make sure FastAPI is running on port 8000.`,
        );
        setStatus("error");
        cleanupMedia();
      };

      ws.onclose = () => {
        cleanupMedia();
        setStatus((prev) => (prev === "error" ? "error" : "ended"));
      };

      const sourceNode = ctx.createMediaStreamSource(mediaStream);
      const processor = ctx.createScriptProcessor(2048, 1, 1);
      const silentSink = ctx.createGain();
      silentSink.gain.value = 0;
      noiseGateRef.current = new AdaptiveNoiseGate(ctx.sampleRate || 48000);

      processor.onaudioprocess = (event) => {
        if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;

        const input = event.inputBuffer.getChannelData(0);
        const gate = noiseGateRef.current?.processFrame(input) ?? {
          cleaned: input,
          voiceActive: true,
          rmsOut: 0,
          ambientRms: 0,
          suppressedDb: 0,
        };

        setVoiceActive(gate.voiceActive);
        setSuppressedDb(gate.suppressedDb);
        setMicLevel(gate.voiceActive ? Math.min(100, Math.round(gate.rmsOut * 320)) : 0);

        if (mutedRef.current || performance.now() < aiSpeakingUntilRef.current) {
          return;
        }

        const nowMs = performance.now();
        if (gate.voiceActive) {
          hadSpeechThisTurnRef.current = true;
          lastVoiceAtRef.current = nowMs;
        } else if (
          hadSpeechThisTurnRef.current &&
          turnSpeedRef.current !== "manual" &&
          lastVoiceAtRef.current > 0 &&
          nowMs - lastVoiceAtRef.current >= FLUSH_MS_BY_SPEED[turnSpeedRef.current]
        ) {
          hadSpeechThisTurnRef.current = false;
          setStatus((prev) => (prev === "listening" ? "thinking" : prev));
        }

        const pcm16k = downsampleFloat32ToInt16(gate.cleaned, ctx.sampleRate, CAPTURE_SAMPLE_RATE);
        for (let i = 0; i < pcm16k.length; i += 1) {
          pendingSamplesRef.current.push(pcm16k[i]);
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

      filterCleanupRef.current = createVoiceFilterChain(ctx, sourceNode, processor);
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

  const startCall = () => {
    if (engineMode === "samvaad") {
      void startSamvaadCall();
    } else {
      void startLocalCall();
    }
  };

  const toggleMute = () => {
    setMuted((prev) => {
      const next = !prev;
      if (samvaadAgentRef.current) {
        if (next) samvaadAgentRef.current.mute();
        else samvaadAgentRef.current.unmute();
      }
      return next;
    });
  };

  const sendTurnNow = () => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    hadSpeechThisTurnRef.current = false;
    setStatus("thinking");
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

  const sendTypedTurn = (e: React.FormEvent) => {
    e.preventDefault();
    const text = typedTurn.trim();
    if (!text) return;

    if (samvaadAgentRef.current) {
      appendTranscript("user", text);
      setStatus("thinking");
      void samvaadAgentRef.current.sendText(text);
      setTypedTurn("");
      return;
    }

    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    stopAiPlayback();
    setStatus("thinking");
    ws.send(
      JSON.stringify({
        event: "text_turn",
        stream_sid: streamSidRef.current,
        text,
      }),
    );
    setTypedTurn("");
  };

  const isActive =
    status === "connecting" ||
    status === "speaking" ||
    status === "listening" ||
    status === "thinking";

  const statusLabel: Record<CallStatus, string> = {
    idle: "Ready to connect",
    connecting: "Connecting to CallDoc Voice AI...",
    listening: "Listening — speak naturally now",
    thinking: "Thinking… generating response",
    speaking: "AI receptionist is speaking...",
    ended: "Call ended",
    error: "Connection error",
  };

  const orbState: OrbState =
    status === "thinking"
      ? "solving"
      : status === "speaking"
        ? "composing"
        : status === "connecting"
          ? "working"
          : "listening";

  const barHeights = [0.45, 0.8, 1.0, 0.7, 0.55].map((mult) => {
    if (!isActive) return 8;
    if (status === "speaking") return Math.round(14 + mult * 20);
    if (status === "thinking") return Math.round(10 + mult * 12);
    return Math.max(8, Math.round(8 + (micLevel / 100) * 24 * mult));
  });

  return (
    <div className="dashboard-container">
      <div className="workspace-header">
        <div>
          <h1>Live Voice Call</h1>
          <p className="muted-text">
            Speak directly to {DEMO_CLINIC.name} ({DEMO_CLINIC.doctorName}) — powered by Sarvam AI + C++ deterministic slot validation.
          </p>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
          <div className="studio-mode-switch" role="tablist" aria-label="Voice AI Engine Mode">
            <button
              type="button"
              role="tab"
              aria-selected={engineMode === "local"}
              className={`studio-mode-tab${engineMode === "local" ? " is-active" : ""}`}
              onClick={() => setEngineMode("local")}
              disabled={isActive}
            >
              Built-in 16 kHz Voice AI
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={engineMode === "samvaad"}
              className={`studio-mode-tab${engineMode === "samvaad" ? " is-active" : ""}`}
              onClick={() => setEngineMode("samvaad")}
              disabled={isActive}
            >
              Sarvam Inbuilt AI (Samvaad + C++)
            </button>
          </div>

          <span className="demo-pill voice-status-pill" role="status" aria-live="polite">
            {(status === "listening" || status === "thinking" || status === "speaking") && (
              <ThinkingOrb state={orbState} size={20} theme="light" aria-hidden="true" />
            )}
            <span>{statusLabel[status]}</span>
          </span>
        </div>
      </div>

      <div className="studio-shell">
        <section className="studio-stage" aria-label="Voice reception audio channel">
          <div className="studio-stage-head">
            <div>
              <h2>
                {engineMode === "samvaad"
                  ? "Sarvam Samvaad Receptionist"
                  : "CallDoc Clinical Voice Studio"}
              </h2>
              <p>
                {engineMode === "samvaad"
                  ? "Live Sarvam Conv-AI WebSocket · Auto Noise Suppression & Barge-in · C++ Tools"
                  : "16 kHz wideband audio · Consonant-safe Noise Cancellation · EN/HI/MR/KN"}
              </p>
            </div>
            <span className="studio-live-pill">
              <ThinkingOrb
                state={orbState}
                size={20}
                theme="dark"
                paused={!isActive}
                aria-hidden="true"
              />
              <span>
                {isActive
                  ? status === "speaking"
                    ? "Speaking"
                    : status === "thinking"
                      ? "Thinking"
                      : "Live"
                  : "Standby"}
              </span>
            </span>
          </div>

          <div className="studio-orb-center">
            <AcousticHalo phase={status} audioLevel={micLevel} size={188} />
            <div className="studio-bars-pill" aria-hidden="true">
              {barHeights.map((h, idx) => (
                <span key={idx} className="voice-bar" style={{ height: `${h}px` }} />
              ))}
            </div>
          </div>

          {engineMode === "samvaad" && (!samvaadOrgId || !samvaadWorkspaceId || showSamvaadConfig) && (
            <div className="studio-samvaad-config">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ fontSize: "0.86rem", color: "#f8fafc" }}>
                  Sarvam Samvaad Connection ({samvaadConfigured ? "API Key Loaded in Server" : "Set Key in .env"})
                </strong>
                {samvaadOrgId && samvaadWorkspaceId && (
                  <button
                    type="button"
                    className="btn-secondary"
                    style={{ minHeight: "30px", padding: "0.2rem 0.65rem", fontSize: "0.75rem" }}
                    onClick={() => setShowSamvaadConfig(false)}
                  >
                    Hide
                  </button>
                )}
              </div>
              <input
                type="text"
                value={samvaadOrgId}
                onChange={(e) => setSamvaadOrgId(e.target.value)}
                placeholder="Sarvam Org ID (e.g. org_...)"
                aria-label="Sarvam Org ID"
              />
              <input
                type="text"
                value={samvaadWorkspaceId}
                onChange={(e) => setSamvaadWorkspaceId(e.target.value)}
                placeholder="Sarvam Workspace ID (e.g. ws_...)"
                aria-label="Sarvam Workspace ID"
              />
              <input
                type="text"
                value={samvaadAppId}
                onChange={(e) => setSamvaadAppId(e.target.value)}
                placeholder="Samvaad App / Agent ID"
                aria-label="Samvaad App ID"
              />
            </div>
          )}

          <div className="studio-stage-footer">
            <div className="studio-controls-row">
              {!isActive ? (
                <button
                  type="button"
                  className="btn-primary studio-btn-start"
                  onClick={startCall}
                >
                  <PhoneIcon />
                  <span>Start Voice Call</span>
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn-secondary studio-btn-ghost"
                    onClick={toggleMute}
                  >
                    {muted ? "Unmute Mic" : "Mute Mic"}
                  </button>
                  {engineMode === "local" && status === "speaking" && (
                    <button
                      type="button"
                      className="btn-secondary studio-btn-ghost"
                      onClick={stopAiPlayback}
                    >
                      Interrupt AI
                    </button>
                  )}
                  {engineMode === "local" && (
                    <button
                      type="button"
                      className="btn-secondary studio-btn-ghost"
                      onClick={sendTurnNow}
                    >
                      Finish Turn Now
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn-primary studio-btn-end"
                    onClick={() => void endCall()}
                  >
                    End Call
                  </button>
                </>
              )}

              {engineMode === "samvaad" && samvaadOrgId && samvaadWorkspaceId && !showSamvaadConfig && (
                <button
                  type="button"
                  className="btn-secondary studio-btn-ghost"
                  onClick={() => setShowSamvaadConfig(true)}
                >
                  Samvaad IDs
                </button>
              )}

              <button
                type="button"
                className="btn-secondary studio-btn-ghost"
                onClick={() => void fetchLatestReceiptFromDb(true)}
              >
                {checkingReceipt ? "Checking DB…" : "Fetch Booking Receipt"}
              </button>
            </div>

            {isActive && (
              <div>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    fontSize: "0.78rem",
                    color: "#cbd5e1",
                    marginBottom: "0.3rem",
                  }}
                >
                  <span>
                    {muted
                      ? "Microphone muted"
                      : status === "speaking"
                        ? "AI speaking"
                        : status === "thinking"
                          ? "Thinking… generating reply"
                          : "Voice input active"}
                  </span>
                  {engineMode === "local" && (
                    <span className="tabular">
                      {packetsSent} sent · {packetsReceived} recv
                    </span>
                  )}
                </div>
                <div className="studio-meter-track">
                  <div
                    className="studio-meter-fill"
                    style={{ width: `${muted || status === "speaking" ? 0 : micLevel}%` }}
                  />
                </div>
              </div>
            )}
          </div>
        </section>

        <section className="studio-right-col" aria-label="Browser voice call controls">
          <div className="studio-badges-bar">
            <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", flexWrap: "wrap" }}>
              <span className="demo-pill">
                Auto-detecting language (English · हिन्दी · मराठी · ಕನ್ನಡ)
              </span>
              <span className="voice-nc-badge">
                Noise Cancellation{" "}
                {isActive
                  ? voiceActive
                    ? "· Voice Locked"
                    : suppressedDb > 0
                      ? `· Filtering -${suppressedDb}dB`
                      : "· Active"
                  : "· Ready"}
              </span>
              {lastLatencyMs !== null && (
                <span className="demo-pill tabular">
                  Last turn: {(lastLatencyMs / 1000).toFixed(2)}s
                </span>
              )}
            </div>

            {engineMode === "local" && (
              <div className="voice-speed-group" role="group" aria-label="Pause detection speed">
                {(
                  [
                    { id: "fast", label: "Fast (1.1s)" },
                    { id: "balanced", label: "Balanced (1.8s)" },
                    { id: "manual", label: "Manual Hold" },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    className={`voice-speed-btn${turnSpeed === opt.id ? " is-active" : ""}`}
                    onClick={() => setTurnSpeed(opt.id)}
                    disabled={isActive}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {errorMsg && (
            <p role="alert" style={{ color: "#b91c1c", margin: 0, fontWeight: 600, fontSize: "0.9rem" }}>
              {errorMsg}
            </p>
          )}

          <div
            className="voice-transcript-box"
            role="log"
            aria-label="Live call transcript"
          >
            {transcripts.length === 0 && status !== "thinking" ? (
              <p className="muted-text" style={{ margin: 0, fontSize: "0.88rem" }}>
                Start the voice call to converse live. Once your booking completes, your official database receipt will appear directly below.
              </p>
            ) : (
              <>
                {transcripts.map((entry) => (
                  <div key={entry.id} className={`chat-bubble-row is-${entry.role}`}>
                    <div className={`chat-bubble is-${entry.role}`}>
                      <p>{entry.text}</p>
                      {entry.escalated && (
                        <span className="chat-escalated-tag">Clinic staff handoff</span>
                      )}
                    </div>
                  </div>
                ))}
                {status === "thinking" && (
                  <div className="chat-bubble-row is-assistant">
                    <div className="chat-bubble is-assistant voice-thinking-bubble">
                      <ThinkingOrb state="solving" size={20} theme="light" aria-hidden="true" />
                      <span className="voice-thinking-text">Thinking…</span>
                    </div>
                  </div>
                )}
              </>
            )}
            <div ref={logEndRef} />
          </div>

          <form
            onSubmit={sendTypedTurn}
            style={{ display: "flex", gap: "0.6rem" }}
          >
            <input
              type="text"
              value={typedTurn}
              onChange={(e) => setTypedTurn(e.target.value)}
              placeholder="Type email or message during call..."
              aria-label="Type email or message during call"
              style={{ flex: 1 }}
              disabled={!isActive}
            />
            <button type="submit" className="btn-secondary" disabled={!isActive || !typedTurn.trim()}>
              Send
            </button>
          </form>

          <ul className="trust-list" style={{ marginTop: "0.25rem" }}>
            <li>
              <ShieldCheckIcon />
              <span>Every slot check &amp; booking runs deterministically through our C++ engine and saves to Supabase before issuing your receipt.</span>
            </li>
          </ul>
        </section>
      </div>

      {bookingReceipt && <BookingReceiptCard receipt={bookingReceipt} />}
    </div>
  );
}
