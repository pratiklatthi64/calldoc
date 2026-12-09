#include "calldoc/slot_generator.hpp"
#include "range_utils.hpp"

#include <limits>
#include <stdexcept>

namespace calldoc {
namespace {

bool overlaps_any(const TimeRange& candidate, const std::vector<TimeRange>& blocked) noexcept {
    // `blocked` is sorted and merged, so we can stop once blk.start >= candidate.end.
    for (const auto& blk : blocked) {
        if (blk.start_epoch_sec >= candidate.end_epoch_sec) {
            break;
        }
        if (detail::intervals_overlap(candidate, blk)) {
            return true;
        }
    }
    return false;
}

}  // namespace

std::vector<TimeRange> generate_available_slots(
    const std::vector<TimeRange>& working_windows,
    const std::vector<TimeRange>& break_windows,
    const std::vector<ExistingAppointment>& existing_appointments,
    std::int32_t slot_minutes,
    std::optional<std::int64_t> min_start_epoch_sec
) {
    if (slot_minutes <= 0) {
        throw std::invalid_argument("slot_minutes must be greater than 0");
    }
    if (static_cast<std::int64_t>(slot_minutes) > std::numeric_limits<std::int64_t>::max() / 60) {
        throw std::invalid_argument("slot_minutes is too large");
    }
    const std::int64_t slot_sec = static_cast<std::int64_t>(slot_minutes) * 60;

    for (const auto& w : working_windows) {
        detail::validate_range(w, "working_windows");
    }
    for (const auto& b : break_windows) {
        detail::validate_range(b, "break_windows");
    }
    for (const auto& appt : existing_appointments) {
        detail::validate_range(
            TimeRange{appt.start_epoch_sec, appt.end_epoch_sec},
            "existing_appointments"
        );
    }

    if (working_windows.empty()) {
        return {};
    }

    const std::vector<TimeRange> merged_working = detail::merge_sorted_ranges(working_windows);

    std::vector<TimeRange> raw_blocked = break_windows;
    for (const auto& appt : existing_appointments) {
        if (detail::is_blocking_status(appt.status)) {
            raw_blocked.push_back(TimeRange{appt.start_epoch_sec, appt.end_epoch_sec});
        }
    }
    const std::vector<TimeRange> merged_blocked = detail::merge_sorted_ranges(std::move(raw_blocked));

    std::vector<TimeRange> available_slots;
    for (const auto& window : merged_working) {
        for (std::int64_t cursor = window.start_epoch_sec;
             cursor <= window.end_epoch_sec - slot_sec;
             cursor += slot_sec) {
            if (min_start_epoch_sec.has_value() && cursor < *min_start_epoch_sec) {
                continue;
            }
            const TimeRange candidate{cursor, cursor + slot_sec};
            if (!overlaps_any(candidate, merged_blocked)) {
                available_slots.push_back(candidate);
            }
        }
    }

    return available_slots;
}

}  // namespace calldoc
