#include <string>
#include <string_view>
#include <unordered_map>

std::string solve(const std::string& s) {
    std::unordered_map<std::string_view, int> counts;
    std::string_view remaining(s), best;
    int highest = 0;
    while (!remaining.empty()) {
        auto pos = remaining.find(' ');
        auto word = remaining.substr(0, pos);
        int frequency = ++counts[word];
        if (frequency > highest || (frequency == highest && word < best)) {
            best = word;
            highest = frequency;
        }
        if (pos == std::string_view::npos) break;
        remaining.remove_prefix(pos + 1);
    }
    return std::string(best) + " " + std::to_string(highest);
}
