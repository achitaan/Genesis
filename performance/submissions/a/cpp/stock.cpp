#include <algorithm>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

std::string solve(const std::string& input) {
    std::istringstream in(input);
    std::unordered_map<std::string, int> balances;
    int rejections = 0;
    std::string key;
    int change;
    while (in >> key >> change) {
        int& balance = balances[key];
        if (balance + change < 0) {
            ++rejections;
        } else {
            balance += change;
        }
    }

    std::vector<const decltype(balances)::value_type*> entries;
    entries.reserve(balances.size());
    for (const auto& entry : balances) {
        entries.push_back(&entry);
    }
    std::sort(entries.begin(), entries.end(), [](const auto* a, const auto* b) {
        return a->first < b->first;
    });

    std::string result = std::to_string(rejections);
    for (const auto* entry : entries) {
        result += ' ';
        result += entry->first;
        result += '=';
        result += std::to_string(entry->second);
    }
    return result;
}
