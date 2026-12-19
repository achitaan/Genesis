#include <array>
#include <sstream>
#include <string>

std::string solve(const std::string& s) {
    std::istringstream input(s);
    std::array<int, 40001> counts{};
    int n = 0;
    for (int x; input >> x; ++n) ++counts[x + 20000];

    int value = -20000, consumed = 0;
    std::string result;
    for (int rank : std::array{0, n / 2, 95 * (n - 1) / 100, n - 1}) {
        while (consumed + counts[value + 20000] <= rank) {
            consumed += counts[value + 20000];
            ++value;
        }
        if (!result.empty()) result += ' ';
        result += std::to_string(value);
    }
    return result;
}
