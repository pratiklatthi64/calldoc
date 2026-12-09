#include "calldoc/engine_smoke.hpp"

#include <cassert>
#include <iostream>

int main() {
    const std::string status = calldoc::engine_health_status();
    assert(status == "calldoc-cpp-engine-ok");
    std::cout << "smoke_test passed: " << status << "\n";
    return 0;
}
