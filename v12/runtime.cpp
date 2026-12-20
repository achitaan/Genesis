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
struct Extras {
  // Preserve insertion order. Widen once if a signed or large value arrives.
  vector<uint16_t> small;
  L values;
  size_t count() const { return values.empty() ? small.size() : values.size(); }
  L snapshot() const {
    return values.empty() ? L(small.begin(), small.end()) : values;
  }
  void add(I x) {
    if (count() >= UINT32_MAX)
      throw length_error("sequence too long");
    if (values.empty() && uint64_t(x) <= UINT16_MAX) {
      small.push_back(x);
      return;
    }
    if (!small.empty()) {
      values.assign(small.begin(), small.end());
      vector<uint16_t>().swap(small);
    }
    values.push_back(x);
  }
  S buffer;
};
struct Entry {
  View key, value = "";
  I counter = 0;
  unique_ptr<Extras> extra;
  Extras &storage() {
    if (!extra)
      extra = make_unique<Extras>();
    return *extra;
  }
};
// Keys and retained text live in stable slabs. The index stores one-based
// positions so iteration order survives growth without duplicating keys.
struct Dict {
  deque<Entry> entries;
  vector<uint32_t> slots;
  vector<unique_ptr<char[]>> blocks;
  size_t remaining = 0;
  char *next = nullptr;
  View own(View text) {
    if (text.empty())
      return "";
    if (text.size() > remaining) {
      remaining = max(size_t(1024), text.size());
      blocks.push_back(make_unique_for_overwrite<char[]>(remaining));
      next = blocks.back().get();
    }
    View result(next, text.size());
    memcpy(next, text.data(), text.size());
    next += text.size();
    remaining -= text.size();
    return result;
  }
  size_t locate(View key) const {
    auto mask = slots.size() - 1;
    auto pos = hash<View>{}(key)&mask;
    while (slots[pos] && entries[slots[pos] - 1].key != key)
      pos = (pos + 1) & mask;
    return pos;
  }
  Entry *find(View key) {
    if (slots.empty())
      return nullptr;
    auto i = slots[locate(key)];
    return i ? &entries[i - 1] : nullptr;
  }
  Entry &ensure(View key) {
    if (slots.empty())
      slots.resize(8);
    auto pos = locate(key);
    if (slots[pos])
      return entries[slots[pos] - 1];
    if (entries.size() == UINT32_MAX)
      throw length_error("too many keys");
    if ((entries.size() + 1) * 4 > slots.size() * 3) {
      slots.assign(slots.size() * 2, 0);
      for (size_t i = 0; i < entries.size(); ++i)
        slots[locate(entries[i].key)] = i + 1;
      pos = locate(key);
    }
    entries.emplace_back();
    entries.back().key = own(key);
    slots[pos] = entries.size();
    return entries.back();
  }
  T keys() const {
    T result;
    result.reserve(entries.size());
    for (auto &r : entries)
      result.push_back(r.key);
    return result;
  }
};
deque<S> strings;
deque<View> textViews;
deque<L> lists;
deque<T> words;
deque<Fields> spans;
deque<Dict> maps;
// Used to skip five deque size calculations on allocation-free rows.
static uint64_t arenaVersion = 0;
I borrow(View v) {
  ++arenaVersion;
  textViews.push_back(v);
  return I(&textViews.back());
}
I keep(S s) {
  strings.push_back(move(s));
  return borrow(strings.back());
}
I keep(L a) {
  ++arenaVersion;
  if (a.size() > UINT32_MAX)
    throw length_error("sequence too long");
  lists.push_back(move(a));
  return I(&lists.back());
}
I keep(T a) {
  ++arenaVersion;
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
static Scanner scan;
// A filter consuming stdin once needs no full input string. Retain parser
// state across arbitrary read boundaries, including a lone sign or leading
// zeros. On invalid input drain the pipe before LLVM rolls back the reduction.
struct NumberStream {
  char buf[16384];
  size_t pos = 0, end = 0;
  int readMore() {
    ssize_t n;
    do {
      n = read(STDIN_FILENO, buf, sizeof buf);
    } while (n < 0 && errno == EINTR);
    if (n < 0)
      throw runtime_error("stdin read failed");
    pos = 0;
    end = n;
    return n;
  }
  I invalid() {
    while (readMore()) {
    }
    return -1;
  }
  I next() {
    I n = 0;
    // Consume complete short tokens directly from the current block. The
    // general path handles long tokens and tokens crossing a read boundary.
    if (pos == end && !readMore())
      return 0;
    auto p = buf + pos;
    auto e = buf + end;
    while (n < chunkSize && e - p >= 5) {
      auto q = p;
      while (q != e && space(*q))
        ++q;
      if (e - q < 5) {
        p = q;
        break;
      }
      bool neg = *q == '-';
      q += neg | (*q == '+');
      unsigned value = unsigned(q[0] - '0');
      if (value > 9)
        return invalid();
      unsigned b = unsigned(q[1] - '0'), c = unsigned(q[2] - '0');
      bool two = b <= 9, three = two & (c <= 9);
      value = two ? value * 10 + b : value;
      value = three ? value * 10 + c : value;
      q += 1 + two + three;
      if (!space(*q))
        break;
      scan.values[n++] = neg ? -I(value) : I(value);
      p = q + 1;
    }
    pos = p - buf;
    if (scan.count + n > maxNumbers)
      return invalid();
    while (n < chunkSize) {
      while (true) {
        while (pos < end && space(buf[pos]))
          ++pos;
        if (pos < end)
          break;
        if (!readMore())
          return n;
        if (n)
          return n;
      }
      bool neg = buf[pos] == '-';
      if (neg || buf[pos] == '+')
        ++pos;
      unsigned value = 0;
      bool digits = false;
      for (;;) {
        size_t start = pos;
        while (pos < end && unsigned(buf[pos] - '0') < 10) {
          value = value * 10 + (buf[pos++] - '0');
          if (value > 100000000)
            return invalid();
        }
        digits |= pos != start;
        if (pos < end) {
          if (!space(buf[pos]))
            return invalid();
          break;
        }
        if (!readMore())
          break;
      }
      if (!digits || scan.count + n >= maxNumbers)
        return invalid();
      scan.values[n++] = neg ? -I(value) : I(value);
    }
    return n;
  }
};
static NumberStream numberStream;
// One stdin read per filter process. Views may survive until stdout is written.
static unique_ptr<char[]> stdinStorage;
extern "C" {
I rt_scanBegin(I input) {
  if (!input) {
    scan.cursor = nullptr;
    scan.count = 0;
    return I(scan.values);
  }
  auto &s = str(input);
  scan.cursor = s.data();
  scan.end = s.data() + s.size();
  scan.count = 0;
  return I(scan.values);
}
I rt_scanNext() {
  I n = !scan.cursor
            ? numberStream.next()
            : readNumbers(scan.cursor, scan.end, scan.values, chunkSize);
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
I rt_joinMany(I address, I count) {
  auto args = reinterpret_cast<const I *>(address);
  S result;
  size_t total = 0;
  for (I i = 0; i < count; i++) {
    size_t n = str(args[i]).size();
    if (n > result.max_size() - total)
      throw length_error("combined string too long");
    total += n;
  }
  result.reserve(total);
  for (I i = 0; i < count; i++)
    result.append(str(args[i]));
  return keep(move(result));
}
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
