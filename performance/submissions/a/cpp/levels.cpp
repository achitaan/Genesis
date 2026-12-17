#include <sstream>
#include <string>

std::string solve(const std::string& input) {
    std::istringstream in(input);
    int threshold;
    in >> threshold;
    int bestStart = -1, bestLength = 0, runLength = 0;
    int index = 0, excess = 0;
    for (int value; in >> value; ++index) {
        if (value > threshold) {
            excess += value - threshold;
            ++runLength;
            if (runLength > bestLength) {
                bestLength = runLength;
                bestStart = index + 1 - runLength;
            }
        } else {
            runLength = 0;
        }
    }
    return std::to_string(bestStart) + " " + std::to_string(bestLength)
           + " " + std::to_string(excess);
}
