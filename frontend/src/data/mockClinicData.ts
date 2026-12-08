export type AppointmentStatus =
  | "requested"
  | "confirmed"
  | "cancelled"
  | "completed"
  | "no_show";

export type BookingSource = "web" | "voice" | "staff";

export interface DemoPatient {
  id: string;
  fullName: string;
  phone: string;
  email: string | null;
  createdAt: string;
}

export interface DemoAppointment {
  id: string;
  patientId: string;
  patientName: string;
  patientPhone: string;
  dateLabel: string;
  timeRange: string;
  status: AppointmentStatus;
  bookingSource: BookingSource;
  reasonSummary: string;
  receptionTranscript: string[];
}

export const DEMO_CLINIC = {
  name: "CallDoc Demo Clinic",
  doctorName: "Dr. Meera Nair",
  specialty: "General Medicine",
  timezone: "Asia/Kolkata",
  phone: "+91 80 4123 9000",
} as const;

export const DEMO_PATIENTS: DemoPatient[] = [
  {
    id: "pat-001",
    fullName: "Asha Sharma",
    phone: "+91 98765 43210",
    email: "asha.demo@example.com",
    createdAt: "2026-12-01",
  },
  {
    id: "pat-002",
    fullName: "Ravi Kumar",
    phone: "+91 98765 43211",
    email: "ravi.demo@example.com",
    createdAt: "2026-12-03",
  },
  {
    id: "pat-003",
    fullName: "Priya Patel",
    phone: "+91 98765 43212",
    email: null,
    createdAt: "2026-12-05",
  },
];

export const DEMO_APPOINTMENTS: DemoAppointment[] = [
  {
    id: "appt-001",
    patientId: "pat-001",
    patientName: "Asha Sharma",
    patientPhone: "+91 98765 43210",
    dateLabel: "Thu, 10 Dec",
    timeRange: "10:00 – 10:15 AM",
    status: "confirmed",
    bookingSource: "voice",
    reasonSummary: "Routine checkup",
    receptionTranscript: [
      "Patient: I would like to book tomorrow morning at 10 AM.",
      "AI Receptionist: Confirmed 10:00 AM slot for Asha Sharma. Booking verified.",
    ],
  },
  {
    id: "appt-002",
    patientId: "pat-002",
    patientName: "Ravi Kumar",
    patientPhone: "+91 98765 43211",
    dateLabel: "Thu, 10 Dec",
    timeRange: "10:30 – 10:45 AM",
    status: "requested",
    bookingSource: "web",
    reasonSummary: "Follow-up visit",
    receptionTranscript: [
      "Web Booking: Selected 10:30 AM slot via patient booking portal.",
    ],
  },
  {
    id: "appt-003",
    patientId: "pat-003",
    patientName: "Priya Patel",
    patientPhone: "+91 98765 43212",
    dateLabel: "Thu, 10 Dec",
    timeRange: "11:00 – 11:15 AM",
    status: "cancelled",
    bookingSource: "staff",
    reasonSummary: "Reschedule requested",
    receptionTranscript: [
      "Clinic Staff: Marked cancelled per patient phone call.",
    ],
  },
];

export const DEMO_AVAILABLE_SLOTS = [
  "09:30 AM",
  "10:00 AM",
  "10:30 AM",
  "11:15 AM",
  "04:00 PM",
  "04:30 PM",
] as const;
