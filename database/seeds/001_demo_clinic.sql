-- CallDoc Synthetic Demo Seed Data (Development Only)
-- Safe & idempotent: uses fixed demo UUIDs and ON CONFLICT DO NOTHING.
-- Contains ONLY synthetic/demo data (no real clinic or real patient records).

-- 1. Demo Clinic (MVP: 1 clinic, 1 phone number, Asia/Kolkata)
INSERT INTO public.clinics (id, name, phone_number, timezone)
VALUES (
  '11111111-1111-4111-8111-111111111111',
  'CallDoc Demo Clinic',
  '+918041239000',
  'Asia/Kolkata'
)
ON CONFLICT (id) DO NOTHING;

-- 2. Demo Doctor (MVP: 1 doctor, 15-minute slots)
INSERT INTO public.doctors (id, clinic_id, full_name, specialty, default_slot_minutes, is_active)
VALUES (
  '22222222-2222-4222-8222-222222222222',
  '11111111-1111-4111-8111-111111111111',
  'Dr. Meera Nair',
  'General Medicine',
  15,
  true
)
ON CONFLICT (id) DO NOTHING;

-- 3. Weekly Doctor Schedules (Mon=1 .. Sat=6; 09:00-13:00 open, 13:00-14:00 break, 14:00-18:00 open)
INSERT INTO public.doctor_schedules (id, doctor_id, day_of_week, start_time, end_time, is_available)
VALUES
  ('33333333-3333-4333-8333-000000000011', '22222222-2222-4222-8222-222222222222', 1, '09:00', '13:00', true),
  ('33333333-3333-4333-8333-000000000012', '22222222-2222-4222-8222-222222222222', 1, '13:00', '14:00', false),
  ('33333333-3333-4333-8333-000000000013', '22222222-2222-4222-8222-222222222222', 1, '14:00', '18:00', true),
  ('33333333-3333-4333-8333-000000000021', '22222222-2222-4222-8222-222222222222', 2, '09:00', '13:00', true),
  ('33333333-3333-4333-8333-000000000022', '22222222-2222-4222-8222-222222222222', 2, '13:00', '14:00', false),
  ('33333333-3333-4333-8333-000000000023', '22222222-2222-4222-8222-222222222222', 2, '14:00', '18:00', true),
  ('33333333-3333-4333-8333-000000000031', '22222222-2222-4222-8222-222222222222', 3, '09:00', '13:00', true),
  ('33333333-3333-4333-8333-000000000032', '22222222-2222-4222-8222-222222222222', 3, '13:00', '14:00', false),
  ('33333333-3333-4333-8333-000000000033', '22222222-2222-4222-8222-222222222222', 3, '14:00', '18:00', true),
  ('33333333-3333-4333-8333-000000000041', '22222222-2222-4222-8222-222222222222', 4, '09:00', '13:00', true),
  ('33333333-3333-4333-8333-000000000042', '22222222-2222-4222-8222-222222222222', 4, '13:00', '14:00', false),
  ('33333333-3333-4333-8333-000000000043', '22222222-2222-4222-8222-222222222222', 4, '14:00', '18:00', true),
  ('33333333-3333-4333-8333-000000000051', '22222222-2222-4222-8222-222222222222', 5, '09:00', '13:00', true),
  ('33333333-3333-4333-8333-000000000052', '22222222-2222-4222-8222-222222222222', 5, '13:00', '14:00', false),
  ('33333333-3333-4333-8333-000000000053', '22222222-2222-4222-8222-222222222222', 5, '14:00', '18:00', true),
  ('33333333-3333-4333-8333-000000000061', '22222222-2222-4222-8222-222222222222', 6, '09:00', '13:00', true),
  ('33333333-3333-4333-8333-000000000062', '22222222-2222-4222-8222-222222222222', 6, '13:00', '14:00', false),
  ('33333333-3333-4333-8333-000000000063', '22222222-2222-4222-8222-222222222222', 6, '14:00', '18:00', true)
ON CONFLICT (id) DO NOTHING;

-- 4. Synthetic Demo Patients
INSERT INTO public.patients (id, clinic_id, full_name, phone, email)
VALUES
  ('44444444-4444-4444-8444-000000000001', '11111111-1111-4111-8111-111111111111', 'Asha Sharma', '+910000043210', 'asha.demo@example.com'),
  ('44444444-4444-4444-8444-000000000002', '11111111-1111-4111-8111-111111111111', 'Ravi Kumar', '+910000043211', 'ravi.demo@example.com'),
  ('44444444-4444-4444-8444-000000000003', '11111111-1111-4111-8111-111111111111', 'Priya Patel', '+910000043212', NULL)
ON CONFLICT (id) DO NOTHING;

-- 5. Synthetic Demo Appointments (10:00-10:15 IST and 10:30-10:45 IST on 2026-12-10)
INSERT INTO public.appointments (
  id, clinic_id, doctor_id, patient_id, starts_at, ends_at, status, booking_source, idempotency_key, reason_summary
)
VALUES
  (
    '55555555-5555-4555-8555-000000000001',
    '11111111-1111-4111-8111-111111111111',
    '22222222-2222-4222-8222-222222222222',
    '44444444-4444-4444-8444-000000000001',
    '2026-12-10T04:30:00Z',
    '2026-12-10T04:45:00Z',
    'confirmed',
    'voice',
    'seed-appt-1',
    'Routine checkup'
  ),
  (
    '55555555-5555-4555-8555-000000000002',
    '11111111-1111-4111-8111-111111111111',
    '22222222-2222-4222-8222-222222222222',
    '44444444-4444-4444-8444-000000000002',
    '2026-12-10T05:00:00Z',
    '2026-12-10T05:15:00Z',
    'requested',
    'web',
    'seed-appt-2',
    'Follow-up visit'
  )
ON CONFLICT (id) DO NOTHING;

-- 6. Demo Clinic Knowledge Chunks (placeholder 1536-dim vectors until embedding job runs)
INSERT INTO public.clinic_knowledge_chunks (id, clinic_id, title, content, embedding)
VALUES
  (
    '66666666-6666-4666-8666-000000000001',
    '11111111-1111-4111-8111-111111111111',
    'Clinic Hours',
    'The clinic is open Monday to Saturday from 9:00 AM to 6:00 PM, with a lunch break from 1:00 PM to 2:00 PM.',
    array_fill(0.01::float4, ARRAY[1536])::extensions.vector(1536)
  ),
  (
    '66666666-6666-4666-8666-000000000002',
    '11111111-1111-4111-8111-111111111111',
    'Clinic Location',
    'The clinic is located at Demo Health Centre, Main Road.',
    array_fill(0.01::float4, ARRAY[1536])::extensions.vector(1536)
  ),
  (
    '66666666-6666-4666-8666-000000000003',
    '11111111-1111-4111-8111-111111111111',
    'Cancellation Policy',
    'Appointments can be cancelled or rescheduled up to 2 hours before the visit.',
    array_fill(0.01::float4, ARRAY[1536])::extensions.vector(1536)
  )
ON CONFLICT (id) DO NOTHING;
