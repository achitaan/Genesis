#include <algorithm>
#include <charconv>
#include <string>

std::string solve(const std::string& s) {
    const char* end = s.data() + s.size();
    int n;
    long long x;
    const char* p = std::from_chars(s.data() + (s[0] == '+'), end, n).ptr + 1;
    std::from_chars(p + (*p == '+'), end, x);
    int level = 0, empty = 0;
    for (int i = 0; i < n; ++i) {
        x = (x * 48271) % 2147483647;
        level = std::clamp(level + int(x % 101) - 50, 0, 500);
        if (level == 0) ++empty;
    }
    return std::to_string(level) + " " + std::to_string(empty);
}
