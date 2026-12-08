-- CallDoc v1 Row-Level Security (RLS) Policies (DB-04)
-- Enforces strict clinic-scoped access via app_metadata.clinic_id (never user_metadata)
-- Unauthenticated `anon` role has zero direct access to any table.

-- 1. Helper function to read clinic_id from JWT app_metadata (SECURITY INVOKER, hardened search_path)
CREATE OR REPLACE FUNCTION public.current_clinic_id()
RETURNS UUID
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = ''
AS $$
  SELECT NULLIF(auth.jwt() -> 'app_metadata' ->> 'clinic_id', '')::uuid;
$$;

-- 2. Clinics: authenticated staff can read their own clinic only
CREATE POLICY "clinics_select_own"
  ON public.clinics
  FOR SELECT
  TO authenticated
  USING (id = (SELECT public.current_clinic_id()));

-- 3. Doctors: authenticated staff can read doctors in their own clinic
CREATE POLICY "doctors_select_own_clinic"
  ON public.doctors
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

-- 4. Doctor Schedules: authenticated staff can read schedules for doctors in their own clinic
CREATE POLICY "doctor_schedules_select_own_clinic"
  ON public.doctor_schedules
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.doctors d
      WHERE d.id = doctor_schedules.doctor_id
        AND d.clinic_id = (SELECT public.current_clinic_id())
    )
  );

-- 5. Patients: authenticated staff can read, insert, and update active patients in their own clinic
CREATE POLICY "patients_select_own_clinic"
  ON public.patients
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

CREATE POLICY "patients_insert_own_clinic"
  ON public.patients
  FOR INSERT
  TO authenticated
  WITH CHECK (clinic_id = (SELECT public.current_clinic_id()));

CREATE POLICY "patients_update_own_clinic"
  ON public.patients
  FOR UPDATE
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()))
  WITH CHECK (clinic_id = (SELECT public.current_clinic_id()));

-- 6. Appointments: authenticated staff can read, insert, and update appointments in their own clinic
CREATE POLICY "appointments_select_own_clinic"
  ON public.appointments
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

CREATE POLICY "appointments_insert_own_clinic"
  ON public.appointments
  FOR INSERT
  TO authenticated
  WITH CHECK (clinic_id = (SELECT public.current_clinic_id()));

CREATE POLICY "appointments_update_own_clinic"
  ON public.appointments
  FOR UPDATE
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()))
  WITH CHECK (clinic_id = (SELECT public.current_clinic_id()));

-- 7. Call Logs: authenticated staff can read call logs for their own clinic
CREATE POLICY "call_logs_select_own_clinic"
  ON public.call_logs
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

-- 8. Agent Tasks: authenticated staff can read agent tasks for their own clinic
CREATE POLICY "agent_tasks_select_own_clinic"
  ON public.agent_tasks
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

-- 9. Notifications: authenticated staff can read notifications for their own clinic
CREATE POLICY "notifications_select_own_clinic"
  ON public.notifications
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

-- 10. Clinic Knowledge Chunks: authenticated staff can read knowledge chunks for their own clinic
CREATE POLICY "clinic_knowledge_select_own_clinic"
  ON public.clinic_knowledge_chunks
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));

-- 11. Audit Events: append-only (authenticated staff can read their own clinic's audit trail; no UPDATE/DELETE)
CREATE POLICY "audit_events_select_own_clinic"
  ON public.audit_events
  FOR SELECT
  TO authenticated
  USING (clinic_id = (SELECT public.current_clinic_id()));
