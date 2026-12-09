#include "calldoc/conflict_validator.hpp"
#include "calldoc/domain_types.hpp"
#include "calldoc/engine_smoke.hpp"
#include "calldoc/lifecycle_rules.hpp"
#include "calldoc/slot_generator.hpp"

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <optional>
#include <string>
#include <vector>

namespace py = pybind11;

PYBIND11_MODULE(calldoc_cpp, m) {
    m.doc() = "CallDoc deterministic C++ scheduling and appointment rules engine";

    py::enum_<calldoc::AppointmentStatus>(m, "AppointmentStatus")
        .value("Requested", calldoc::AppointmentStatus::Requested)
        .value("Confirmed", calldoc::AppointmentStatus::Confirmed)
        .value("Cancelled", calldoc::AppointmentStatus::Cancelled)
        .value("Completed", calldoc::AppointmentStatus::Completed)
        .value("NoShow", calldoc::AppointmentStatus::NoShow);

    py::class_<calldoc::TimeRange>(m, "TimeRange")
        .def(py::init<>())
        .def(py::init<std::int64_t, std::int64_t>(),
             py::arg("start_epoch_sec"),
             py::arg("end_epoch_sec"))
        .def_readwrite("start_epoch_sec", &calldoc::TimeRange::start_epoch_sec)
        .def_readwrite("end_epoch_sec", &calldoc::TimeRange::end_epoch_sec)
        .def("__eq__", &calldoc::TimeRange::operator==)
        .def("__repr__", [](const calldoc::TimeRange& r) {
            return "TimeRange(start_epoch_sec=" + std::to_string(r.start_epoch_sec) +
                   ", end_epoch_sec=" + std::to_string(r.end_epoch_sec) + ")";
        });

    py::class_<calldoc::ExistingAppointment>(m, "ExistingAppointment")
        .def(py::init<>())
        .def(py::init<std::int64_t, std::int64_t, calldoc::AppointmentStatus>(),
             py::arg("start_epoch_sec"),
             py::arg("end_epoch_sec"),
             py::arg("status") = calldoc::AppointmentStatus::Requested)
        .def_readwrite("start_epoch_sec", &calldoc::ExistingAppointment::start_epoch_sec)
        .def_readwrite("end_epoch_sec", &calldoc::ExistingAppointment::end_epoch_sec)
        .def_readwrite("status", &calldoc::ExistingAppointment::status)
        .def("__repr__", [](const calldoc::ExistingAppointment& a) {
            return "ExistingAppointment(start_epoch_sec=" + std::to_string(a.start_epoch_sec) +
                   ", end_epoch_sec=" + std::to_string(a.end_epoch_sec) +
                   ", status='" + calldoc::to_string(a.status) + "')";
        });

    py::class_<calldoc::ConflictCheckResult>(m, "ConflictCheckResult")
        .def_readonly("has_conflict", &calldoc::ConflictCheckResult::has_conflict)
        .def_readonly("code", &calldoc::ConflictCheckResult::code)
        .def_readonly("message", &calldoc::ConflictCheckResult::message)
        .def("__repr__", [](const calldoc::ConflictCheckResult& r) {
            return "ConflictCheckResult(has_conflict=" +
                   std::string(r.has_conflict ? "True" : "False") +
                   ", code='" + r.code + "', message='" + r.message + "')";
        });

    py::class_<calldoc::TransitionResult>(m, "TransitionResult")
        .def_readonly("allowed", &calldoc::TransitionResult::allowed)
        .def_readonly("from_status", &calldoc::TransitionResult::from_status)
        .def_readonly("to_status", &calldoc::TransitionResult::to_status)
        .def_readonly("code", &calldoc::TransitionResult::code)
        .def_readonly("message", &calldoc::TransitionResult::message)
        .def("__repr__", [](const calldoc::TransitionResult& r) {
            return "TransitionResult(allowed=" +
                   std::string(r.allowed ? "True" : "False") +
                   ", from_status='" + calldoc::to_string(r.from_status) +
                   "', to_status='" + calldoc::to_string(r.to_status) +
                   "', code='" + r.code + "')";
        });

    m.def("engine_health_status", &calldoc::engine_health_status,
          "Return C++ engine health status string.");

    m.def("status_to_string", &calldoc::to_string,
          py::arg("status"),
          "Convert AppointmentStatus enum to canonical lowercase database string.");

    m.def("generate_available_slots", &calldoc::generate_available_slots,
          py::arg("working_windows"),
          py::arg("break_windows"),
          py::arg("existing_appointments"),
          py::arg("slot_minutes"),
          py::arg("min_start_epoch_sec") = std::nullopt,
          py::call_guard<py::gil_scoped_release>(),
          "Generate sorted available appointment slots in UTC epoch seconds.");

    m.def("check_appointment_conflict", &calldoc::check_appointment_conflict,
          py::arg("candidate"),
          py::arg("existing_appointments"),
          py::arg("working_windows") = std::vector<calldoc::TimeRange>{},
          py::arg("break_windows") = std::vector<calldoc::TimeRange>{},
          py::call_guard<py::gil_scoped_release>(),
          "Check whether a candidate TimeRange conflicts with active appointments or breaks.");

    m.def("validate_status_transition", &calldoc::validate_status_transition,
          py::arg("current_status"),
          py::arg("target_status"),
          "Validate an appointment lifecycle transition.");
}
