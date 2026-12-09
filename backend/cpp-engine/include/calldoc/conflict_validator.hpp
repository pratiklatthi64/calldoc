#pragma once

#include "calldoc/domain_types.hpp"

#include <vector>

namespace calldoc {

// Validates whether `candidate` [start_epoch_sec, end_epoch_sec) conflicts with
// active `existing_appointments` (Requested or Confirmed), `break_windows`, or
// falls outside `working_windows` (when `working_windows` is non-empty).
//
// NOTE: This is deterministic pre-flight/business-rule validation only.
// PostgreSQL transactions and the `no_overlapping_active_appointments`
// EXCLUDE USING gist constraint remain the final concurrency safeguard against
// simultaneous double bookings.
ConflictCheckResult check_appointment_conflict(
    const TimeRange& candidate,
    const std::vector<ExistingAppointment>& existing_appointments,
    const std::vector<TimeRange>& working_windows = {},
    const std::vector<TimeRange>& break_windows = {}
);

}  // namespace calldoc
