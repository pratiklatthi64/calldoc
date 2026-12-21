import { useEffect, useRef } from "react";

export type StudioPhase =
  | "idle"
  | "connecting"
  | "listening"
  | "thinking"
  | "speaking"
  | "ended"
  | "error";

interface AcousticHaloProps {
  phase: StudioPhase;
  audioLevel: number; // 0..100
  size?: number;
}

export function AcousticHalo({ phase, audioLevel, size = 188 }: AcousticHaloProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const levelRef = useRef(audioLevel);
  const phaseRef = useRef(phase);

  useEffect(() => {
    levelRef.current = audioLevel;
  }, [audioLevel]);

  useEffect(() => {
    phaseRef.current = phase;
  }, [phase]);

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

    const reducedMotion =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let smoothEnergy = 0;

    const drawFrame = (nowMs: number) => {
      const p = phaseRef.current;
      const targetEnergy =
        p === "speaking"
          ? Math.max(0.42, levelRef.current / 100)
          : p === "listening"
            ? Math.max(0.12, levelRef.current / 100)
            : p === "thinking"
              ? 0.35
              : p === "connecting"
                ? 0.25
                : 0.06;
      smoothEnergy += (targetEnergy - smoothEnergy) * 0.16;

      const t = nowMs / 1000;
      const cx = size / 2;
      const cy = size / 2;
      ctx.clearRect(0, 0, size, size);

      // Primary hue per active phase (ElevenLabs / Sarvam obsidian studio palette)
      const palette =
        p === "speaking"
          ? { r: 16, g: 185, b: 129, accentR: 56, accentG: 189, accentB: 248 }
          : p === "thinking"
            ? { r: 99, g: 102, b: 241, accentR: 45, accentG: 212, accentB: 191 }
            : p === "listening"
              ? { r: 20, g: 184, b: 166, accentR: 110, accentG: 231, accentB: 183 }
              : p === "error"
                ? { r: 239, g: 68, b: 68, accentR: 252, accentG: 165, accentB: 165 }
                : { r: 148, g: 163, b: 184, accentR: 94, accentG: 234, accentB: 212 };

      // Soft ambient aura
      const auraR = size * (0.44 + smoothEnergy * 0.05);
      const aura = ctx.createRadialGradient(cx, cy, size * 0.08, cx, cy, auraR);
      aura.addColorStop(0, `rgba(${palette.r}, ${palette.g}, ${palette.b}, ${0.28 + smoothEnergy * 0.22})`);
      aura.addColorStop(0.6, `rgba(${palette.accentR}, ${palette.accentG}, ${palette.accentB}, 0.08)`);
      aura.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(cx, cy, auraR, 0, Math.PI * 2);
      ctx.fill();

      // Concentric harmonic acoustic wave rings
      const ringCount = 3;
      for (let ring = 0; ring < ringCount; ring += 1) {
        const baseR = size * (0.24 + ring * 0.072);
        const speed = p === "thinking" ? 2.6 : p === "speaking" ? 3.4 : 1.7;
        const points = 72;
        ctx.beginPath();
        for (let i = 0; i <= points; i += 1) {
          const angle = (i / points) * Math.PI * 2;
          const harm1 = Math.sin(angle * (3 + ring) + t * speed + ring);
          const harm2 = Math.cos(angle * (5 - ring) - t * speed * 1.25);
          const amp = (2.5 + smoothEnergy * (11 - ring * 2.2)) * (ring === 0 ? 0.85 : 1);
          const r = baseR + (harm1 * 0.65 + harm2 * 0.35) * amp;
          const x = cx + Math.cos(angle) * r;
          const y = cy + Math.sin(angle) * r;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
        const alpha = 0.7 - ring * 0.2;
        ctx.strokeStyle =
          ring % 2 === 0
            ? `rgba(${palette.r}, ${palette.g}, ${palette.b}, ${alpha.toFixed(2)})`
            : `rgba(${palette.accentR}, ${palette.accentG}, ${palette.accentB}, ${(alpha * 0.85).toFixed(2)})`;
        ctx.lineWidth = ring === 0 ? 2 : 1.25;
        ctx.stroke();
      }

      // Luminous acoustic core sphere
      const coreR = size * (0.155 + smoothEnergy * 0.035);
      const coreGrad = ctx.createRadialGradient(
        cx - coreR * 0.28,
        cy - coreR * 0.28,
        coreR * 0.12,
        cx,
        cy,
        coreR,
      );
      coreGrad.addColorStop(0, "#ffffff");
      coreGrad.addColorStop(0.38, `rgb(${palette.accentR}, ${palette.accentG}, ${palette.accentB})`);
      coreGrad.addColorStop(1, `rgb(${palette.r}, ${palette.g}, ${palette.b})`);

      ctx.beginPath();
      ctx.arc(cx, cy, coreR, 0, Math.PI * 2);
      ctx.fillStyle = coreGrad;
      ctx.fill();
    };

    if (reducedMotion) {
      drawFrame(500);
      return;
    }

    let raf = 0;
    const loop = (now: number) => {
      drawFrame(now);
      raf = window.requestAnimationFrame(loop);
    };
    raf = window.requestAnimationFrame(loop);
    return () => window.cancelAnimationFrame(raf);
  }, [size]);

  return (
    <canvas
      ref={canvasRef}
      width={size}
      height={size}
      aria-hidden="true"
      className="studio-halo-canvas"
      style={{ width: `${size}px`, height: `${size}px` }}
    />
  );
}
