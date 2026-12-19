#include <array>
#include <sstream>
#include <string>

std::string solve(const std::string& s) {
    std::array<int, 40001> freq{};
    std::istringstream in(s);
    int n = 0;
    for (int x; in >> x; ++n) ++freq[x + 20000];
    auto at = [&](int rank) {
        int i = 0;
        while (rank >= freq[i]) rank -= freq[i++];
        return std::to_string(i - 20000);
    };
    return at(0) + " " + at(n / 2) + " " + at(95 * (n - 1) / 100) + " " + at(n - 1);
}
