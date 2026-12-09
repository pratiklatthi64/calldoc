cmake_minimum_required(VERSION 3.20)
project(calldoc_cpp_engine LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(CALLDOC_BUILD_PYTHON_MODULE "Build pybind11 Python extension module" ON)

add_library(calldoc_engine STATIC
    src/engine_smoke.cpp
    src/slot_generator.cpp
    src/conflict_validator.cpp
    src/lifecycle_rules.cpp
)

target_include_directories(calldoc_engine
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/include
)

set_target_properties(calldoc_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

if(MSVC)
    target_compile_options(calldoc_engine PRIVATE /W4)
else()
    target_compile_options(calldoc_engine PRIVATE -Wall -Wextra -Wpedantic)
endif()

enable_testing()

add_executable(calldoc_engine_smoke_test
    tests/smoke_test.cpp
)

target_link_libraries(calldoc_engine_smoke_test
    PRIVATE
        calldoc_engine
)

if(MSVC)
    target_compile_options(calldoc_engine_smoke_test PRIVATE /W4)
else()
    target_compile_options(calldoc_engine_smoke_test PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_test(NAME smoke_test COMMAND calldoc_engine_smoke_test)

add_executable(calldoc_slot_generator_test
    tests/slot_generator_test.cpp
)

target_link_libraries(calldoc_slot_generator_test
    PRIVATE
        calldoc_engine
)

if(MSVC)
    target_compile_options(calldoc_slot_generator_test PRIVATE /W4)
else()
    target_compile_options(calldoc_slot_generator_test PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_test(NAME slot_generator_test COMMAND calldoc_slot_generator_test)

add_executable(calldoc_conflict_validator_test
    tests/conflict_validator_test.cpp
)

target_link_libraries(calldoc_conflict_validator_test
    PRIVATE
        calldoc_engine
)

if(MSVC)
    target_compile_options(calldoc_conflict_validator_test PRIVATE /W4)
else()
    target_compile_options(calldoc_conflict_validator_test PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_test(NAME conflict_validator_test COMMAND calldoc_conflict_validator_test)

add_executable(calldoc_lifecycle_rules_test
    tests/lifecycle_rules_test.cpp
)

target_link_libraries(calldoc_lifecycle_rules_test
    PRIVATE
        calldoc_engine
)

if(MSVC)
    target_compile_options(calldoc_lifecycle_rules_test PRIVATE /W4)
else()
    target_compile_options(calldoc_lifecycle_rules_test PRIVATE -Wall -Wextra -Wpedantic)
endif()

add_test(NAME lifecycle_rules_test COMMAND calldoc_lifecycle_rules_test)

if(CALLDOC_BUILD_PYTHON_MODULE)
    find_package(Python3 3.10 COMPONENTS Interpreter Development.Module REQUIRED)
    execute_process(
        COMMAND "${Python3_EXECUTABLE}" -m pybind11 --cmakedir
        OUTPUT_VARIABLE CALLDOC_PYBIND11_CMAKE_DIR
        OUTPUT_STRIP_TRAILING_WHITESPACE
        RESULT_VARIABLE CALLDOC_PYBIND11_RESULT
    )
    if(NOT CALLDOC_PYBIND11_RESULT EQUAL 0)
        message(FATAL_ERROR "Failed to locate pybind11 CMake directory via '${Python3_EXECUTABLE} -m pybind11 --cmakedir'. Ensure pybind11 is installed.")
    endif()

    string(REGEX REPLACE "^\"|\"$" "" CALLDOC_PYBIND11_CMAKE_DIR "${CALLDOC_PYBIND11_CMAKE_DIR}")
    file(TO_CMAKE_PATH "${CALLDOC_PYBIND11_CMAKE_DIR}" CALLDOC_PYBIND11_CMAKE_DIR)
    if(NOT pybind11_DIR)
        set(pybind11_DIR "${CALLDOC_PYBIND11_CMAKE_DIR}" CACHE PATH "pybind11 CMake config directory" FORCE)
    endif()
    list(APPEND CMAKE_PREFIX_PATH "${CALLDOC_PYBIND11_CMAKE_DIR}")
    find_package(pybind11 CONFIG REQUIRED)

    pybind11_add_module(calldoc_cpp src/pybind_module.cpp)
    target_link_libraries(calldoc_cpp PRIVATE calldoc_engine)
    if(MSVC)
        target_compile_options(calldoc_cpp PRIVATE /W4)
    else()
        target_compile_options(calldoc_cpp PRIVATE -Wall -Wextra -Wpedantic)
    endif()
endif()
