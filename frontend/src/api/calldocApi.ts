import { env } from "../config/env";
import type { AppointmentStatus, BookingSource } from "../data/mockClinicData";

export interface ClinicContext {
  clinicId: string;
  clinicName: string;
  clinicPhone: string;
  timezone: string;
  doctorId: string;
  doctorName: string;
  specialty: string;
  slotMinutes: number;
}

export interface SlotWindow {
  startsAt: string;
  endsAt: string;
}

export interface AvailabilityResponse {
  clinicId: string;
  doctorId: string;
  date: string;
  timezone: string;
  slotMinutes: number;
  slots: SlotWindow[];
}

export interface ApiAppointment {
  id: string;
  clinicId: string;
  doctorId: string;
  patientId: string;
  startsAt: string;
  endsAt: string;
  status: AppointmentStatus;
  bookingSource: BookingSource;
  reasonSummary: string | null;
  createdAt: string;
}

export interface ApiPatient {
  id: string;
  clinicId: string;
  fullName: string;
  phone: string;
  email: string | null;
  createdAt: string;
}

export interface CreateAppointmentPayload {
  doctorId: string;
  patient: {
    fullName: string;
    phone: string;
    email?: string;
  };
  startsAt: string;
  endsAt: string;
  bookingSource: "web";
  reasonSummary?: string;
}

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function parseResponse<T>(res: Response): Promise<T> {
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    const code = json?.error?.code ?? "HTTP_ERROR";
    const message = json?.error?.message ?? `Request failed (${res.status})`;
    throw new ApiClientError(res.status, code, message);
  }
  return json as T;
}

export async function fetchClinicContext(): Promise<ClinicContext> {
  const res = await fetch(`${env.apiBaseUrl}/api/v1/clinic-context`);
  return parseResponse<ClinicContext>(res);
}

export async function fetchAvailability(
  doctorId: string,
  date: string,
): Promise<AvailabilityResponse> {
  const params = new URLSearchParams({ doctorId, date });
  const res = await fetch(`${env.apiBaseUrl}/api/v1/availability?${params.toString()}`);
  return parseResponse<AvailabilityResponse>(res);
}

export async function createAppointment(
  payload: CreateAppointmentPayload,
  idempotencyKey: string,
): Promise<ApiAppointment> {
  const res = await fetch(`${env.apiBaseUrl}/api/v1/appointments`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": idempotencyKey,
    },
    body: JSON.stringify(payload),
  });
  return parseResponse<ApiAppointment>(res);
}

const DEFAULT_STAFF_TOKEN = "staff-dev-session";

export async function fetchAppointments(
  clinicId: string,
  status?: AppointmentStatus,
): Promise<ApiAppointment[]> {
  const params = new URLSearchParams({ page: "1", pageSize: "50" });
  if (status) {
    params.set("status", status);
  }
  const res = await fetch(`${env.apiBaseUrl}/api/v1/appointments?${params.toString()}`, {
    headers: {
      Authorization: `Bearer ${DEFAULT_STAFF_TOKEN}`,
      "X-Clinic-Id": clinicId,
    },
  });
  const body = await parseResponse<{ data: ApiAppointment[] }>(res);
  return body.data;
}

export async function fetchPatients(clinicId: string): Promise<ApiPatient[]> {
  const res = await fetch(`${env.apiBaseUrl}/api/v1/patients`, {
    headers: {
      Authorization: `Bearer ${DEFAULT_STAFF_TOKEN}`,
      "X-Clinic-Id": clinicId,
    },
  });
  return parseResponse<ApiPatient[]>(res);
}

export async function updateAppointmentStatus(
  clinicId: string,
  appointmentId: string,
  status: AppointmentStatus,
): Promise<ApiAppointment> {
  const res = await fetch(`${env.apiBaseUrl}/api/v1/appointments/${appointmentId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${DEFAULT_STAFF_TOKEN}`,
      "X-Clinic-Id": clinicId,
    },
    body: JSON.stringify({ status }),
  });
  return parseResponse<ApiAppointment>(res);
}

export interface ChatTurnResponse {
  sessionId: string;
  replyText: string;
  pendingConfirmation: boolean;
  escalated: boolean;
  intent: string | null;
}

export async function sendChatTurn(
  sessionId: string,
  message: string,
): Promise<ChatTurnResponse> {
  const res = await fetch(`${env.apiBaseUrl}/api/v1/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sessionId, message }),
  });
  return parseResponse<ChatTurnResponse>(res);
}
