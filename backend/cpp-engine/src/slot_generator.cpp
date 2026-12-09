#include "calldoc/slot_generator.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <string>

namespace calldoc {
namespace {

void validate_range(const TimeRange& range, const char* label) {
    if (range.end_epoch_sec <= range.start_epoch_sec) {
        throw std::invalid_argument(
            std::string(label) + ": end_epoch_sec must be greater than start_epoch_sec"
        );
    }
}

bool is_blocking_status(AppointmentStatus status) noexcept {
    return status == AppointmentStatus::Requested ||
           status == AppointmentStatus::Confirmed;
}

std::vector<TimeRange> merge_sorted_ranges(std::vector<TimeRange> ranges) {
    if (ranges.empty()) {
        return {};
    }
    std::sort(ranges.begin(), ranges.end(), [](const TimeRange& a, const TimeRange& b) {
        if (a.start_epoch_sec != b.start_epoch_sec) {
            return a.start_epoch_sec < b.start_epoch_sec;
        }
        return a.end_epoch_sec < b.end_epoch_sec;
    });

    std::vector<TimeRange> merged;
    merged.reserve(ranges.size());
    merged.push_back(ranges.front());
    for (std::size_t i = 1; i < ranges.size(); ++i) {
        TimeRange& back = merged.back();
        if (ranges[i].start_epoch_sec <= back.end_epoch_sec) {
            back.end_epoch_sec = std::max(back.end_epoch_sec, ranges[i].end_epoch_sec);
        } else {
            merged.push_back(ranges[i]);
        }
    }
    return merged;
}

bool overlaps_any(const TimeRange& candidate, const std::vector<TimeRange>& blocked) noexcept {
    // `blocked` is sorted and merged, so we can stop once blk.start >= candidate.end.
    for (const auto& blk : blocked) {
        if (blk.start_epoch_sec >= candidate.end_epoch_sec) {
            break;
        }
        if (candidate.start_epoch_sec < blk.end_epoch_sec &&
            blk.start_epoch_sec < candidate.end_epoch_sec) {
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
        validate_range(w, "working_windows");
    }
    for (const auto& b : break_windows) {
        validate_range(b, "break_windows");
    }
    for (const auto& appt : existing_appointments) {
        validate_range(TimeRange{appt.start_epoch_sec, appt.end_epoch_sec}, "existing_appointments");
    }

    if (working_windows.empty()) {
        return {};
    }

    const std::vector<TimeRange> merged_working = merge_sorted_ranges(working_windows);

    std::vector<TimeRange> raw_blocked = break_windows;
    for (const auto& appt : existing_appointments) {
        if (is_blocking_status(appt.status)) {
            raw_blocked.push_back(TimeRange{appt.start_epoch_sec, appt.end_epoch_sec});
        }
    }
    const std::vector<TimeRange> merged_blocked = merge_sorted_ranges(std::move(raw_blocked));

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
