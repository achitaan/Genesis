#include <sstream>
#include <string>

std::string solve(const std::string& s) {
    std::istringstream in(s);
    long long total;
    in >> total;
    long long low = total;
    int first = 0, change;
    for (int i = 1; in >> change; ++i) {
        total += change;
        if (total < low) {
            low = total;
            first = i;
        }
    }
    return std::to_string(total) + " " + std::to_string(low) + " " + std::to_string(first);
}
