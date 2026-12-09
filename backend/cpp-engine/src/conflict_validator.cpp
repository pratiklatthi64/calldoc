#include "calldoc/conflict_validator.hpp"
#include "range_utils.hpp"

namespace calldoc {

ConflictCheckResult check_appointment_conflict(
    const TimeRange& candidate,
    const std::vector<ExistingAppointment>& existing_appointments,
    const std::vector<TimeRange>& working_windows,
    const std::vector<TimeRange>& break_windows
) {
    if (candidate.end_epoch_sec <= candidate.start_epoch_sec) {
        return ConflictCheckResult{
            true,
            "INVALID_TIME_RANGE",
            "Candidate end_epoch_sec must be greater than start_epoch_sec"
        };
    }

    for (const auto& appt : existing_appointments) {
        detail::validate_range(
            TimeRange{appt.start_epoch_sec, appt.end_epoch_sec},
            "existing_appointments"
        );
    }
    for (const auto& w : working_windows) {
        detail::validate_range(w, "working_windows");
    }
    for (const auto& b : break_windows) {
        detail::validate_range(b, "break_windows");
    }

    if (!working_windows.empty()) {
        const std::vector<TimeRange> merged_working = detail::merge_sorted_ranges(working_windows);
        bool within_working = false;
        for (const auto& w : merged_working) {
            if (w.start_epoch_sec <= candidate.start_epoch_sec &&
                candidate.end_epoch_sec <= w.end_epoch_sec) {
                within_working = true;
                break;
            }
        }
        if (!within_working) {
            return ConflictCheckResult{
                true,
                "OUTSIDE_WORKING_HOURS",
                "Candidate interval falls outside clinic working hours"
            };
        }
    }

    for (const auto& brk : break_windows) {
        if (detail::intervals_overlap(candidate, brk)) {
            return ConflictCheckResult{
                true,
                "APPOINTMENT_CONFLICT",
                "Candidate interval overlaps a scheduled break"
            };
        }
    }

    for (const auto& appt : existing_appointments) {
        if (!detail::is_blocking_status(appt.status)) {
            continue;
        }
        const TimeRange appt_range{appt.start_epoch_sec, appt.end_epoch_sec};
        if (detail::intervals_overlap(candidate, appt_range)) {
            return ConflictCheckResult{
                true,
                "APPOINTMENT_CONFLICT",
                "Candidate interval overlaps an existing active appointment"
            };
        }
    }

    return ConflictCheckResult{false, "", ""};
}

}  // namespace calldoc
