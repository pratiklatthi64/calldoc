import { useEffect, useRef, useState } from "react";

export type OrbState =
  | "working"
  | "searching"
  | "solving"
  | "listening"
  | "composing"
  | "shaping";

export type OrbSize = 20 | 64;
export type OrbTheme = "auto" | "dark" | "light";

export interface ThinkingOrbProps extends React.CanvasHTMLAttributes<HTMLCanvasElement> {
  state: OrbState;
  size?: OrbSize;
  theme?: OrbTheme;
  speed?: number;
  paused?: boolean;
}

const DEFAULT_ARIA_LABELS: Record<OrbState, string> = {
  working: "Processing…",
  searching: "Searching…",
  solving: "Thinking…",
  listening: "Listening…",
  composing: "Responding…",
  shaping: "Preparing…",
};

function resolveDarkInk(theme: OrbTheme, canvas: HTMLCanvasElement | null): boolean {
  if (theme === "dark") return true;
  if (theme === "light") return false;
  let el: HTMLElement | null = canvas;
  while (el) {
    const dt = el.getAttribute("data-theme");
    if (dt === "dark") return true;
    if (dt === "light") return false;
    if (el.classList.contains("dark")) return true;
    if (el.classList.contains("light")) return false;
    el = el.parentElement;
  }
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }
  return false;
}

function drawOrbFrame(
  ctx: CanvasRenderingContext2D,
  size: OrbSize,
  state: OrbState,
  t: number,
  darkSurface: boolean,
): void {
  const cx = size / 2;
  const cy = size / 2;
  const ink = darkSurface ? "255, 255, 255" : "15, 23, 42";

  ctx.clearRect(0, 0, size, size);

  if (state === "listening") {
    const count = size === 64 ? 7 : 5;
    const spacing = (size * 0.72) / Math.max(count - 1, 1);
    const startX = cx - ((count - 1) * spacing) / 2;
    const baseR = size === 64 ? 3.2 : 1.5;
    for (let i = 0; i < count; i += 1) {
      const wave = Math.sin(t * 4.2 + i * 0.85);
      const y = cy + wave * (size * 0.16);
      const alpha = 0.45 + 0.5 * ((wave + 1) / 2);
      ctx.beginPath();
      ctx.arc(startX + i * spacing, y, baseR, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${ink}, ${alpha.toFixed(2)})`;
      ctx.fill();
    }
    return;
  }

  if (state === "composing" || state === "shaping") {
    const rings = size === 64 ? 10 : 6;
    const radius = size * 0.31;
    const dotR = size === 64 ? 2.6 : 1.4;
    for (let i = 0; i < rings; i += 1) {
      const angle = (i / rings) * Math.PI * 2 + t * 2.4;
      const pulse = 1 + 0.18 * Math.sin(t * 5 + i * 1.1);
      const x = cx + Math.cos(angle) * radius * pulse;
      const y = cy + Math.sin(angle) * radius * pulse;
      const alpha = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * 4 + i));
      ctx.beginPath();
      ctx.arc(x, y, dotR, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${ink}, ${alpha.toFixed(2)})`;
      ctx.fill();
    }
    return;
  }

  // "solving" | "working" | "searching" — ChatGPT-like orbiting thinking dot cluster
  const dotCount = size === 64 ? 8 : 6;
  const orbitR = size * 0.32;
  const dotR = size === 64 ? 2.8 : 1.5;

  // Subtle center pulse core
  const coreAlpha = 0.45 + 0.35 * Math.sin(t * 3.8);
  ctx.beginPath();
  ctx.arc(cx, cy, size === 64 ? 4.2 : 2.1, 0, Math.PI * 2);
  ctx.fillStyle = `rgba(${ink}, ${coreAlpha.toFixed(2)})`;
  ctx.fill();

  for (let i = 0; i < dotCount; i += 1) {
    const phase = (i / dotCount) * Math.PI * 2;
    const speedMult = state === "solving" ? 2.8 : 2.1;
    const angle = phase + t * speedMult;
    const wobble = state === "solving" ? 0.85 + 0.22 * Math.sin(t * 3.4 + phase * 2) : 1;
    const x = cx + Math.cos(angle) * orbitR * wobble;
    const y = cy + Math.sin(angle) * orbitR * wobble;
    const alpha = 0.25 + 0.75 * ((Math.sin(angle - t * 1.4) + 1) / 2);
    ctx.beginPath();
    ctx.arc(x, y, dotR, 0, Math.PI * 2);
    ctx.fillStyle = `rgba(${ink}, ${alpha.toFixed(2)})`;
    ctx.fill();
  }
}

export function ThinkingOrb({
  state,
  size = 20,
  theme = "auto",
  speed = 1,
  paused = false,
  className,
  style,
  ...rest
}: ThinkingOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [inView, setInView] = useState(true);
  const [docHidden, setDocHidden] = useState(
    typeof document !== "undefined" ? document.hidden : false,
  );
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReducedMotion(mq.matches);
    const onChange = () => setReducedMotion(mq.matches);
    mq.addEventListener?.("change", onChange);
    return () => mq.removeEventListener?.("change", onChange);
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisibility = () => setDocHidden(document.hidden);
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  useEffect(() => {
    const node = canvasRef.current;
    if (!node || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]) setInView(entries[0].isIntersecting);
      },
      { threshold: 0.05 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent)) return;
    const ctx = canvas.getContext?.("2d");
    if (!ctx) return;

    const dpr = Math.min(2, typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const drawOnce = (timestampMs: number) => {
      const darkSurface = resolveDarkInk(theme, canvas);
      drawOrbFrame(ctx, size, state, (timestampMs / 1000) * speed, darkSurface);
    };

    if (paused || reducedMotion || docHidden || !inView) {
      drawOnce(420);
      return;
    }

    let rafId = 0;
    const loop = (now: number) => {
      drawOnce(now);
      rafId = window.requestAnimationFrame(loop);
    };
    rafId = window.requestAnimationFrame(loop);
    return () => window.cancelAnimationFrame(rafId);
  }, [state, size, theme, speed, paused, reducedMotion, docHidden, inView]);

  const ariaLabel = rest["aria-hidden"] ? undefined : (rest["aria-label"] ?? DEFAULT_ARIA_LABELS[state]);

  return (
    <canvas
      ref={canvasRef}
      width={size}
      height={size}
      role={rest["aria-hidden"] ? undefined : (rest.role ?? "img")}
      aria-label={ariaLabel}
      className={className}
      style={{
        width: `${size}px`,
        height: `${size}px`,
        display: "inline-block",
        flexShrink: 0,
        ...style,
      }}
      {...rest}
    />
  );
}
