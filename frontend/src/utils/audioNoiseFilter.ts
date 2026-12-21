/**
 * Gentle, consonant-preserving Web Audio noise filter & adaptive voice detector.
 * Removes <90 Hz AC/fan/desk rumble while preserving high-frequency consonants
 * ('s', 'sh', 'f', 't', 'k') for accurate speech recognition at 16 kHz.
 */

interface BiquadCoeffs {
  b0: number;
  b1: number;
  b2: number;
  a1: number;
  a2: number;
}

function highpassCoeffs(cutoffHz: number, sampleRate: number, q = Math.SQRT1_2): BiquadCoeffs {
  const safeCutoff = Math.min(cutoffHz, sampleRate * 0.45);
  const w0 = (2 * Math.PI * safeCutoff) / sampleRate;
  const cosW0 = Math.cos(w0);
  const alpha = Math.sin(w0) / (2 * q);
  const b0 = (1 + cosW0) / 2;
  const b1 = -(1 + cosW0);
  const b2 = (1 + cosW0) / 2;
  const a0 = 1 + alpha;
  const a1 = -2 * cosW0;
  const a2 = 1 - alpha;
  return { b0: b0 / a0, b1: b1 / a0, b2: b2 / a0, a1: a1 / a0, a2: a2 / a0 };
}

class BiquadFilter {
  private readonly c: BiquadCoeffs;
  private z1 = 0;
  private z2 = 0;

  constructor(coeffs: BiquadCoeffs) {
    this.c = coeffs;
  }

  process(x: number): number {
    const y = this.c.b0 * x + this.z1;
    this.z1 = this.c.b1 * x - this.c.a1 * y + this.z2;
    this.z2 = this.c.b2 * x - this.c.a2 * y;
    return y;
  }
}

export interface NoiseGateResult {
  cleaned: Float32Array;
  voiceActive: boolean;
  rmsOut: number;
  ambientRms: number;
  suppressedDb: number;
}

export class AdaptiveNoiseGate {
  private readonly sampleRate: number;
  private readonly hp: BiquadFilter;
  private readonly baseThreshold: number;
  private readonly floorGain: number;
  private ambientRms = 0;
  private gateGain = 0.12;
  private hangoverSamples = 0;

  constructor(
    sampleRate = 48000,
    options: { baseThreshold?: number; floorGain?: number } = {},
  ) {
    this.sampleRate = sampleRate;
    this.baseThreshold = options.baseThreshold ?? 0.012;
    this.floorGain = options.floorGain ?? 0.12;
    // 105 Hz high-pass cuts 50/60 Hz mains hum & desk rumble without touching speech formants
    this.hp = new BiquadFilter(highpassCoeffs(105, sampleRate));
  }

  processFrame(frame: Float32Array): NoiseGateResult {
    const n = frame.length;
    if (n === 0) {
      return {
        cleaned: frame,
        voiceActive: false,
        rmsOut: 0,
        ambientRms: this.ambientRms,
        suppressedDb: 0,
      };
    }

    const filtered = new Float32Array(n);
    let rawSq = 0;
    let filtSq = 0;

    for (let i = 0; i < n; i += 1) {
      const s = frame[i];
      rawSq += s * s;
      const y = this.hp.process(s);
      filtered[i] = y;
      filtSq += y * y;
    }

    const rawRms = Math.sqrt(rawSq / n);
    const filteredRms = Math.sqrt(filtSq / n);
    const bandRatio = filteredRms / Math.max(rawRms, 1e-6);

    // Reject pure low-frequency hum (<105 Hz), while keeping full vocal + fricative spectrum intact
    const notLowHum = bandRatio >= 0.45;
    const threshold = Math.max(this.baseThreshold, Math.min(0.055, this.ambientRms * 2.1));

    let voiceActive = false;
    if (notLowHum && filteredRms >= threshold) {
      voiceActive = true;
      // 320 ms hangover preserves soft trailing syllables and consonants
      this.hangoverSamples = Math.round(this.sampleRate * 0.32);
    } else if (this.hangoverSamples > 0 && notLowHum && filteredRms >= this.baseThreshold * 0.5) {
      voiceActive = true;
      this.hangoverSamples = Math.max(0, this.hangoverSamples - n);
    } else {
      this.hangoverSamples = Math.max(0, this.hangoverSamples - n);
      if (filteredRms < 0.045) {
        this.ambientRms =
          this.ambientRms === 0 ? filteredRms : this.ambientRms * 0.85 + filteredRms * 0.15;
      }
    }

    const targetGain = voiceActive ? 1.0 : this.floorGain;
    const ramp = voiceActive ? 0.35 : 0.03;
    const cleaned = new Float32Array(n);
    let outSq = 0;
    let gain = this.gateGain;

    for (let i = 0; i < n; i += 1) {
      gain += (targetGain - gain) * ramp;
      const out = Math.max(-1, Math.min(1, filtered[i] * gain));
      cleaned[i] = out;
      outSq += out * out;
    }
    this.gateGain = gain;

    const rmsOut = Math.sqrt(outSq / n);
    const suppressedDb =
      rawRms > 1e-5 && !voiceActive
        ? Math.min(30, Math.max(0, Math.round(20 * Math.log10(rawRms / Math.max(rmsOut, 1e-6)))))
        : 0;

    return {
      cleaned,
      voiceActive,
      rmsOut,
      ambientRms: this.ambientRms,
      suppressedDb,
    };
  }
}

export function createVoiceFilterChain(
  ctx: AudioContext,
  source: AudioNode,
  destination: AudioNode,
): () => void {
  const canFilter =
    typeof ctx.createBiquadFilter === "function" &&
    typeof ctx.createDynamicsCompressor === "function";

  if (!canFilter) {
    source.connect(destination);
    return () => {
      try {
        source.disconnect();
      } catch {
        // ignore mock disconnect errors
      }
    };
  }

  // Only cut low-frequency rumble (<90 Hz); keep full speech bandwidth for 16 kHz STT
  const highpass = ctx.createBiquadFilter();
  highpass.type = "highpass";
  highpass.frequency.value = 90;
  highpass.Q.value = Math.SQRT1_2;

  const compressor = ctx.createDynamicsCompressor();
  compressor.threshold.value = -24;
  compressor.knee.value = 20;
  compressor.ratio.value = 3;
  compressor.attack.value = 0.005;
  compressor.release.value = 0.15;

  source.connect(highpass);
  highpass.connect(compressor);
  compressor.connect(destination);

  return () => {
    for (const node of [source, highpass, compressor]) {
      try {
        node.disconnect();
      } catch {
        // ignore already disconnected nodes
      }
    }
  };
}
