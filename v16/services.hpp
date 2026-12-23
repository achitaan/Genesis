// Text, data collections and explicit host boundaries.
#include <sys/wait.h>
#include <unistd.h>
#include <zlib.h>
static S trimText(const S &s) {
  auto i = s.find_first_not_of(" \t\n\r\f\v");
  if (i == S::npos)
    return "";
  return s.substr(i, s.find_last_not_of(" \t\n\r\f\v") - i + 1);
}
static void appendJson(S &out, View s) {
  out += '"';
  for (unsigned char c : s) {
    if (c == '"' || c == '\\')
      out += '\\';
    if (c < 32) {
      char b[8];
      snprintf(b, sizeof b, "\\u%04x", c);
      out += b;
    } else
      out += c;
  }
  out += '"';
}
static S jsonString(View s) {
  S out;
  appendJson(out, s);
  return out;
}
static I sat(__int128 x) {
  return x > LIMIT ? LIMIT : x < -LIMIT ? -LIMIT : I(x);
}
// Table counters stop at +/-10^15. A read is therefore small enough for the
// verifier to prove ordinary sums of several counters.
static I counted(__int128 x) {
  constexpr I most = 1000000000000000LL;
  return x > most ? most : x < -most ? -most : I(x);
}
static S codec(View text, bool zip) {
  if (text.size() > 32000000)
    return "";
  z_stream z{};
  int ok = zip ? deflateInit2(&z, 6, Z_DEFLATED, 31, 8, Z_DEFAULT_STRATEGY)
               : inflateInit2(&z, 31);
  if (ok != Z_OK)
    return "";
  z.next_in = (Bytef *)text.data();
  z.avail_in = text.size();
  S out;
  unsigned char buf[16384];
  do {
    z.next_out = buf;
    z.avail_out = sizeof buf;
    ok = zip ? deflate(&z, Z_FINISH) : inflate(&z, Z_NO_FLUSH);
    out.append((char *)buf, sizeof buf - z.avail_out);
  } while (ok == Z_OK && out.size() <= 32000000);
  if (zip)
    deflateEnd(&z);
  else
    inflateEnd(&z);
  return ok == Z_STREAM_END ? out : "";
}
extern "C" {
I rt_arg(I i) { return borrow(i >= 0 && i < argc_ ? argv_[i] : ""); }
I rt_arguments() {
  S s;
  for (int i = 0; i < argc_; i++) {
    if (i)
      s += ' ';
    s += argv_[i];
  }
  return keep(move(s));
}
I rt_argc() { return argc_; }
I rt_exists(I p) {
  return str(p).find('\0') == View::npos &&
         access(S(str(p)).c_str(), F_OK) == 0;
}
I rt_lenS(I s) { return min<I>(LIMIT, str(s).size()); }
I rt_lenT(I s) { return tokens(s).size(); }
// Token snapshots are immutable. The deque owns the vector and its
// element addresses until the request (or process) ends.
I rt_word(I p, I i) { return I(&tokens(p)[i]); }
// This version is used only for descriptors whose address cannot escape.
I rt_field(I p, I i) {
  auto &t = tokens(p);
  static const View empty = "";
  return i >= 0 && size_t(i) < t.size() ? I(&t[i]) : I(&empty);
}
I rt_item(I p, I i) {
  auto &t = tokens(p);
  static const View empty = "";
  return i >= 0 && size_t(i) < t.size() ? borrow(t[i]) : I(&empty);
}
static inline View trimmed(View v) {
  while (!v.empty() && space(v.front()))
    v.remove_prefix(1);
  while (!v.empty() && space(v.back()))
    v.remove_suffix(1);
  return v;
}
I rt_trimLocal(I slot, I p) {
  static_assert(sizeof(View) <= 16 && alignof(View) <= 8);
  return I(new (reinterpret_cast<void *>(slot)) View(trimmed(str(p))));
}
I rt_nonblank(I p) {
  for (char c : str(p))
    if (!space(c))
      return 1;
  return 0;
}
I rt_trim(I p) {
  auto v = trimmed(str(p));
  return v.size() == str(p).size() ? p : borrow(v);
}
I rt_digits(I p) {
  auto &s = str(p);
  return !s.empty() && all_of(s.begin(), s.end(),
                              [](char ch) { return unsigned(ch - '0') < 10; });
}
I rt_oneOf(I p, I q) {
  auto word = str(p), list = str(q);
  for (size_t i = 0; i < list.size();) {
    if (space(list[i])) { ++i; continue; }
    auto begin = i++;
    while (i < list.size() && !space(list[i])) ++i;
    if (word == list.substr(begin, i - begin)) return 1;
  }
  return 0;
}
// Clip both endpoints before slicing a token snapshot.
I rt_window(I p, I lo, I hi) {
  auto t = tokens(p);
  size_t start = clamp<I>(lo, 0, t.size());
  size_t end = clamp<I>(hi, start, t.size());
  if (start==end) return keep(T{});
  return keep(T(t.begin()+start, t.begin()+end));
}
// Render numbered batches of tokens for line-oriented protocols.
I rt_numbered(I p, I width) {
  S result;
  if (width <= 0) return keep(move(result));
  size_t i = 0;
  for (auto word : tokens(p)) {
    if (i % width == 0) {
      if (i) result += '\n';
      result += to_string(i / width);
    }
    result += ' ';
    result.append(word);
    ++i;
  }
  return keep(move(result));
}
// A whitespace-separated adjacency list per line, with repeated sources
// denoting a union of targets. Blank lines add no edges.
I rt_edge(I graph, I source, I target) {
  auto list = str(graph);
  while (!list.empty()) {
    auto end = list.find('\n');
    auto row = trimmed(list.substr(0,end));
    auto split = row.find_first_of(" \t\r\f\v");
    if (split != View::npos && row.substr(0,split)==str(source)) {
      auto rest = row.substr(split);
      if (rt_oneOf(target,I(&rest))) return 1;
    }
    if (end==View::npos) break;
    list.remove_prefix(end+1);
  }
  return 0;
}
I rt_contains(I p, I q) { return str(p).find(str(q)) != S::npos; }
I rt_startsWith(I p, I q) { return str(p).starts_with(str(q)); }
I rt_upper(I p) {
  S s(str(p));
  for (char &c : s)
    c = toupper((unsigned char)c);
  return keep(move(s));
}
I rt_quote(I p) { return keep(jsonString(str(p))); }
I rt_slice(I p, I i, I j) {
  auto &s = str(p);
  i = clamp<I>(i, 0, s.size());
  return borrow(s.substr(i, max<I>(0, j - i)));
}
I rt_replace(I p, I a, I b) {
  auto &u = str(a);
  if (u.empty() || str(p).find(u) == S::npos)
    return p;
  S s(str(p));
  auto &w = str(b);
  if (!u.empty()) {
    size_t i = 0;
    while ((i = s.find(u, i)) != S::npos) {
      s.replace(i, u.size(), w);
      i += w.size();
    }
  }
  return keep(move(s));
}
// Input rows may be reused only in non-escaping reductions. Save the
// arena high water marks at loop entry and reclaim temporaries per row.
struct ArenaMark {
  uint64_t version = arenaVersion;
  size_t nv = textViews.size(), ns = strings.size(), nw = words.size(),
         np = spans.size(), nl = lists.size();
  void restore() {
    if (version != arenaVersion) {
      while (lists.size() > nl)
        lists.pop_back();
      while (textViews.size() > nv)
        textViews.pop_back();
      while (strings.size() > ns)
        strings.pop_back();
      while (spans.size() > np)
        spans.pop_back();
      while (words.size() > nw)
        words.pop_back();
      version = arenaVersion;
    }
  }
};
static_assert(sizeof(ArenaMark) <= 64 && alignof(ArenaMark) <= 8);
I rt_markRow(I ptr) {
  new (reinterpret_cast<void *>(ptr)) ArenaMark{};
  return 0;
}
I rt_restoreRow(I ptr) {
  reinterpret_cast<ArenaMark *>(ptr)->restore();
  return 0;
}
struct Reader {
  FILE *file;
  char buf[32768];
  View pending;
  S spill;
  bool eof = false;
  ArenaMark mark;
  explicit Reader(FILE *f) : file(f) {
    if (!file)
      throw runtime_error("cannot open line input");
  }
  ~Reader() {
    if (file != stdin)
      fclose(file);
  }
  bool next(View &row) {
    mark.restore();
    if (eof)
      return false;
    spill.clear();
    for (;;) {
      if (pending.empty()) {
        ssize_t n;
        do {
          n = read(fileno(file), buf, sizeof buf);
        } while (n < 0 && errno == EINTR);
        if (n < 0)
          throw runtime_error("line read failed");
        if (!n) {
          row = spill;
          eof = true;
          return true;
        }
        pending = View(buf, n);
      }
      auto pos = pending.find('\n');
      if (pos == View::npos) {
        spill.append(pending);
        pending = {};
        continue;
      }
      row = pending.substr(0, pos);
      pending.remove_prefix(pos + 1);
      if (!spill.empty()) {
        spill.append(row);
        row = spill;
      }
      if (file != stdin && !row.empty() && row.back() == '\r')
        row.remove_suffix(1);
      return true;
    }
  }
};
static FILE *openLines(I path) {
  if (str(path).find('\0') != View::npos)
    throw runtime_error("invalid path");
  return fopen(S(str(path)).c_str(), "rb");
}
// Materialize a stable snapshot when the body can retain references.
I rt_lines(I path) {
  deque<S> stable;
  Reader reader(openLines(path));
  View row;
  while (reader.next(row)) {
    if (stable.size() >= UINT32_MAX)
      throw length_error("sequence too long");
    stable.emplace_back(row);
  }
  T result;
  for (auto &text : stable) {
    strings.push_back(move(text));
    result.emplace_back(strings.back());
  }
  return keep(move(result));
}
struct Cursor {
  View rest, delimiter, current;
  bool done;
  Reader *reader = nullptr;
};
static_assert(sizeof(Cursor) <= 64 && alignof(Cursor) <= 8);
I rt_fileCursor(I p, I path, I) {
  auto c = new (reinterpret_cast<void *>(p)) Cursor{};
  c->reader = new Reader(openLines(path));
  return p;
}
I rt_cursor(I p, I input, I sep) {
  if (!input) {
    auto c = new (reinterpret_cast<void *>(p)) Cursor{};
    c->reader = new Reader(stdin);
    return p;
  }
  auto slot =
      new (reinterpret_cast<void *>(p)) Cursor{str(input), str(sep), {}, false};
  slot->done = slot->delimiter.empty() && slot->rest.empty();
  return p;
}
I rt_nextField(I p, I index) {
  auto &c = *reinterpret_cast<Cursor *>(p);
  if (c.reader) {
    if (!c.reader->next(c.current)) {
      delete c.reader;
      c.reader = nullptr;
      c.done = true;
      return 0;
    }
    if (index >= UINT32_MAX)
      throw length_error("sequence too long");
    return I(&c.current);
  }
  if (c.done)
    return 0;
  if (index >= UINT32_MAX)
    throw length_error("sequence too long");
  auto &s = c.rest;
  auto d = c.delimiter;
  if (d.empty()) {
    c.current = s.substr(0, 1);
    s.remove_prefix(1);
    c.done = s.empty();
  } else {
    auto pos = d.size() == 1 ? s.find(d.front()) : s.find(d);
    c.current = s.substr(0, pos);
    if (pos == View::npos)
      c.done = true;
    else
      s.remove_prefix(pos + d.size());
  }
  return I(&c.current);
}
I rt_split(I p, I sep) {
  View s = str(p), delim = str(sep);
  T out;
  if (delim.empty()) {
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); i++)
      out.push_back(s.substr(i, 1));
  } else {
    if (delim.size() == 1)
      out.reserve(1 + count(s.begin(), s.end(), delim.front()));
    do {
      size_t b = delim.size() == 1 ? s.find(delim.front()) : s.find(delim);
      out.push_back(s.substr(0, b));
      if (b == View::npos)
        break;
      s.remove_prefix(b + delim.size());
    } while (true);
  }
  return keep(move(out));
}
// A short-lived split with a non-escaping span descriptor. Item returns
// a stable copy of the selected descriptor, even if the caller retains it.
struct LocalFields {
  Fields range;
  View items[7];
};
static_assert(sizeof(LocalFields) <= 128 && alignof(LocalFields) <= 8);
I rt_splitLocal(I storage, I p, I sep) {
  auto slot = new (reinterpret_cast<void *>(storage)) LocalFields;
  View s = str(p), delim = str(sep);
  if (delim.size() != 1)
    return rt_split(p, sep);
  size_t n = 0;
  for (;;) {
    if (n == size(slot->items))
      return rt_split(p, sep);
    size_t pos = s.find(delim.front());
    slot->items[n++] = s.substr(0, pos);
    if (pos == View::npos)
      break;
    s.remove_prefix(pos + 1);
  }
  slot->range = Fields(slot->items, n);
  return I(&slot->range);
}
static I tokenize(View text, bool syntax) {
  T out;
  out.reserve(6);
  for (size_t i = 0; i < text.size();) {
    if (space(text[i])) {
      ++i;
      continue;
    }
    auto start = i++;
    if (!(syntax && (text[start] == '(' || text[start] == ')')))
      while (i < text.size() && !space(text[i]) &&
             !(syntax && (text[i] == '(' || text[i] == ')')))
        ++i;
    out.push_back(text.substr(start, i - start));
  }
  return keep(move(out));
}
I rt_wordsLocal(I storage, I p) {
  auto slot = new (reinterpret_cast<void *>(storage)) LocalFields;
  auto text = str(p);
  size_t n = 0;
  for (size_t i = 0; i < text.size();) {
    if (space(text[i])) {
      ++i;
      continue;
    }
    if (n == size(slot->items))
      return tokenize(text, false);
    auto start = i++;
    while (i < text.size() && !space(text[i]))
      ++i;
    slot->items[n++] = text.substr(start, i - start);
  }
  slot->range = Fields(slot->items, n);
  return I(&slot->range);
}
I rt_words(I p) { return tokenize(str(p), false); }
I rt_lex(I p) { return tokenize(str(p), true); }
static inline I natural(View s, I hi) {
  if (s.empty() || hi < 0)
    return -1;
  if (s.size() == 3) {
    unsigned a = unsigned(s[0]-'0'), b = unsigned(s[1]-'0'),
             c = unsigned(s[2]-'0');
    I value = a*100+b*10+c;
    return (a<10) & (b<10) & (c<10) & (value<=hi) ? value : -1;
  }
  I n = 0;
  for (char ch : s) {
    unsigned d = unsigned(ch - '0');
    if (d >= 10)
      return -1;
    n = n * 10 + d;
    if (n > hi)
      return -1;
  }
  return n;
}
I rt_nat(I p, I hi) { return natural(str(p), hi); }
I rt_natField(I fields, I index, I limit) {
  auto &items = tokens(fields);
  return uint64_t(index) < items.size() ? natural(items[index], limit) : -1;
}
I rt_numberField(I fields, I index, I limit) {
  auto &items = tokens(fields);
  return uint64_t(index) < items.size() ? natural(trimmed(items[index]), limit)
                                        : -1;
}
I rt_trimmedNat(I p, I hi) { return natural(trimmed(str(p)), hi); }
I rt_bounded(I p, I lo, I hi, I d) {
  auto n = decimal(str(p), d);
  return n >= lo && n <= hi ? n : d;
}
I rt_table() {
  maps.emplace_back();
  return I(&maps.back());
}
I rt_reserveIndex(I p, I n) {
  auto &d = dict(p);
  if (d.joined.empty()) {
    size_t cap = 8;
    while (cap * 3 / 4 < min<size_t>(n, 32768)) cap *= 2;
    d.grow(cap);
  }
  return 0;
}
I rt_observe(I p, I k, I delta, I a, I b) {
  auto &d = dict(p);
  if ((d.used + 1) * 4 > d.joined.size() * 3)
    d.grow(max<size_t>(8, d.joined.size()*2));
  auto key = str(k);
  auto &r = d.locateRow(key);
  if (!r.name) {
    if (d.used == UINT32_MAX) throw length_error("too many keys");
    ++d.used;
    r.name = key.size() <= 7 ? Entry::small(key) : uintptr_t(d.own(key));
  }
  r.count = counted(__int128(r.count) + delta);
  r.fields[0] = d.snapshot(str(a));
  r.fields[1] = d.snapshot(str(b));
  return 0;
}
I rt_probe(I p, I k, I field) {
  static const View empty = "";
  auto &d = dict(p);
  if (d.joined.empty()) return field ? I(&empty) : 0;
  auto &r = d.locateRow(str(k));
  if (!field) return r.count;
  return r.name ? I(r.fields[field-1]) : I(&empty);
}
struct LocalKey {
  View value;
  char bytes[32];
};
static_assert(sizeof(LocalKey) == 48 && alignof(LocalKey) <= 8);
I rt_joinLocal(I ptr, I p, I q) {
  auto a = str(p), b = str(q);
  if (a.size() + b.size() > 32) return rt_join(p,q);
  auto key = new (reinterpret_cast<void *>(ptr)) LocalKey;
  if (a.size()) memcpy(key->bytes,a.data(),a.size());
  if (b.size()) memcpy(key->bytes+a.size(),b.data(),b.size());
  key->value = View(key->bytes,a.size()+b.size());
  return I(&key->value);
}
I rt_findPair(I p, I a, I b) {
  auto &d = dict(p);
  if (d.joined.empty()) return 0;
  alignas(8) char buf[48];
  auto &r = str(a).size()+str(b).size() <= 7
    ? d.shortRow(Dict::combined(str(a),str(b)))
    : d.locateRow(str(rt_joinLocal(I(buf), a, b)));
  return r.name ? I(&r) : 0;
}
I rt_rowValue(I p, I field) {
  static const View empty = "";
  auto r = reinterpret_cast<Dict::Row *>(p);
  if (!r) return field ? I(&empty) : 0;
  return field ? I(r->fields[field-1]) : r->count;
}
// Fused scan over immutable rows. Parse only the requested prefix.
// Copies at the index boundary preserve snapshots even for nested loops.
I rt_ingest(I p, I xs, I start, I layout, I delta) {
  auto rows = tokens(xs);
  if (size_t(start) >= rows.size()) return 0;
  rows = rows.subspan(start);
  rt_reserveIndex(p, rows.size());
  unsigned a = layout & 15, b = (layout>>4)&15,
           c = (layout>>8)&15, d = (layout>>12)&15;
  auto last = max(max(a,b),max(c,d));
  for (View line : rows) {
    View f[8];
    size_t i = 0;
    unsigned n = 0;
    while (n <= last) {
      while (i < line.size() && space(line[i])) ++i;
      if (i == line.size()) break;
      auto begin = i++;
      while (i < line.size() && !space(line[i])) ++i;
      f[n++] = line.substr(begin, i-begin);
    }
    if (!n) continue;
    while (n <= last) f[n++] = "";
    auto &index = dict(p);
    if (f[a].size()+f[b].size() <= 7 &&
        (index.used+1)*4 <= index.joined.size()*3) {
      auto code = Dict::combined(f[a],f[b]);
      auto &r = index.shortRow(code);
      if (!r.name) {
        if (index.used == UINT32_MAX) throw length_error("too many keys");
        ++index.used;
        r.name = code;
      }
      r.count = counted(__int128(r.count)+delta);
      r.fields[0] = index.snapshot(f[c]);
      r.fields[1] = index.snapshot(f[d]);
    } else {
      S key(f[a]);
      key.append(f[b]);
      View name(key);
      rt_observe(p, I(&name), delta, I(&f[c]), I(&f[d]));
    }
  }
  return 0;
}
I rt_has(I p, I k) { return dict(p).find(str(k)) != nullptr; }
I rt_put(I p, I k, I v) {
  dict(p).put(str(k), str(v));
  return 0;
}
I rt_putCopy(I p, I k, I v) { return rt_put(p, k, v); }
I rt_lookup(I p, I k) {
  auto r = dict(p).find(str(k));
  return borrow(r ? r->value() : View(""));
}
I rt_keys(I p) { return keep(dict(p).keys()); }
I rt_sortedKeys(I p) {
  auto t = dict(p).keys();
  sort(t.begin(), t.end());
  return keep(move(t));
}
// Stable ordering by one or more integer or text columns.
struct Order {
  struct Column {
    L numbers;
    vector<S> texts;
  };
  vector<Column> columns;
  vector<uint32_t> items;
};
static deque<Order> orders;
I rt_order_new() {
  orders.emplace_back();
  return I(&orders.back());
}
static Order::Column &orderColumn(I p, I slot) {
  auto &columns = reinterpret_cast<Order *>(p)->columns;
  if (columns.size() <= size_t(slot)) columns.resize(slot + 1);
  return columns[slot];
}
I rt_order_int(I p, I slot, I value) {
  orderColumn(p, slot).numbers.push_back(value);
  return 0;
}
// The row's own storage may be reclaimed, so text keys are copied.
I rt_order_text(I p, I slot, I value) {
  orderColumn(p, slot).texts.emplace_back(str(value));
  return 0;
}
I rt_order_item(I p, I i) {
  reinterpret_cast<Order *>(p)->items.push_back(i);
  return 0;
}
I rt_order_by(I seq, I p) {
  auto source = tokens(seq);
  auto &[columns, items] = *reinterpret_cast<Order *>(p);
  vector<uint32_t> index(items.size());
  iota(index.begin(), index.end(), 0u);
  stable_sort(index.begin(), index.end(), [&](uint32_t a, uint32_t b) {
    for (auto &c : columns) {
      if (c.texts.empty()) {
        if (c.numbers[a] != c.numbers[b]) return c.numbers[a] < c.numbers[b];
      } else if (int d = c.texts[a].compare(c.texts[b]))
        return d < 0;
    }
    return false;
  });
  T result;
  result.reserve(items.size());
  for (auto i : index) result.push_back(source[items[i]]);
  orders.pop_back();
  return keep(move(result));
}
I rt_mul(I a, I b) { return counted(__int128(a) * b); }
I rt_mulDiv(I a, I b, I d) {
  return a < 0 || b < 0 || d <= 0 ? -1 : counted(__int128(a) * b / d);
}
I rt_mulDivUp(I a, I b, I d) {
  return a < 0 || b < 0 || d <= 0 ? -1 : counted((__int128(a) * b + d - 1) / d);
}
I rt_ceilMulDiv(I a, I b, I d) {
  if (a < 0 || b < 0 || d <= 0)
    return -1;
  return sat((__int128(a) * b + d - 1) / d);
}
static Extras *columnData(I p, I k) {
  auto r = dict(p).find(str(k));
  return r ? r->extra() : nullptr;
}
I rt_bump(I p, I k, I v) {
  auto &r = dict(p).ensure(str(k));
  r.counter(counted(__int128(r.count()) + v));
  return 0;
}
I rt_tally(I p, I k) {
  auto r = dict(p).find(str(k));
  return r ? r->count() : 0;
}
I rt_setCount(I p, I key, I n) {
  dict(p).ensure(str(key)).counter(counted(n));
  return 0;
}
// Find the first offending position. The sentinel is the input length,
// allowing callers to order distinct failure kinds with a simple minimum.
I rt_repeatAt(I seq) {
  unordered_map<View,bool> seen;
  I i=0;
  for (auto v : tokens(seq)) {
    if (!seen.emplace(v,true).second) break;
    ++i;
  }
  return i;
}
I rt_missingAt(I seq, I domain) {
  unordered_map<View,bool> known;
  for (auto v : tokens(domain)) known.emplace(v,true);
  I i=0;
  for (auto v : tokens(seq)) {
    if (!known.contains(v)) break;
    ++i;
  }
  return i;
}
static View nextToken(View &s) {
  while (!s.empty() && space(s.front())) s.remove_prefix(1);
  size_t n=0;
  while (n<s.size() && !space(s[n])) ++n;
  auto word=s.substr(0,n);
  s.remove_prefix(n);
  return word;
}
// Index a sequence of whitespace records by the first k tokens. A single
// space between tokens makes composite keys unambiguous. Own every snapshot.
I rt_indexRows(I seq, I start, I k) {
  auto p=rt_table();
  auto &d=dict(p);
  auto rows=tokens(seq);
  if (k<=0) return p;
  for (size_t i=max<I>(0,start); i<rows.size(); ++i) {
    auto rest=rows[i];
    S key;
    for (I j=0;j<k;++j) {
      auto word=nextToken(rest);
      if (word.empty()) { key.clear(); break; }
      if (j) key+=' ';
      key.append(word);
    }
    if (key.empty()) continue;
    auto &r=d.ensure(key);
    r.counter(r.count()+1); // bounded by the maximum token sequence length
    d.put(key, rows[i]);
  }
  return p;
}
I rt_tallies(I p, I names) {
  auto rest=str(names);
  S result;
  for (;;) {
    auto name=nextToken(rest);
    if (name.empty()) break;
    if (!result.empty()) result+=' ';
    auto r=dict(p).find(name);
    result+=to_string(r ? r->count() : 0);
  }
  return keep(move(result));
}
// Advance one named state machine. A rejected first event still registers
// the key and its initial state for subsequent queries.
I rt_advance(I p, I key, I initial, I next, I graph) {
  auto &d=dict(p);
  auto k=str(key);
  if (!d.find(k)) d.put(k,str(initial));
  auto current=d.find(k)->value();
  if (!rt_edge(graph,I(&current),next)) return 0;
  d.put(k,str(next));
  return 1;
}
I rt_columnSize(I p, I k) {
  auto r = columnData(p, k);
  return r ? r->count() : 0;
}
I rt_columnRank(I p, I k, I i, I fallback) {
  auto r = columnData(p, k);
  if (!r || i < 0 || size_t(i) >= r->count())
    return fallback;
  // Counting selection avoids copying and partitioning dense small values.
  // Rank queries must preserve insertion order for later snapshots.
  if (r->values.empty() && r->small.size() >= 128) {
    unsigned hi=*max_element(r->small.begin(),r->small.end());
    if (hi<2048 && hi<=r->small.size()*2) {
      uint32_t counts[2048];
      fill_n(counts,hi+1,0u);
      for (auto x:r->small) ++counts[x];
      auto left=i;
      for (unsigned x=0;x<=hi;++x) {
        if (left<counts[x]) return x;
        left-=counts[x];
      }
    }
  }
  auto pick = [i](auto xs) -> I {
    nth_element(xs.begin(), xs.begin() + i, xs.end());
    return xs[i];
  };
  return r->values.empty() ? pick(r->small) : pick(r->values);
}
I rt_columnMax(I p, I k, I fallback) {
  auto r = columnData(p, k);
  if (!r || !r->count())
    return fallback;
  return r->values.empty() ? I(*max_element(r->small.begin(), r->small.end()))
                           : *max_element(r->values.begin(), r->values.end());
}
I rt_columnSum(I p, I k) {
  auto r = columnData(p, k);
  if (!r)
    return 0;
  if (r->values.empty())
    return sat(accumulate(r->small.begin(), r->small.end(), uint64_t(0)));
  I total = 0;
  for (I x : r->values)
    total = sat(__int128(total) + x);
  return total;
}
I rt_collect(I p, I k, I v) {
  dict(p).ensure(str(k)).storage().add(v);
  return 0;
}
I rt_column(I p, I k) {
  auto r = columnData(p, k);
  return keep(r ? r->snapshot() : L{});
}
// A builder's backing bytes stay private. Consumers always get snapshots.
I rt_append(I p, I key, I text) {
  dict(p).ensure(str(key)).storage().buffer.append(str(text));
  return 0;
}
I rt_takeBuilt(I p, I key) {
  auto r = columnData(p, key);
  return keep(r ? move(r->buffer) : S{});
}
I rt_text(I p) {
  auto r = dict(p).find("");
  return keep(r && r->extra() ? r->extra()->buffer : S{});
}
I rt_built(I p, I key) {
  auto r = columnData(p, key);
  return keep(r ? r->buffer : S{});
}
I rt_sortedColumn(I p, I key) {
  auto r = columnData(p, key);
  return keep(r ? sortInts(r->snapshot()) : L{});
}
I rt_getInt(I p, I i, I d) {
  return i >= 0 && size_t(i) < vec(p).size() ? vec(p)[i] : d;
}
I rt_and32(I a, I b) { return uint32_t(a) & uint32_t(b); }
I rt_mul32(I a, I b) { return uint32_t(a) * uint32_t(b); }
I rt_xor32(I a, I b) { return uint32_t(a) ^ uint32_t(b); }
I rt_hex32(I x) {
  char s[9];
  snprintf(s, sizeof s, "%08x", uint32_t(x));
  return keep(S(s));
}
I rt_satAdd(I a, I b) { return sat(__int128(a) + b); }
I rt_satMul(I a, I b) { return sat(__int128(a) * b); }
I rt_gzip(I p) { return keep(codec(str(p), true)); }
I rt_gunzip(I p) { return keep(codec(str(p), false)); }
I rt_numberList(I p, I lo, I hi) {
  L out;
  for (auto &s : tokens(p)) {
    I n = decimal(s, LIMIT + 1);
    if (n < lo || n > hi)
      return keep(L{});
    out.push_back(n);
  }
  return keep(move(out));
}
I rt_csv(I p) {
  auto s = pack(vec(p));
  replace(s.begin(), s.end(), ' ', ',');
  return keep(move(s));
}
// Fixed interop demonstration. Data is passed as argv, never as Python source.
I rt_medianText(I p) {
  int pipefd[2];
  if (pipe(pipefd))
    return keep(S{});
  pid_t child = fork();
  if (child == 0) {
    close(pipefd[0]);
    dup2(pipefd[1], 1);
    close(pipefd[1]);
    execlp("python3", "python3", "-I", "-c",
           "import "
           "statistics,sys;print(statistics.median(map(int,sys.argv[1].split(',"
           "'))))",
           S(str(p)).c_str(), nullptr);
    _exit(127);
  }
  close(pipefd[1]);
  char buf[128];
  auto n = read(pipefd[0], buf, sizeof(buf));
  close(pipefd[0]);
  int status;
  if (child < 0 || waitpid(child, &status, 0) != child || status || n < 0)
    return keep(S{});
  return keep(trimText(S(buf, n)));
}
}
#include "http.hpp"
