#include <sstream>
#include <string>

std::string solve(const std::string& s) {
    std::istringstream input(s);
    long long balance;
    input >> balance;
    long long minimum = balance;
    int first = 0;
    for (int i = 1, delta; input >> delta; ++i) {
        balance += delta;
        if (balance < minimum) {
            minimum = balance;
            first = i;
        }
    }
    return std::to_string(balance) + " " + std::to_string(minimum) + " " + std::to_string(first);
}
