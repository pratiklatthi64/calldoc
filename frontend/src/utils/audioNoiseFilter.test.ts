import { describe, expect, it } from "vitest";
import { AdaptiveNoiseGate } from "./audioNoiseFilter";

function synthSine(freqHz: number, amplitude: number, length: number, sampleRate = 8000): Float32Array {
  const out = new Float32Array(length);
  for (let i = 0; i < length; i += 1) {
    out[i] = amplitude * Math.sin((2 * Math.PI * freqHz * i) / sampleRate);
  }
  return out;
}

describe("AdaptiveNoiseGate", () => {
  it("attenuates quiet ambient noise and 60 Hz hum while passing human speech", () => {
    const gate = new AdaptiveNoiseGate(8000);
    // Warm up ambient floor with low-level room hum (amplitude 0.008)
    for (let i = 0; i < 6; i += 1) {
      const hum = synthSine(60, 0.01, 480);
      const res = gate.processFrame(hum);
      expect(res.voiceActive).toBe(false);
    }

    // Loud 60 Hz hum (blocked by 105 Hz rumble high-pass + band ratio check)
    const loudHum = synthSine(60, 0.15, 480);
    const humResult = gate.processFrame(loudHum);
    expect(humResult.voiceActive).toBe(false);
    expect(humResult.rmsOut).toBeLessThan(0.03);

    // 550 Hz human speech-band signal should pass cleanly with high voiceActive flag
    const speech = synthSine(550, 0.25, 480);
    const speechResult = gate.processFrame(speech);
    expect(speechResult.voiceActive).toBe(true);
    expect(speechResult.rmsOut).toBeGreaterThan(0.08);
  });
});
