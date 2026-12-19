#include <charconv>
#include <string>

std::string solve(const std::string& s) {
    const char* p = s.data();
    const char* end = p + s.size();
    int previous;
    p = std::from_chars(p + (*p == '+'), end, previous).ptr;
    long long ascent = 0;
    int best = -20001, first = 0;
    for (int i = 0; p < end; ++i) {
        ++p;
        int current;
        p = std::from_chars(p + (*p == '+'), end, current).ptr;
        int delta = current - previous;
        if (delta > 0) ascent += delta;
        if (delta > best) {
            best = delta;
            first = i;
        }
        previous = current;
    }
    return std::to_string(ascent) + " " + std::to_string(best) + " " + std::to_string(first);
}
