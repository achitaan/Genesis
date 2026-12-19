#include <sstream>
#include <string>

std::string solve(const std::string& s) {
    std::istringstream in(s);
    int prev, next, best = -20001, first = 0;
    in >> prev;
    long long gain = 0;
    for (int i = 0; in >> next; ++i) {
        int d = next - prev;
        if (d > 0) gain += d;
        if (d > best) {
            best = d;
            first = i;
        }
        prev = next;
    }
    return std::to_string(gain) + " " + std::to_string(best) + " " + std::to_string(first);
}
