#include "calldoc/lifecycle_rules.hpp"

namespace calldoc {
namespace {

bool is_transition_allowed(AppointmentStatus from, AppointmentStatus to) noexcept {
    switch (from) {
        case AppointmentStatus::Requested:
            return to == AppointmentStatus::Confirmed ||
                   to == AppointmentStatus::Cancelled;
        case AppointmentStatus::Confirmed:
            return to == AppointmentStatus::Cancelled ||
                   to == AppointmentStatus::Completed ||
                   to == AppointmentStatus::NoShow;
        case AppointmentStatus::Cancelled:
        case AppointmentStatus::Completed:
        case AppointmentStatus::NoShow:
            return false;
    }
    return false;
}

}  // namespace

std::string to_string(AppointmentStatus status) {
    switch (status) {
        case AppointmentStatus::Requested:
            return "requested";
        case AppointmentStatus::Confirmed:
            return "confirmed";
        case AppointmentStatus::Cancelled:
            return "cancelled";
        case AppointmentStatus::Completed:
            return "completed";
        case AppointmentStatus::NoShow:
            return "no_show";
    }
    return "unknown";
}

TransitionResult validate_status_transition(
    AppointmentStatus current_status,
    AppointmentStatus target_status
) {
    if (is_transition_allowed(current_status, target_status)) {
        return TransitionResult{
            true,
            current_status,
            target_status,
            "",
            ""
        };
    }

    return TransitionResult{
        false,
        current_status,
        target_status,
        "INVALID_STATE_TRANSITION",
        "Transition from '" + to_string(current_status) +
            "' to '" + to_string(target_status) + "' is not allowed"
    };
}

}  // namespace calldoc
