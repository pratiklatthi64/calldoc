#pragma once

#include "calldoc/domain_types.hpp"

#include <cstdint>
#include <optional>
#include <vector>

namespace calldoc {

// Generates sorted, non-overlapping candidate slots of `slot_minutes` within
// `working_windows`, excluding `break_windows`, active `existing_appointments`
// (Requested or Confirmed), and slots starting before `min_start_epoch_sec`.
// Throws std::invalid_argument on non-positive duration or invalid intervals.
std::vector<TimeRange> generate_available_slots(
    const std::vector<TimeRange>& working_windows,
    const std::vector<TimeRange>& break_windows,
    const std::vector<ExistingAppointment>& existing_appointments,
    std::int32_t slot_minutes,
    std::optional<std::int64_t> min_start_epoch_sec = std::nullopt
);

}  // namespace calldoc
