#include "calldoc/slot_generator.hpp"

#include <cassert>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {

using calldoc::AppointmentStatus;
using calldoc::ExistingAppointment;
using calldoc::TimeRange;
using calldoc::generate_available_slots;

constexpr std::int64_t kHour = 3600;
constexpr std::int64_t kMin = 60;
constexpr std::int64_t kDayStart = 1796860800;  // Arbitrary UTC midnight baseline

std::int64_t at_hm(std::int64_t hour, std::int64_t minute) {
    return kDayStart + hour * kHour + minute * kMin;
}

void test_normal_schedule_and_breaks() {
    const std::vector<TimeRange> working = {
        {at_hm(9, 0), at_hm(10, 0)},
        {at_hm(11, 0), at_hm(12, 0)}
    };
    const std::vector<TimeRange> breaks = {
        {at_hm(9, 30), at_hm(9, 45)}
    };
    const auto slots = generate_available_slots(working, breaks, {}, 15);
    // 09:00..10:00 (4 slots minus 1 break = 3) + 11:00..12:00 (4 slots) = 7
    assert(slots.size() == 7);
    assert((slots[0] == TimeRange{at_hm(9, 0), at_hm(9, 15)}));
    assert((slots[1] == TimeRange{at_hm(9, 15), at_hm(9, 30)}));
    assert((slots[2] == TimeRange{at_hm(9, 45), at_hm(10, 0)}));
    assert((slots[3] == TimeRange{at_hm(11, 0), at_hm(11, 15)}));
}

void test_active_vs_inactive_appointments_and_boundaries() {
    const std::vector<TimeRange> working = {{at_hm(9, 0), at_hm(10, 0)}};
    const std::vector<ExistingAppointment> appts = {
        // Active: blocks 09:00-09:15; adjacent 09:15-09:30 remains open
        {at_hm(9, 0), at_hm(9, 15), AppointmentStatus::Confirmed},
        // Inactive statuses must NOT block
        {at_hm(9, 15), at_hm(9, 30), AppointmentStatus::Cancelled},
        {at_hm(9, 30), at_hm(9, 45), AppointmentStatus::Completed},
        {at_hm(9, 45), at_hm(10, 0), AppointmentStatus::NoShow},
    };
    const auto slots = generate_available_slots(working, {}, appts, 15);
    assert(slots.size() == 3);
    assert((slots[0] == TimeRange{at_hm(9, 15), at_hm(9, 30)}));
    assert((slots[1] == TimeRange{at_hm(9, 30), at_hm(9, 45)}));
    assert((slots[2] == TimeRange{at_hm(9, 45), at_hm(10, 0)}));

    // Off-grid Requested appointment blocks any overlapping slot
    const std::vector<ExistingAppointment> off_grid = {
        {at_hm(9, 5), at_hm(9, 20), AppointmentStatus::Requested},
    };
    const auto slots_off_grid = generate_available_slots(working, {}, off_grid, 15);
    assert(slots_off_grid.size() == 2);
    assert((slots_off_grid[0] == TimeRange{at_hm(9, 30), at_hm(9, 45)}));
    assert((slots_off_grid[1] == TimeRange{at_hm(9, 45), at_hm(10, 0)}));
}

void test_min_start_and_merged_windows_and_short_window() {
    // Unsorted + overlapping working windows -> merged cleanly without duplicates
    const std::vector<TimeRange> working = {
        {at_hm(9, 15), at_hm(10, 0)},
        {at_hm(9, 0), at_hm(9, 30)}
    };
    const auto slots = generate_available_slots(working, {}, {}, 15, at_hm(9, 30));
    assert(slots.size() == 2);
    assert((slots[0] == TimeRange{at_hm(9, 30), at_hm(9, 45)}));
    assert((slots[1] == TimeRange{at_hm(9, 45), at_hm(10, 0)}));

    // Window shorter than slot_minutes -> empty
    const auto short_slots = generate_available_slots({{at_hm(9, 0), at_hm(9, 10)}}, {}, {}, 15);
    assert(short_slots.empty());

    // Empty working windows -> empty
    const auto empty_slots = generate_available_slots({}, {}, {}, 15);
    assert(empty_slots.empty());
}

void test_invalid_inputs_throw() {
    auto expect_invalid = [](auto fn) {
        bool threw = false;
        try {
            fn();
        } catch (const std::invalid_argument&) {
            threw = true;
        }
        assert(threw);
    };

    expect_invalid([]() {
        generate_available_slots({{at_hm(9, 0), at_hm(10, 0)}}, {}, {}, 0);
    });
    expect_invalid([]() {
        generate_available_slots({{at_hm(9, 0), at_hm(10, 0)}}, {}, {}, -15);
    });
    expect_invalid([]() {
        generate_available_slots({{at_hm(10, 0), at_hm(10, 0)}}, {}, {}, 15);
    });
    expect_invalid([]() {
        generate_available_slots(
            {{at_hm(9, 0), at_hm(10, 0)}},
            {{at_hm(9, 30), at_hm(9, 15)}},
            {},
            15
        );
    });
    expect_invalid([]() {
        generate_available_slots(
            {{at_hm(9, 0), at_hm(10, 0)}},
            {},
            {{at_hm(9, 30), at_hm(9, 30), AppointmentStatus::Confirmed}},
            15
        );
    });
}

}  // namespace

int main() {
    test_normal_schedule_and_breaks();
    test_active_vs_inactive_appointments_and_boundaries();
    test_min_start_and_merged_windows_and_short_window();
    test_invalid_inputs_throw();
    std::cout << "slot_generator_test passed\n";
    return 0;
}
