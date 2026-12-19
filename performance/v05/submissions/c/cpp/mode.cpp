#include <string>
#include <string_view>
#include <unordered_map>

std::string solve(const std::string& s) {
    std::unordered_map<std::string_view, int> counts;
    std::string_view rest(s), best;
    int high = 0;
    while (!rest.empty()) {
        auto end = rest.find(' ');
        auto word = rest.substr(0, end);
        int count = ++counts[word];
        if (count > high || (count == high && word < best)) {
            high = count;
            best = word;
        }
        if (end == rest.npos) break;
        rest.remove_prefix(end + 1);
    }
    return std::string(best) + " " + std::to_string(high);
}
