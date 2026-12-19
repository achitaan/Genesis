#include <algorithm>
#include <charconv>
#include <string>

std::string solve(const std::string& s) {
    const char* p = s.data();
    const char* end = p + s.size();
    int n = 0, level = 0, zeros = 0;
    long long x = 0;
    auto split = std::from_chars(p + (*p == '+'), end, n).ptr;
    p = split + 1;
    std::from_chars(p + (*p == '+'), end, x);
    for (int i = 0; i < n; ++i) {
        x = x * 48271 % 2147483647;
        level = std::clamp(level + int(x % 101) - 50, 0, 500);
        zeros += level == 0;
    }
    return std::to_string(level) + " " + std::to_string(zeros);
}
