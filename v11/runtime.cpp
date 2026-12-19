#include "runtime.hpp"
#include <climits>
#include <ctime>
#include <deque>
#include <memory>
#include <signal.h>
#include <span>
#include <stdexcept>
#include <unordered_map>
using namespace std;
// All byte ranges point into immutable owned strings or program literals.
// Containers copy view descriptors only. Arena addresses stay stable until
// one HTTP request (or the process) ends.
using View = string_view;
using T = vector<View>;
using Fields = span<const View>;
struct Entry {
  L values;
  View value = "";
  S buffer;
};
struct Dict {
  unordered_map<View, Entry> rows;
  T keys;
  deque<S> owned;
  Entry &ensure(View key) {
    if (auto it = rows.find(key); it != rows.end())
      return it->second;
    // A streaming key may refer into the reusable line buffer.
    owned.emplace_back(key);
    keys.emplace_back(owned.back());
    return rows.try_emplace(keys.back()).first->second;
  }
};
deque<S> strings;
deque<View> textViews;
deque<L> lists;
deque<T> words;
deque<Fields> spans;
deque<Dict> maps;
I borrow(View v) {
  textViews.push_back(v);
  return I(&textViews.back());
}
I keep(S s) {
  strings.push_back(move(s));
  return borrow(strings.back());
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
  spans.emplace_back(words.back());
  return I(&spans.back());
}
const View &str(I p) { return *reinterpret_cast<const View *>(p); }
L &vec(I p) { return *reinterpret_cast<L *>(p); }
const Fields &tokens(I p) { return *reinterpret_cast<const Fields *>(p); }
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
// One stdin read per filter process. Views may survive until stdout is written.
static unique_ptr<char[]> stdinStorage;
extern "C" {
I rt_scanBegin(I input) {
  auto &s = str(input);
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
  static unordered_map<I, View> literals;
  return I(&literals.try_emplace(p, reinterpret_cast<const char *>(p), n)
                .first->second);
}
I rt_input() {
  // Read directly into stable storage. Pages are committed on demand.
  size_t capacity = 4u << 20, used = 0;
  auto data = make_unique_for_overwrite<char[]>(capacity);
  for (;;) {
    if (used == capacity) {
      if (capacity > size_t(PTRDIFF_MAX) / 2)
        throw length_error("input too long");
      capacity *= 2;
      auto larger = make_unique_for_overwrite<char[]>(capacity);
      memcpy(larger.get(), data.get(), used);
      data = move(larger);
    }
    auto n = ::read(STDIN_FILENO, data.get() + used, capacity - used);
    if (n == 0)
      break;
    if (n < 0) {
      if (errno == EINTR)
        continue;
      throw runtime_error("stdin read failed");
    }
    used += n;
  }
  stdinStorage = move(data);
  return borrow(View(stdinStorage.get(), used));
}
I rt_output(I p) {
  auto s = str(p);
  fwrite(s.data(), 1, s.size(), stdout);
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
I rt_join(I p, I q) {
  S result;
  result.reserve(str(p).size() + str(q).size());
  result.append(str(p));
  result.append(str(q));
  return keep(move(result));
}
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
I rt_readTextOr(I p, I f) { return keep(readTextOr(S(str(p)), S(str(f)))); }
I rt_tryWriteText(I p, I v) { return tryWriteText(S(str(p)), S(str(v))); }
I rt_readBytesOrEmpty(I p) { return keep(readBytesOrEmpty(S(str(p)))); }
}
#include "services.hpp"
extern "C" int gen_entry();
int main(int argc, char **argv) {
  argc_ = argc - 1;
  argv_ = argv + 1;

  try {
    return gen_entry();
  } catch (exception &e) {
    fprintf(stderr, "%s\n", e.what());
    return 1;
  }
}
