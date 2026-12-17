#include <algorithm>
#include <charconv>
#include <string>
#include <utility>

std::string solve(const std::string& input) {
    const char* end = input.data() + input.size();
    int n;
    long long x;
    const auto first = std::from_chars(input.data(), end, n);
    std::from_chars(first.ptr + 1, end, x);

    // Pair ordering maximizes total first, then the number of jobs.
    using Score = std::pair<long long, int>;
    Score previous{0, 0}, best{0, 0};
    for (int i = 0; i < n; ++i) {
        x = (x * 16807) % 2147483647;
        const Score take{previous.first + x % 31, previous.second + 1};
        previous = best;
        best = std::max(best, take);
    }
    return std::to_string(best.first) + " " + std::to_string(best.second);
}
