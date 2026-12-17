#include <cstdint>
#include <sstream>
#include <string>

std::string solve(const std::string& input) {
    std::istringstream in(input);
    int n;
    std::uint32_t x;
    in >> n >> x;
    for (int i = 0; i < n; ++i) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
    }
    return std::to_string(x);
}
