#include <sstream>
#include <string>

std::string solve(const std::string& input) {
    std::istringstream stream(input);
    int threshold;
    stream >> threshold;
    int start = -1, longest = 0, run = 0, excess = 0;
    int index = 0, value;
    while (stream >> value) {
        if (value > threshold) {
            excess += value - threshold;
            ++run;
            if (run > longest) {
                longest = run;
                start = index + 1 - run;
            }
        } else {
            run = 0;
        }
        ++index;
    }
    return std::to_string(start) + " " + std::to_string(longest) + " " + std::to_string(excess);
}
