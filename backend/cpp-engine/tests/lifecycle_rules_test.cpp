#include "calldoc/lifecycle_rules.hpp"

#include <array>
#include <cassert>
#include <iostream>

namespace {

using calldoc::AppointmentStatus;
using calldoc::TransitionResult;
using calldoc::to_string;
using calldoc::validate_status_transition;

bool expected_allowed(AppointmentStatus from, AppointmentStatus to) {
    if (from == AppointmentStatus::Requested) {
        return to == AppointmentStatus::Confirmed || to == AppointmentStatus::Cancelled;
    }
    if (from == AppointmentStatus::Confirmed) {
        return to == AppointmentStatus::Cancelled ||
               to == AppointmentStatus::Completed ||
               to == AppointmentStatus::NoShow;
    }
    return false;
}

void test_full_transition_matrix() {
    constexpr std::array<AppointmentStatus, 5> kAllStatuses = {
        AppointmentStatus::Requested,
        AppointmentStatus::Confirmed,
        AppointmentStatus::Cancelled,
        AppointmentStatus::Completed,
        AppointmentStatus::NoShow,
    };

    for (const auto from : kAllStatuses) {
        for (const auto to : kAllStatuses) {
            const TransitionResult res = validate_status_transition(from, to);
            const bool should_allow = expected_allowed(from, to);

            assert(res.allowed == should_allow);
            assert(res.from_status == from);
            assert(res.to_status == to);
            if (should_allow) {
                assert(res.code.empty());
                assert(res.message.empty());
            } else {
                assert(res.code == "INVALID_STATE_TRANSITION");
                assert(!res.message.empty());
            }
        }
    }
}

void test_status_string_names() {
    assert(to_string(AppointmentStatus::Requested) == "requested");
    assert(to_string(AppointmentStatus::Confirmed) == "confirmed");
    assert(to_string(AppointmentStatus::Cancelled) == "cancelled");
    assert(to_string(AppointmentStatus::Completed) == "completed");
    assert(to_string(AppointmentStatus::NoShow) == "no_show");
}

}  // namespace

int main() {
    test_full_transition_matrix();
    test_status_string_names();
    std::cout << "lifecycle_rules_test passed (all 25 transitions verified)\n";
    return 0;
}
