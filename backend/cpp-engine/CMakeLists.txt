cmake_minimum_required(VERSION 3.20)
project(calldoc_cpp_engine LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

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
