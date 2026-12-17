#include <algorithm>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

std::string solve(const std::string& input) {
    std::istringstream stream(input);
    std::unordered_map<std::string, int> balances;
    std::vector<std::string> keys;
    std::string key;
    int change, rejected = 0;
    while (stream >> key >> change) {
        auto [entry, inserted] = balances.try_emplace(key, 0);
        if (inserted) keys.push_back(key);
        if (entry->second + change < 0) {
            ++rejected;
        } else {
            entry->second += change;
        }
    }
    std::sort(keys.begin(), keys.end());
    std::string result = std::to_string(rejected);
    for (const auto& name : keys) {
        result += ' ';
        result += name;
        result += '=';
        result += std::to_string(balances.at(name));
    }
    return result;
}
