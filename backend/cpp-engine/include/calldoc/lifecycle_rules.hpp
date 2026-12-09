#pragma once

#include "calldoc/domain_types.hpp"

#include <string>

namespace calldoc {

// Returns the canonical lowercase string matching the database enum/check values.
std::string to_string(AppointmentStatus status);

// Deterministically validates an appointment lifecycle transition against the
// approved 5-state transition matrix (Requested, Confirmed, Cancelled,
// Completed, NoShow).
TransitionResult validate_status_transition(
    AppointmentStatus current_status,
    AppointmentStatus target_status
);

}  // namespace calldoc
