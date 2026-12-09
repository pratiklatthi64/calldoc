#pragma once

#include <cstdint>
#include <string>

namespace calldoc {

// Half-open UTC interval [start_epoch_sec, end_epoch_sec).
struct TimeRange {
    std::int64_t start_epoch_sec = 0;
    std::int64_t end_epoch_sec = 0;

    bool operator==(const TimeRange& other) const noexcept {
        return start_epoch_sec == other.start_epoch_sec &&
               end_epoch_sec == other.end_epoch_sec;
    }

    bool operator!=(const TimeRange& other) const noexcept {
        return !(*this == other);
    }
};

enum class AppointmentStatus {
    Requested,
    Confirmed,
    Cancelled,
    Completed,
    NoShow
};

struct ExistingAppointment {
    std::int64_t start_epoch_sec = 0;
    std::int64_t end_epoch_sec = 0;
    AppointmentStatus status = AppointmentStatus::Requested;
};

struct ConflictCheckResult {
    bool has_conflict = false;
    std::string code;
    std::string message;
};

struct TransitionResult {
    bool allowed = false;
    AppointmentStatus from_status = AppointmentStatus::Requested;
    AppointmentStatus to_status = AppointmentStatus::Requested;
    std::string code;
    std::string message;
};

}  // namespace calldoc
