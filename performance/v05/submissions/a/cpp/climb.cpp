#include <sstream>
#include <string>

std::string solve(const std::string& s) {
    std::istringstream input(s);
    int previous;
    input >> previous;
    long long ascent = 0;
    int largest = -20000, first = 0;
    for (int i = 0, current; input >> current; ++i) {
        int change = current - previous;
        if (change > 0) ascent += change;
        if (change > largest) {
            largest = change;
            first = i;
        }
        previous = current;
    }
    return std::to_string(ascent) + " " + std::to_string(largest) + " " + std::to_string(first);
}
