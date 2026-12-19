#include <charconv>
#include <string>

std::string solve(const std::string& s) {
    long long balance = 0, low = 0;
    int index = 0, first = 0;
    const char* end = s.data() + s.size();
    for (const char* p = s.data(); p < end;) {
        int change;
        p = std::from_chars(p + (*p == '+'), end, change).ptr;
        balance += change;
        if (index == 0 || balance < low) {
            low = balance;
            first = index;
        }
        ++index;
        if (p != end) ++p;
    }
    return std::to_string(balance) + " " + std::to_string(low) + " " + std::to_string(first);
}
