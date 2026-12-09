#pragma once

#include "calldoc/domain_types.hpp"

#include <algorithm>
#include <stdexcept>
#include <string>
#include <vector>

namespace calldoc::detail {

inline void validate_range(const TimeRange& range, const char* label) {
    if (range.end_epoch_sec <= range.start_epoch_sec) {
        throw std::invalid_argument(
            std::string(label) + ": end_epoch_sec must be greater than start_epoch_sec"
        );
    }
}

inline bool is_blocking_status(AppointmentStatus status) noexcept {
    return status == AppointmentStatus::Requested ||
           status == AppointmentStatus::Confirmed;
}

inline bool intervals_overlap(const TimeRange& a, const TimeRange& b) noexcept {
    return a.start_epoch_sec < b.end_epoch_sec &&
           b.start_epoch_sec < a.end_epoch_sec;
}

inline std::vector<TimeRange> merge_sorted_ranges(std::vector<TimeRange> ranges) {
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

}  // namespace calldoc::detail
