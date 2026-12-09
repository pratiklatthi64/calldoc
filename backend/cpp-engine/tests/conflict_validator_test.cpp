#include "calldoc/conflict_validator.hpp"

#include <cassert>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {

using calldoc::AppointmentStatus;
using calldoc::ConflictCheckResult;
using calldoc::ExistingAppointment;
using calldoc::TimeRange;
using calldoc::check_appointment_conflict;

constexpr std::int64_t kHour = 3600;
constexpr std::int64_t kMin = 60;
constexpr std::int64_t kDayStart = 1796860800;

std::int64_t at_hm(std::int64_t hour, std::int64_t minute) {
    return kDayStart + hour * kHour + minute * kMin;
}

void test_adjacent_appointments_do_not_conflict() {
    const std::vector<ExistingAppointment> existing = {
        {at_hm(9, 0), at_hm(9, 15), AppointmentStatus::Confirmed},
        {at_hm(9, 30), at_hm(9, 45), AppointmentStatus::Requested},
    };
    // Exactly touches 09:15 on the left and 09:30 on the right
    const ConflictCheckResult res = check_appointment_conflict(
        TimeRange{at_hm(9, 15), at_hm(9, 30)},
        existing
    );
    assert(!res.has_conflict);
    assert(res.code.empty());
}

void test_overlapping_and_exact_duplicate_appointments() {
    const std::vector<ExistingAppointment> existing = {
        {at_hm(9, 15), at_hm(9, 30), AppointmentStatus::Confirmed},
    };

    // Exact match
    const auto exact = check_appointment_conflict(TimeRange{at_hm(9, 15), at_hm(9, 30)}, existing);
    assert(exact.has_conflict);
    assert(exact.code == "APPOINTMENT_CONFLICT");

    // Partial overlap from left (09:05 - 09:20)
    const auto left_overlap = check_appointment_conflict(TimeRange{at_hm(9, 5), at_hm(9, 20)}, existing);
    assert(left_overlap.has_conflict);
    assert(left_overlap.code == "APPOINTMENT_CONFLICT");

    // Partial overlap from right (09:25 - 09:40)
    const auto right_overlap = check_appointment_conflict(TimeRange{at_hm(9, 25), at_hm(9, 40)}, existing);
    assert(right_overlap.has_conflict);
    assert(right_overlap.code == "APPOINTMENT_CONFLICT");

    // Enclosing interval (09:00 - 10:00)
    const auto enclosing = check_appointment_conflict(TimeRange{at_hm(9, 0), at_hm(10, 0)}, existing);
    assert(enclosing.has_conflict);
    assert(enclosing.code == "APPOINTMENT_CONFLICT");
}

void test_inactive_statuses_do_not_conflict() {
    const std::vector<ExistingAppointment> existing = {
        {at_hm(9, 0), at_hm(9, 15), AppointmentStatus::Cancelled},
        {at_hm(9, 0), at_hm(9, 15), AppointmentStatus::Completed},
        {at_hm(9, 0), at_hm(9, 15), AppointmentStatus::NoShow},
    };
    const auto res = check_appointment_conflict(TimeRange{at_hm(9, 0), at_hm(9, 15)}, existing);
    assert(!res.has_conflict);
}

void test_working_hours_and_breaks() {
    const std::vector<TimeRange> working = {
        {at_hm(9, 0), at_hm(10, 0)},
        {at_hm(10, 0), at_hm(11, 0)},  // Adjacent working blocks should merge
    };
    const std::vector<TimeRange> breaks = {
        {at_hm(10, 30), at_hm(10, 45)},
    };

    // Spanning adjacent working blocks is valid
    const auto ok_span = check_appointment_conflict(
        TimeRange{at_hm(9, 45), at_hm(10, 15)},
        {},
        working,
        breaks
    );
    assert(!ok_span.has_conflict);

    // Outside working hours
    const auto outside = check_appointment_conflict(
        TimeRange{at_hm(10, 50), at_hm(11, 5)},
        {},
        working,
        breaks
    );
    assert(outside.has_conflict);
    assert(outside.code == "OUTSIDE_WORKING_HOURS");

    // Overlaps break
    const auto in_break = check_appointment_conflict(
        TimeRange{at_hm(10, 20), at_hm(10, 35)},
        {},
        working,
        breaks
    );
    assert(in_break.has_conflict);
    assert(in_break.code == "APPOINTMENT_CONFLICT");
}

void test_invalid_candidate_and_invalid_reference_inputs() {
    const auto zero_len = check_appointment_conflict(TimeRange{at_hm(9, 0), at_hm(9, 0)}, {});
    assert(zero_len.has_conflict);
    assert(zero_len.code == "INVALID_TIME_RANGE");

    const auto reversed = check_appointment_conflict(TimeRange{at_hm(9, 30), at_hm(9, 15)}, {});
    assert(reversed.has_conflict);
    assert(reversed.code == "INVALID_TIME_RANGE");

    bool threw = false;
    try {
        check_appointment_conflict(
            TimeRange{at_hm(9, 0), at_hm(9, 15)},
            {{at_hm(10, 0), at_hm(9, 45), AppointmentStatus::Confirmed}}
        );
    } catch (const std::invalid_argument&) {
        threw = true;
    }
    assert(threw);
}

}  // namespace

int main() {
    test_adjacent_appointments_do_not_conflict();
    test_overlapping_and_exact_duplicate_appointments();
    test_inactive_statuses_do_not_conflict();
    test_working_hours_and_breaks();
    test_invalid_candidate_and_invalid_reference_inputs();
    std::cout << "conflict_validator_test passed\n";
    return 0;
}
