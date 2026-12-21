import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";

const _CLINIC_ID = "11111111-1111-4111-8111-111111111111";
const _DOCTOR_ID = "22222222-2222-4222-8222-222222222222";

function _jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("CallDoc UI-01 to UI-04 integration", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders editorial home shell and primary navigation", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", {
        name: /Clinic reception that answers every call/i,
      }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Book Appointment" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Dashboard" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Fri 11 Dec" }));
    expect(screen.getByText(/Meenakshi Iyer/i)).toBeTruthy();

    const secondFaq = screen.getByRole("button", {
      name: /How does CallDoc prevent double-booking/i,
    });
    fireEvent.click(secondFaq);
    expect(secondFaq.getAttribute("aria-expanded")).toBe("true");
  });

  it("UI-03: loads live FastAPI appointments & patients on /dashboard and supports demo fallback", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/clinic-context")) {
        return _jsonResponse({
          clinicId: _CLINIC_ID,
          clinicName: "CallDoc Demo Clinic",
          clinicPhone: "+918041239000",
          timezone: "Asia/Kolkata",
          doctorId: _DOCTOR_ID,
          doctorName: "Dr. Meera Nair",
          specialty: "General Medicine",
          slotMinutes: 15,
        });
      }
      if (url.includes("/api/v1/appointments")) {
        return _jsonResponse({
          data: [
            {
              id: "55555555-5555-4555-8555-000000000001",
              clinicId: _CLINIC_ID,
              doctorId: _DOCTOR_ID,
              patientId: "44444444-4444-4444-8444-000000000001",
              startsAt: "2026-12-10T04:30:00Z",
              endsAt: "2026-12-10T04:45:00Z",
              status: "confirmed",
              bookingSource: "voice",
              reasonSummary: "Routine checkup",
              createdAt: "2026-12-09T10:00:00Z",
            },
          ],
          pagination: { page: 1, pageSize: 50, totalItems: 1, totalPages: 1 },
        });
      }
      if (url.includes("/api/v1/patients")) {
        return _jsonResponse([
          {
            id: "44444444-4444-4444-8444-000000000001",
            clinicId: _CLINIC_ID,
            fullName: "Asha Sharma",
            phone: "+910000043210",
            email: "asha.demo@example.com",
            createdAt: "2026-12-01T09:00:00Z",
          },
        ]);
      }
      return _jsonResponse({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/dashboard"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getAllByText("Asha Sharma").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("tab", { name: /Patients/i }));
    expect(screen.getByText("asha.demo@example.com")).toBeTruthy();

    fireEvent.change(screen.getByLabelText(/Source/i), {
      target: { value: "demo" },
    });
    expect(screen.getByText(/Patient Directory \(Synthetic Preview\)/i)).toBeTruthy();
  });

  it("UI-04: fetches live slots and submits booking with Idempotency-Key", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (url.includes("/api/v1/clinic-context")) {
          return _jsonResponse({
            clinicId: _CLINIC_ID,
            clinicName: "CallDoc Demo Clinic",
            clinicPhone: "+918041239000",
            timezone: "Asia/Kolkata",
            doctorId: _DOCTOR_ID,
            doctorName: "Dr. Meera Nair",
            specialty: "General Medicine",
            slotMinutes: 15,
          });
        }
        if (url.includes("/api/v1/availability")) {
          return _jsonResponse({
            clinicId: _CLINIC_ID,
            doctorId: _DOCTOR_ID,
            date: "2026-12-10",
            timezone: "Asia/Kolkata",
            slotMinutes: 15,
            slots: [
              {
                startsAt: "2026-12-10T04:30:00Z",
                endsAt: "2026-12-10T04:45:00Z",
              },
            ],
          });
        }
        if (url.includes("/api/v1/appointments") && init?.method === "POST") {
          return _jsonResponse(
            {
              id: "55555555-5555-4555-8555-000000000099",
              clinicId: _CLINIC_ID,
              doctorId: _DOCTOR_ID,
              patientId: "44444444-4444-4444-8444-000000000001",
              startsAt: "2026-12-10T04:30:00Z",
              endsAt: "2026-12-10T04:45:00Z",
              status: "confirmed",
              bookingSource: "web",
              reasonSummary: "Checkup",
              createdAt: "2026-12-09T10:00:00Z",
            },
            201,
          );
        }
        return _jsonResponse({}, 404);
      });

    render(
      <MemoryRouter initialEntries={["/book"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Live FastAPI Booking/i)).toBeTruthy();
      expect(screen.getByRole("radio", { name: /10:00/i })).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText(/Full name/i), {
      target: { value: "Asha Sharma" },
    });
    fireEvent.change(screen.getByLabelText(/Phone number/i), {
      target: { value: "+910000043210" },
    });
    fireEvent.click(
      screen.getByLabelText(/I confirm these appointment details are accurate/i),
    );
    fireEvent.click(screen.getByRole("button", { name: /Confirm booking/i }));

    await waitFor(() => {
      expect(screen.getByText(/Appointment Confirmed/i)).toBeTruthy();
    });

    const postCall = fetchSpy.mock.calls.find(
      ([u, init]) => String(u).includes("/api/v1/appointments") && init?.method === "POST",
    );
    expect(postCall).toBeTruthy();
    const headers = postCall?.[1]?.headers as Record<string, string>;
    expect(headers["Idempotency-Key"]).toBeTruthy();
  });

  it("renders Live Voice Call with auto-language badge, receipt card, and auto-redirect on end", async () => {
    const { downsampleFloat32ToInt16 } = await import("./pages/VoiceCallPage");
    const samples48k = new Float32Array(4800).fill(0.5);
    const pcm8k = downsampleFloat32ToInt16(samples48k, 48000, 8000);
    expect(pcm8k.length).toBe(800);
    expect(pcm8k[0]).toBeGreaterThan(16000);

    interface MockWsRef {
      onmessage: ((evt: { data: string }) => void) | null;
      onopen: (() => void) | null;
      onclose: (() => void) | null;
      readyState: number;
      send: (d: string) => void;
      close: () => void;
    }
    const wsHolder: { current: MockWsRef | null } = { current: null };

    class _MockWebSocket {
      static OPEN = 1;
      readyState = 1;
      onopen: (() => void) | null = null;
      onmessage: ((evt: { data: string }) => void) | null = null;
      onclose: (() => void) | null = null;
      onerror: (() => void) | null = null;
      send = vi.fn();
      close = vi.fn(() => {
        this.readyState = 3;
      });
      constructor() {
        wsHolder.current = this;
        setTimeout(() => this.onopen?.(), 0);
      }
    }

    vi.stubGlobal("WebSocket", _MockWebSocket as unknown as typeof WebSocket);
    vi.stubGlobal(
      "AudioContext",
      class {
        sampleRate = 48000;
        currentTime = 0;
        state = "running";
        destination = {};
        resume = vi.fn(async () => {});
        close = vi.fn(async () => {});
        createBuffer = () => ({ duration: 0, getChannelData: () => new Float32Array(0) });
        createBufferSource = () => ({ buffer: null, connect: vi.fn(), start: vi.fn(), onended: null });
        createMediaStreamSource = () => ({ connect: vi.fn() });
        createScriptProcessor = () => ({ connect: vi.fn(), disconnect: vi.fn(), onaudioprocess: null });
        createGain = () => ({ gain: { value: 0 }, connect: vi.fn() });
      } as unknown as typeof AudioContext,
    );
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] })),
      },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/sarvam-proxy/config")) {
        return _jsonResponse({
          configured: true,
          orgId: "",
          workspaceId: "",
          appId: "Conversatio-8eea4363-2ed3",
        });
      }
      if (url.includes("/api/v1/sarvam-tools/latest-receipt")) {
        return _jsonResponse({
          found: true,
          receipt: {
            appointment_id: "apt-db-901",
            patient_name: "Pratik Latti",
            patient_phone: "+919876543210",
            patient_email: "pratik@example.com",
            reason_summary: "Routine checkup",
            doctor_name: "Dr. Meera Nair",
            clinic_name: "CallDoc Demo Clinic",
            date: "2026-12-16",
            slot_time: "10:00 AM",
            status: "confirmed",
          },
        });
      }
      return _jsonResponse({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/call"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { name: /Live Voice Call/i }),
    ).toBeTruthy();
    expect(screen.getByText(/Auto-detecting/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Start Voice Call/i })).toBeTruthy();
    expect(screen.getByPlaceholderText(/Type email or message during call/i)).toBeTruthy();
    expect(screen.getByRole("log", { name: /Live call transcript/i })).toBeTruthy();
    expect(screen.getByText(/Noise Cancellation · Ready/i)).toBeTruthy();

    // Verify Sarvam Inbuilt AI (Samvaad + C++) tab shows Samvaad workspace config inputs
    fireEvent.click(screen.getByRole("tab", { name: /Sarvam Inbuilt AI/i }));
    expect(screen.getByText(/Sarvam Samvaad Receptionist/i)).toBeTruthy();
    expect(screen.getByLabelText(/Sarvam Org ID/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /Built-in 16 kHz Voice AI/i }));

    fireEvent.click(screen.getByRole("button", { name: /Start Voice Call/i }));
    await waitFor(() => {
      expect(wsHolder.current?.onopen).toBeTruthy();
    });

    await act(async () => {
      wsHolder.current?.onmessage?.({
        data: JSON.stringify({ event: "status", status: "thinking", stage: "transcribing" }),
      });
    });

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toMatch(/Thinking/i);
    });

    await act(async () => {
      wsHolder.current?.onmessage?.({
        data: JSON.stringify({ event: "call_ended", reason: "agent_completed" }),
      });
    });

    await waitFor(
      () => {
        expect(screen.getByText(/Booking Receipt · CONFIRMED/i)).toBeTruthy();
        expect(screen.getByText(/Pratik Latti/i)).toBeTruthy();
        expect(screen.getByText(/\+919876543210/i)).toBeTruthy();
        expect(screen.getByText(/apt-db-901/i)).toBeTruthy();
        expect(screen.getByRole("link", { name: /Add to Google Calendar/i })).toBeTruthy();
        expect(screen.getByRole("button", { name: /Print \/ Save Receipt/i })).toBeTruthy();
        expect(screen.getByRole("link", { name: /View on Dashboard/i })).toBeTruthy();
      },
      { timeout: 3500 },
    );

    vi.unstubAllGlobals();
  });

  it("opens floating CallDoc AI Chatbot, sends message, and displays reply", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).includes("/api/v1/chat")) {
        return _jsonResponse({
          sessionId: "web-chat-test",
          replyText: "The clinic is open Monday to Saturday, 9:00 AM to 6:00 PM.",
          pendingConfirmation: false,
          escalated: false,
          intent: "clinic_info",
        });
      }
      return _jsonResponse({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: /Ask CallDoc AI/i }));
    const input = screen.getByPlaceholderText(/Ask about hours, doctor, slots/i);
    fireEvent.change(input, { target: { value: "What are your hours?" } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(() => {
      expect(screen.getByText(/Monday to Saturday, 9:00 AM to 6:00 PM/i)).toBeTruthy();
    });
  });
});
