import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

  it("renders Live Voice Call route and downsamples mic PCM cleanly", async () => {
    const { downsampleFloat32ToInt16 } = await import("./pages/VoiceCallPage");
    const samples48k = new Float32Array(4800).fill(0.5);
    const pcm8k = downsampleFloat32ToInt16(samples48k, 48000, 8000);
    expect(pcm8k.length).toBe(800);
    expect(pcm8k[0]).toBeGreaterThan(16000);

    render(
      <MemoryRouter initialEntries={["/call"]}>
        <AppRoutes />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { name: /Live Voice Call/i }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Live Voice Call" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Start Voice Call/i })).toBeTruthy();
  });
});
