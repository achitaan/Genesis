#include <array>
#include <charconv>
#include <string>

std::string solve(const std::string& s) {
    std::array<int, 40001> count{};
    int n = 0;
    const char* end = s.data() + s.size();
    for (const char* p = s.data(); p < end;) {
        int x;
        p = std::from_chars(p + (*p == '+'), end, x).ptr;
        ++count[x + 20000];
        ++n;
        if (p != end) ++p;
    }
    std::string result;
    int i = 0, before = 0;
    for (int k : {0, n / 2, 95 * (n - 1) / 100, n - 1}) {
        while (before + count[i] <= k) before += count[i++];
        if (!result.empty()) result += ' ';
        result += std::to_string(i - 20000);
    }
    return result;
}
