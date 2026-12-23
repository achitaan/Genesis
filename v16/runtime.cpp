#include "runtime.hpp"
#include "decimal.hpp"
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
  I counter = 0;
  View value = "";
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
// A slot stores the key and one payload. Short immutable keys fit directly
// in the key word. Long keys and text snapshots have stable addresses.
struct Entry {
  uintptr_t name = 0, data = 0;
  static uintptr_t small(View s) {
    uintptr_t v = 0;
    // Load only bytes that exist, even at a page boundary.
    auto p = s.data();
    if (s.size() >= 4) {
      uint32_t lo, hi;
      memcpy(&lo, p, 4);
      memcpy(&hi, p+s.size()-4, 4);
      v = lo | (uintptr_t(hi) << ((s.size()-4)*8));
    } else if (s.size() >= 2) {
      uint16_t lo;
      memcpy(&lo, p, 2);
      v = lo | (uintptr_t(uint8_t(p[s.size()-1])) << ((s.size()-1)*8));
    } else if (!s.empty()) v = uint8_t(*p);
    return (v << 8) | (s.size() * 2 + 1);
  }
  View key() const {
    if (name & 1)
      return View(reinterpret_cast<const char *>(&name) + 1, (name & 255) >> 1);
    return *reinterpret_cast<const View *>(name);
  }
  // 00 empty or text pointer, 01 signed counter, 10 extended record.
  Extras *extra() const {
    return (data & 3) == 2 ? reinterpret_cast<Extras *>(data - 2) : nullptr;
  }
  I count() const {
    if (data & 1)
      return I(data) >> 2;
    if (auto p = extra())
      return p->counter;
    return 0;
  }
  View value() const {
    if (!data || (data & 1))
      return "";
    if (auto p = extra())
      return p->value;
    return *reinterpret_cast<const View *>(data);
  }
  Extras &storage() {
    if (auto p = extra())
      return *p;
    auto p = new Extras;
    p->counter = count();
    p->value = value();
    data = uintptr_t(p) + 2;
    return *p;
  }
  void counter(I v) {
    if (!data || (data & 1))
      data = (uintptr_t(v) << 2) | 1;
    else
      storage().counter = v;
  }
  void set(const View *text) {
    if (!(data & 3))
      data = uintptr_t(text);
    else
      storage().value = *text;
  }
};
static_assert(sizeof(Entry) == 16 && alignof(View) >= 4 &&
              alignof(Extras) >= 4);
struct Dict {
  deque<Entry> entries;
  vector<uint32_t> slots;
  vector<unique_ptr<char[]>> blocks;
  size_t left = 0;
  char *next = nullptr;
  deque<View> descriptors;
  ~Dict() {
    for (auto &r : entries)
      delete r.extra();
  }
  const View *own(View text) {
    if (text.empty())
      descriptors.emplace_back("");
    else {
      if (left < text.size()) {
        left = max(text.size(), size_t(2048));
        blocks.push_back(make_unique_for_overwrite<char[]>(left));
        next = blocks.back().get();
      }
      memcpy(next, text.data(), text.size());
      descriptors.emplace_back(next, text.size());
      next += text.size();
      left -= text.size();
    }
    return &descriptors.back();
  }
  // Cache frequently repeated tag values without invalidating previous reads.
  const View *recent[32] = {};
  void put(View k, View v) {
    auto &r = ensure(k);
    if (r.value() == v)
      return;
    auto &cached = recent[hash<View>{}(v) % 32];
    if (!cached || *cached != v)
      cached = own(v);
    r.set(cached);
  }
  static size_t mix(uintptr_t x) {
    x ^= x >> 29;
    x *= 0xd6e8feb86659fd93ULL;
    x ^= x >> 32;
    x *= 0xa24baed4963ee407ULL;
    return x ^ (x >> 32);
  }
  size_t locate(View key) const {
    auto mask = slots.size() - 1;
    if (key.size() <= 7) {
      auto code = Entry::small(key);
      auto pos = mix(code) & mask;
      while (slots[pos] && entries[slots[pos] - 1].name != code)
        pos = (pos + 1) & mask;
      return pos;
    }
    auto pos = hash<View>{}(key)&mask;
    while (slots[pos] && entries[slots[pos] - 1].key() != key)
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
        slots[locate(entries[i].key())] = i + 1;
      pos = locate(key);
    }
    auto &r = entries.emplace_back();
    r.name = key.size() <= 7 ? Entry::small(key) : uintptr_t(own(key));
    slots[pos] = entries.size();
    return r;
  }
  // Joint rows are addressed only through observe and probe. Data and
  // long key bytes live in the same stable arena as ordinary snapshots.
  struct Row {
    uintptr_t name = 0;
    I count = 0;
    const View *fields[2] = {};
  };
  vector<Row> joined;
  size_t used = 0;
  static uintptr_t combined(View a, View b) {
    return (Entry::small(a) & ~uintptr_t(255)) |
           ((Entry::small(b) & ~uintptr_t(255)) << (a.size()*8)) |
           ((a.size()+b.size())*2+1);
  }
  Row &shortRow(uintptr_t code) {
    auto mask = joined.size()-1;
    auto i = mix(code) & mask;
    while (joined[i].name && joined[i].name != code)
      i = (i + 1) & mask;
    return joined[i];
  }
  Row &locateRow(View key) {
    auto mask = joined.size() - 1;
    if (key.size() <= 7) return shortRow(Entry::small(key));
    auto i = hash<View>{}(key) & mask;
    while (joined[i].name && Entry{joined[i].name}.key() != key)
      i = (i + 1) & mask;
    return joined[i];
  }
  void grow(size_t capacity) {
    auto old = move(joined);
    joined.assign(capacity, Row{});
    for (auto &r : old)
      if (r.name) locateRow(Entry{r.name}.key()) = r;
  }
  uintptr_t tag[64] = {};
  const View *shortValues[64] = {};
  const View *snapshot(View v) {
    if (v.size() <= 7) {
      auto code = Entry::small(v);
      auto i = mix(code) % 64;
      if (tag[i]!=code) {
        shortValues[i] = own(v);
        tag[i] = code;
      }
      return shortValues[i];
    }
    auto &cache = recent[hash<View>{}(v) % 32];
    if (!cache || *cache != v) cache = own(v);
    return cache;
  }
  T keys() const {
    T result;
    result.reserve(entries.size());
    for (auto &r : entries)
      result.push_back(r.key());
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
    const char *p = buf + pos;
    auto e = buf + end;
    if (__builtin_cpu_supports("ssse3"))
      decimal_batch::decode(p,e,scan.values,n);
    while (n < chunkSize && e - p >= 5) {
      // Dispatch directly on the separator for short decimal fields.
      // Other whitespace, signs and partial blocks fall through unchanged.
      unsigned x = unsigned(p[0]-'0'), y = unsigned(p[1]-'0'),
               z = unsigned(p[2]-'0');
      if ((p[2]==' ') & (x<10) & (y<10)) {
        scan.values[n++] = x*10+y;
        p += 3;
        continue;
      }
      if ((p[3]==' ') & (y<10) & (z<10) & ((x<10) | (p[0]=='-'))) {
        I tail = y*10+z;
        scan.values[n++] = p[0]=='-' ? -tail : x*100+tail;
        p += 4;
        continue;
      }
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
I rt_initText(I storage, I p, I n) {
  static_assert(sizeof(View) <= 16 && alignof(View) <= 8);
  new (reinterpret_cast<void *>(storage))
      View(reinterpret_cast<const char *>(p), n);
  return storage;
}
// Small literal lists use a stack span. No transient vector or tuple arena.
I rt_packFields(I address, I count) {
  auto values = reinterpret_cast<const I *>(address);
  char buf[32 * 24];
  auto p = buf;
  for (I i = 0; i < count; i++) {
    if (i)
      *p++ = ' ';
    p = to_chars(p, p + 23, values[i]).ptr;
  }
  return keep(S(buf, p));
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
  fwrite_unlocked(s.data(), 1, s.size(), stdout);
  return 0;
}
I rt_outputLine(I p) {
  rt_output(p);
  putc_unlocked('\n', stdout);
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
  static char outputBuffer[32768];
  if (!isatty(STDOUT_FILENO))
    setvbuf(stdout, outputBuffer, _IOFBF, sizeof(outputBuffer));
  argc_ = argc - 1;
  argv_ = argv + 1;

  try {
    return gen_entry();
  } catch (exception &e) {
    fprintf(stderr, "%s\n", e.what());
    return 1;
  }
}
