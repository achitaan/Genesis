#include <algorithm>
#include <charconv>
#include <string>

std::string solve(const std::string& s) {
    int n;
    long long x;
    const char* end = s.data() + s.size();
    auto split = std::from_chars(s.data(), end, n).ptr;
    std::from_chars(split + 1, end, x);
    int level = 0, empty = 0;
    for (int i = 0; i < n; ++i) {
        x = x * 48271 % 2147483647;
        level = std::clamp(level + static_cast<int>(x % 101) - 50, 0, 500);
        if (level == 0) ++empty;
    }
    return std::to_string(level) + " " + std::to_string(empty);
}
