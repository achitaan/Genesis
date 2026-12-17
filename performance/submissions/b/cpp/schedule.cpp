#include <algorithm>
#include <sstream>
#include <string>
#include <utility>

std::string solve(const std::string& input) {
    std::istringstream stream(input);
    int n;
    long long x;
    stream >> n >> x;
    using Score = std::pair<int, int>;
    Score earlier{0, 0}, best{0, 0};
    for (int i = 0; i < n; ++i) {
        x = (x * 16807) % 2147483647;
        Score take{earlier.first + static_cast<int>(x % 31), earlier.second + 1};
        Score next = std::max(best, take);
        earlier = best;
        best = next;
    }
    return std::to_string(best.first) + " " + std::to_string(best.second);
}
