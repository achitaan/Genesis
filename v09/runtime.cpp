#include "runtime.hpp"
#include <bits/stdc++.h>
using namespace std;
using T = vector<S>;
struct Dict {
  unordered_map<S, L> values;
  unordered_map<S, S> data;
  T keys;
};
deque<S> strings;
deque<L> lists;
deque<T> words;
deque<Dict> maps;
I keep(S s) {
  strings.push_back(move(s));
  return I(&strings.back());
}
I keep(L a) {
  if (a.size() > UINT32_MAX)
    throw length_error("sequence too long");
  lists.push_back(move(a));
  return I(&lists.back());
}
I keep(T a) {
  if (a.size() > UINT32_MAX)
    throw length_error("sequence too long");
  words.push_back(move(a));
  return I(&words.back());
}
const S &str(I p) { return *reinterpret_cast<const S *>(p); }
L &vec(I p) { return *reinterpret_cast<L *>(p); }
T &tokens(I p) { return *reinterpret_cast<T *>(p); }
Dict &dict(I p) { return *reinterpret_cast<Dict *>(p); }
int argc_;
char **argv_;
// Only leaf scalar loop bodies can use this scratch space. They cannot
// reenter the scanner, call user code or expose partially parsed data.
struct Scanner {
  const char *cursor;
  const char *end;
  I count;
  I values[chunkSize];
};
static thread_local Scanner scan;
extern "C" {
I rt_scanBegin(I input) {
  const S &s = str(input);
  scan.cursor = s.data();
  scan.end = s.data() + s.size();
  scan.count = 0;
  return I(scan.values);
}
I rt_scanNext() {
  I n = readNumbers(scan.cursor, scan.end, scan.values, chunkSize);
  scan.count += n;
  return scan.count > maxNumbers ? -1 : n;
}

I rt_data(I xs) { return I(vec(xs).data()); }
I rt_text(I p, I n) {
  // Only emitted for immutable globals. References survive rehash.
  static unordered_map<I, S> literals;
  return I(&literals.try_emplace(p, reinterpret_cast<const char *>(p), n)
                .first->second);
}
I rt_input() {
  S s;
  char buf[65536];
  while (cin.read(buf, sizeof buf) || cin.gcount()) {
    // Reserve virtual space only after the first full block to reduce copying.
    if (s.empty() && cin.gcount() == sizeof buf)
      s.reserve(4u << 20);
    s.append(buf, cin.gcount());
  }
  if (cin.bad())
    throw runtime_error("stdin read failed");
  return keep(move(s));
}
I rt_output(I p) {
  cout << str(p);
  return 0;
}
I rt_printS(I p) {
  gprint(str(p));
  return 0;
}
I rt_printL(I p) {
  gprint(vec(p));
  return 0;
}
I rt_printI(I p) {
  gprint(p);
  return 0;
}
I rt_printB(I p) {
  gprint(bool(p));
  return 0;
}
I rt_assert(I p) {
  gassert(p);
  return 0;
}
I rt_tuple(I n) { return keep(L(n)); }
I rt_init(I p, I i, I x) {
  vec(p).at(i) = x;
  return p;
}
I rt_at(I p, I i) { return vec(p).at(i); }
I rt_set(I p, I i, I x) { return rt_init(keep(vec(p)), i, x); }
I rt_decimal(I p, I d) { return decimal(str(p), d); }
I rt_equal(I p, I q) { return str(p) == str(q); }
I rt_join(I p, I q) { return keep(str(p) + str(q)); }
I rt_abs(I a) { return abs(a); }
I rt_min(I a, I b) { return min(a, b); }
I rt_max(I a, I b) { return max(a, b); }
I rt_str(I a) { return keep(to_string(a)); }
I rt_numbers(I p) { return keep(::numbers(str(p))); }
I rt_pack(I a) { return keep(pack(vec(a))); }
I rt_lenL(I p) { return vec(p).size(); }
I rt_sum(I p) { return sum(vec(p)); }
I rt_argmax(I p) { return argmax(vec(p)); }
I rt_argmin(I p) { return argmin(vec(p)); }
I rt_sortInts(I a) { return keep(sortInts(vec(a))); }
I rt_diff(I a) { return keep(diff(vec(a))); }
I rt_prefix(I a) { return keep(prefix(vec(a))); }
I rt_reverse(I a) { return keep(reverse(vec(a))); }
I rt_runs(I a) { return keep(runs(vec(a))); }
I rt_push(I p, I x) { return keep(push(vec(p), x)); }
I rt_fill(I n, I x) { return keep(L(n, x)); }
I rt_concat(I a, I b) { return keep(concat(vec(a), vec(b))); }
I rt_readTextOr(I p, I f) { return keep(readTextOr(str(p), str(f))); }
I rt_tryWriteText(I p, I v) { return tryWriteText(str(p), str(v)); }
I rt_readBytesOrEmpty(I p) { return keep(readBytesOrEmpty(str(p))); }
}
#include "services.hpp"
extern "C" int gen_entry();
int main(int argc, char **argv) {
  argc_ = argc - 1;
  argv_ = argv + 1;
  ios::sync_with_stdio(false);
  cin.tie(nullptr);
  try {
    return gen_entry();
  } catch (exception &e) {
    cerr << e.what() << "\n";
    return 1;
  }
}
