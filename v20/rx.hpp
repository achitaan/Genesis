// Regular expressions: regex.py turns each pattern into C++ functions; this file runs them. Also generators and statistics.
#pragma once

struct Rx;
struct RxS {  // state of one match attempt; positions are byte offsets
  const char *p; size_t n; bool ascii, full = false, must = false; size_t from = 0, end = 0; int last = 0, depth = 0; const Rx *rx = nullptr;
  int64_t g[64], st[32], cnt[32], at[32];
};
struct Rx { int ng; bool (*go)(RxS &, size_t); const char *names[32]; const struct RxProg *prog = nullptr; const char *text = ""; };
using RxP = const Rx *;
struct RxDeep { RxS &s; RxDeep(RxS &t) : s(t) { if (++s.depth > 20000) stop("this text needs too much backtracking", 0); } ~RxDeep() { --s.depth; } };
HOT uint32_t rx_ch(const RxS &s, size_t &j) { unsigned char c = s.p[j]; if (c < 0x80) { ++j; return c; } return u8get(s.p, j); }
HOT size_t rx_back(const RxS &s, size_t j) { do --j; while ((s.p[j] & 0xc0) == 0x80); return j; }
inline bool rx_end(RxS &s, size_t i) { if ((s.full && i != s.n) || (s.must && i == s.from)) return false; s.end = i; return true; }
inline bool rx_yes(RxS &, size_t) { return true; }
inline bool rx_digit(uint32_t c) { return c < 128 ? c >= '0' && c <= '9' : in_ranges(uni_decimal, c); }
inline bool rx_word(uint32_t c) { return c < 128 ? isalnum(c) || c == '_' : in_ranges(uni_alnum, c); }
inline bool rx_space(uint32_t c) { return c < 128 ? sp(c) : in_ranges(uni_space, c); }
inline bool rx_aword(uint32_t c) { return c < 128 && (isalnum(c) || c == '_'); }
inline bool rx_aspace(uint32_t c) { return c == ' ' || (c >= 9 && c <= 13); }
template <bool A> bool rx_bound(const RxS &s, size_t i) {
  auto w = [](uint32_t c) { return A ? rx_aword(c) : rx_word(c); };
  bool a = false, b = false; if (i) { size_t j = rx_back(s, i); a = w(rx_ch(s, j)); } if (i < s.n) { size_t j = i; b = w(rx_ch(s, j)); } return a != b;
}
inline bool rx_ref(const RxS &s, int k, size_t &i) { int64_t a = s.g[2 * k], b = s.g[2 * k + 1]; if (b < 0 || s.n - i < (size_t)(b - a) || memcmp(s.p + a, s.p + i, b - a)) return false; i += b - a; return true; }
// The text of a group again, in either case.
uint32_t rx_small(uint32_t c);
template <bool ASCII> bool rx_ref_any(const RxS &s, int k, size_t &i) {
  int64_t a = s.g[2 * k], b = s.g[2 * k + 1]; if (b < 0) return false;
  size_t j = i; auto low = [](uint32_t c) { return c < 128 ? (uint32_t)tolower(c) : ASCII ? c : rx_small(c); };
  for (size_t at = a; at < (size_t)b;) { if (j >= s.n || low(rx_ch(s, at)) != low(rx_ch(s, j))) return false; }
  i = j; return true;
}

// Patterns that are only known at run time: the same matching as regex.py writes out, as a program of nodes.
struct RxN { enum Op { One, Many, Loop, Enter, Open, Close, Alt, At, Look, Ref, End, Yes } op; int next = -1, a = 0, b = 0; int64_t lo = 0, hi = 0; bool flag = false; std::function<bool(uint32_t)> one; std::vector<int> alts; };
struct RxProg {
  std::vector<RxN> ns; int start = 0;
  bool go(int k, RxS &s, size_t i) const {
    RxDeep deep(s); const RxN &n = ns[k];
    switch (n.op) {
    case RxN::One: { if (i >= s.n) return false; uint32_t c = rx_ch(s, i); return n.one(c) && go(n.next, s, i); }
    case RxN::Many: {
      int64_t c = 0; auto step = [&] { if (i >= s.n) return false; size_t j = i; if (!n.one(rx_ch(s, j))) return false; i = j; ++c; return true; };
      if (n.flag) { while (true) { if (c >= n.lo && go(n.next, s, i)) return true; if (c >= n.hi || !step()) return false; } }
      while (c < n.hi && step()) {}
      while (c >= n.lo) { if (go(n.next, s, i)) return true; if (c-- == 0) break; i = rx_back(s, i); }
      return false; }
    case RxN::Enter: { int64_t c = s.cnt[n.a], l = s.at[n.a]; s.cnt[n.a] = 0; s.at[n.a] = -1; if (go(n.next, s, i)) return true; s.cnt[n.a] = c; s.at[n.a] = l; return false; }
    case RxN::Loop: {
      int64_t c = s.cnt[n.a], l = s.at[n.a];
      auto more = [&] { s.cnt[n.a] = c + 1; s.at[n.a] = i; if (go(n.b, s, i)) return true; s.cnt[n.a] = c; s.at[n.a] = l; return false; };
      if (c < n.lo) { s.cnt[n.a] = c + 1; if (go(n.b, s, i)) return true; s.cnt[n.a] = c; return false; }  // as in Python, these don't count as the last place
      bool may = c < n.hi && l != (int64_t)i;
      if (n.flag) return go(n.next, s, i) || (may && more());
      return (may && more()) || go(n.next, s, i); }
    case RxN::Open: { int64_t o = s.st[n.a]; s.st[n.a] = i; if (go(n.next, s, i)) return true; s.st[n.a] = o; return false; }
    case RxN::Close: {
      int g = n.a; int64_t a = s.g[2 * g], b = s.g[2 * g + 1]; int l = s.last; s.g[2 * g] = s.st[g]; s.g[2 * g + 1] = i; s.last = g;
      if (go(n.next, s, i)) return true;
      s.g[2 * g] = a; s.g[2 * g + 1] = b; s.last = l; return false; }
    case RxN::Alt: for (int a : n.alts) if (go(a, s, i)) return true; return false;
    case RxN::At: {
      bool ok = n.a == '^' ? i == 0 || (n.flag && s.p[i - 1] == 10) : n.a == '$' ? i == s.n || (s.p[i] == 10 && (n.flag || i + 1 == s.n)) : n.a == 'Z' ? i == s.n : s.n && (n.lo ? rx_bound<true>(s, i) : rx_bound<false>(s, i)) == (n.a == 'b');  // in empty text \\B fails too, as in Python 3.13
      return ok && go(n.next, s, i); }
    case RxN::Look: { RxS o = s; size_t from = i; bool room = true; for (int64_t k = 0; k < n.lo && room; ++k) { if (!from) room = false; else do --from; while (from && (s.p[from] & 0xc0) == 0x80); } bool yes = room && go(n.a, s, from); if (n.flag) { s = o; return !yes && go(n.next, s, i); } if (!yes) return false; if (go(n.next, s, i)) return true; s = o; return false; }
    case RxN::Ref: return (n.lo == 2 ? rx_ref_any<false>(s, n.a, i) : n.lo ? rx_ref_any<true>(s, n.a, i) : rx_ref(s, n.a, i)) && go(n.next, s, i);
    case RxN::Yes: return true;
    default: return rx_end(s, i);
    }
  }
};
inline bool rx_run(RxS &s, size_t i) { return s.rx->prog->go(s.rx->prog->start, s, i); }
// Reads a pattern. bad() covers what is not valid and what is not supported.
struct RxRead {
  const std::string &t; int L; RxProg &p; int f = 0;  // f: Python's flags I = 2, M = 8, S = 16, A = 256
  size_t i = 0; int groups = 0, reps = 0; std::vector<std::string> names{""}; std::vector<bool> closed{false};
  // What was read, before it is known what follows.
  struct Tree { int kind; std::function<bool(uint32_t)> one; std::vector<Tree> kids; int64_t lo = 0, hi = 0; int g = 0; bool flag = false; };
  enum { ONE, SEQ, ALT, GROUP, REP, AT, LOOK, REF };
  [[noreturn]] void bad() { std::string m = "the regular expression " + t + ", built at run time, is not supported by the experiment"; stop(mkstr(m.data(), m.size()), L); }
  // The error that Python's re gives, with the position in characters.
  [[noreturn]] void wrong(std::string m, size_t at) {
    size_t col = 0, line = 1, n = 0; for (size_t j = 0; j < at && j < t.size(); ++j) if ((t[j] & 0xc0) != 0x80) { ++n; ++col; if (t[j] == 10) { ++line; col = 0; } }
    m += " at position " + std::to_string(n); if (t.find(char(10)) != std::string::npos) m += " (line " + std::to_string(line) + ", column " + std::to_string(col + 1) + ")";
    fail(E_Re, mkstr(m.data(), m.size()), L);
  }
  bool is(char c) const { return i < t.size() && t[i] == c; }
  bool eat(char c) { if (!is(c)) return false; ++i; return true; }
  uint32_t ch() { if (i >= t.size()) bad(); unsigned char c = t[i]; if (c < 0x80) { ++i; return c; } return u8get(t.data(), i); }
  // The same test, for both cases of a letter.
  std::function<bool(uint32_t)> fold(std::function<bool(uint32_t)> test) const {
    if (!(f & 2)) return test;
    bool all = !(f & 256);
    return [=](uint32_t d) { uint32_t c = d; if (all) c = d == 0x130 || d == 0x131 ? 'i' : d == 0x17f ? 's' : d == 0x212a ? 'k' : d; return test(c) || (c < 128 && isalpha(c) && test(c ^ 32)); };
  }
  void plain_case(uint32_t c) { if ((f & 2) && c > 127) bad(); }
  std::function<bool(uint32_t)> kind(uint32_t c) const {
    if (f & 256) switch (c) { case 'd': return [](uint32_t c) { return c >= '0' && c <= '9'; }; case 'w': return rx_aword; case 's': return rx_aspace; case 'D': return [](uint32_t c) { return !(c >= '0' && c <= '9'); }; case 'W': return [](uint32_t c) { return !rx_aword(c); }; case 'S': return [](uint32_t c) { return !rx_aspace(c); }; }
    switch (c) { case 'd': return rx_digit; case 'w': return rx_word; case 's': return rx_space; case 'D': return [](uint32_t c) { return !rx_digit(c); }; case 'W': return [](uint32_t c) { return !rx_word(c); }; case 'S': return [](uint32_t c) { return !rx_space(c); }; }
    return {};
  }
  uint32_t escaped(uint32_t c) {
    switch (c) { case 'n': return 10; case 't': return 9; case 'r': return 13; case 'f': return 12; case 'v': return 11; case 'a': return 7; case '\\': return c; }
    if (c < 128 && isalpha(c) && c != 'x' && c != 'u' && c != 'U' && c != 'N') wrong(std::string("bad escape \\") + (char)c, i - 2);
    if (c < 128 && isalnum(c)) bad();
    return c;
  }
  Tree set() {
    size_t open = i - 1; bool neg = eat('^'), first = true; std::vector<std::pair<uint32_t, uint32_t>> rs; std::vector<std::function<bool(uint32_t)>> ks;
    auto item = [&](uint32_t &c) { if (i >= t.size()) wrong("unterminated character set", open); c = ch(); if (c != '\\') return true; if (i >= t.size()) wrong("bad escape (end of pattern)", i - 1); c = ch(); if (auto k = kind(c)) { ks.push_back(k); return false; } c = c == 'b' ? 8 : escaped(c); return true; };
    while (first || !is(']')) {
      first = false; uint32_t a, b; size_t from = i;
      if (!item(a)) { if (is('-') && i + 1 < t.size() && t[i + 1] != ']') { ++i; item(b); wrong("bad character range " + t.substr(from, i - from), from); } continue; }
      if (is('-') && i + 1 < t.size() && t[i + 1] != ']') { ++i; if (!item(b) || b < a) wrong("bad character range " + t.substr(from, i - from), from); rs.push_back({a, b}); } else rs.push_back({a, a});
    }
    ++i; for (auto &[a, b] : rs) plain_case(a), plain_case(b);
    auto in = fold([=](uint32_t c) { bool in = false; for (auto &[a, b] : rs) in |= c >= a && c <= b; for (auto &k : ks) in = in || k(c); return in; });
    return {ONE, [=](uint32_t c) { return in(c) != neg; }, {}};
  }
  Tree atom() {
    uint32_t c = ch();
    if (c == '.' && (f & 16)) return {ONE, [](uint32_t) { return true; }, {}};
    if (c == '.') return {ONE, [](uint32_t c) { return c != 10; }, {}};
    if (c == '[') return set();
    if (c == '^' || c == '$') { Tree r{AT, {}, {}}; r.g = c; r.flag = f & 8; return r; }
    size_t open = i - 1;
    if (c == '\\') {
      if (i >= t.size()) wrong("bad escape (end of pattern)", open);
      c = ch();
      if (auto k = kind(c)) return {ONE, k, {}};
      if (c == 'b' || c == 'B' || c == 'Z' || c == 'A') { Tree r{AT, {}, {}}; r.g = c == 'A' ? '^' : c; r.lo = f & 256; return r; }
      if (c >= '1' && c <= '9') { Tree r{REF, {}, {}}; r.lo = !(f & 2) ? 0 : f & 256 ? 1 : 2; r.g = c - '0'; if (i < t.size() && isdigit((unsigned char)t[i])) bad(); if (r.g > groups) wrong("invalid group reference " + std::to_string(r.g), i - 1); if (!closed[r.g]) wrong("cannot refer to an open group", open); return r; }
      c = escaped(c);
    } else if (c == '(') {
      int g = 0; bool look = false, neg = false, behind = false;
      if (eat('?')) {
        if (eat(':')) {}
        else if (is('=') || is('!')) { look = true; neg = t[i++] == '!'; }
        else if (i + 1 < t.size() && t[i] == '<' && (t[i + 1] == '=' || t[i + 1] == '!')) { ++i; look = behind = true; neg = t[i++] == '!'; }
        else if (i + 1 < t.size() && t[i] == 'P' && t[i + 1] == '<') {
          i += 2; std::string n; while (!is('>')) { unsigned char d = i < t.size() ? t[i] : 0; if (!(isalpha(d) || d == '_' || (isdigit(d) && !n.empty()))) bad(); n += d; ++i; }
          ++i; if (n.empty() || std::find(names.begin(), names.end(), n) != names.end()) bad();
          g = ++groups; names.push_back(n); closed.push_back(false);
        } else bad();
      } else g = ++groups, names.push_back(""), closed.push_back(false);
      if (groups > 30) bad();
      Tree r{look ? LOOK : GROUP, {}, {}}; r.g = g; r.flag = neg; r.kids.push_back(alt());
      if (!eat(')')) wrong("missing ), unterminated subpattern", open);
      if (g) closed[g] = true;
      if (behind) r.lo = width(r.kids[0]);
      return r;
    } else if (c == '*' || c == '+' || c == '?') wrong("nothing to repeat", open);
    else if (c == '{') { --i; int64_t lo, hi; if (times(lo, hi)) wrong("nothing to repeat", open); ++i; }
    plain_case(c); return {ONE, fold([c](uint32_t d) { return d == c; }), {}};
  }
  // How many characters x always matches, for a look-behind.
  int64_t width(const Tree &x) {
    int64_t w = 0;
    switch (x.kind) {
    case ONE: return 1;
    case SEQ: for (auto &y : x.kids) w += width(y); return w;
    case ALT: w = width(x.kids[0]); for (auto &y : x.kids) if (width(y) != w) bad(); return w;
    case GROUP: return width(x.kids[0]);
    case REP: if (x.lo != x.hi) bad(); return x.lo * width(x.kids[0]);
    case AT: case LOOK: return 0;
    default: bad();
    }
  }
  bool times(int64_t &lo, int64_t &hi) {
    const int64_t many = int64_t(1) << 62;
    if (eat('*')) { lo = 0, hi = many; return true; }
    if (eat('+')) { lo = 1, hi = many; return true; }
    if (eat('?')) { lo = 0, hi = 1; return true; }
    if (!is('{')) return false;
    size_t j = i + 1; std::string a, b; bool comma = false;
    while (j < t.size() && isdigit((unsigned char)t[j])) a += t[j++];
    if (j < t.size() && t[j] == ',') { comma = true; ++j; while (j < t.size() && isdigit((unsigned char)t[j])) b += t[j++]; }
    if (j >= t.size() || t[j] != '}' || (a.empty() && !comma)) return false;  // plain text
    if (a.size() > 8 || b.size() > 8) bad();
    lo = a.empty() ? 0 : atoll(a.c_str()); hi = !comma ? lo : b.empty() ? many : atoll(b.c_str());
    if (hi < lo) wrong("min repeat greater than max repeat", i + 1);
    i = j + 1; return true;
  }
  // With re.VERBOSE, spaces and comments between the parts mean nothing.
  void blank() { while ((f & 64) && i < t.size() && strchr(" \t\n\r\v\f#", t[i])) { if (t[i] == '#') while (i < t.size() && t[i] != '\n') ++i; else ++i; } }
  Tree seq() {
    Tree r{SEQ, {}, {}};
    for (blank(); i < t.size() && t[i] != '|' && t[i] != ')'; blank()) {
      Tree x = atom(); int64_t lo, hi; blank(); size_t from = i;
      if (times(lo, hi)) {
        if (x.kind == AT) wrong("nothing to repeat", from);
        Tree y{REP, {}, {std::move(x)}}; y.lo = lo; y.hi = hi; y.flag = eat('?');
        if (!y.flag && is('+')) bad();
        blank(); from = i; int64_t l2, h2; if (times(l2, h2)) wrong("multiple repeat", from);
        x = std::move(y);
      }
      r.kids.push_back(std::move(x));
    }
    return r;
  }
  Tree alt() { Tree r{ALT, {}, {}}; do r.kids.push_back(seq()); while (eat('|')); return r; }
  int add(RxN n) { p.ns.push_back(std::move(n)); return p.ns.size() - 1; }
  // The node that matches x and then goes on to node k.
  int build(const Tree &x, int k) {
    RxN n{}; n.next = k; n.flag = x.flag;
    switch (x.kind) {
    case ONE: n.op = RxN::One; n.one = x.one; return add(n);
    case SEQ: for (size_t j = x.kids.size(); j-- > 0;) k = build(x.kids[j], k); return k;
    case ALT: if (x.kids.size() == 1) return build(x.kids[0], k); n.op = RxN::Alt; for (auto &y : x.kids) n.alts.push_back(build(y, k)); return add(n);
    case GROUP: { if (!x.g) return build(x.kids[0], k); n.op = RxN::Close; n.a = x.g; int c = add(n); n.next = build(x.kids[0], c); n.op = RxN::Open; return add(n); }
    case AT: n.op = RxN::At; n.a = x.g; n.lo = x.lo; return add(n);
    case REF: n.op = RxN::Ref; n.a = x.g; n.lo = x.lo; return add(n);
    case LOOK: { RxN y{}; y.op = RxN::Yes; n.op = RxN::Look; n.lo = x.lo; n.a = build(x.kids[0], add(y)); return add(n); }
    default:
      n.lo = x.lo; n.hi = x.hi;
      if (x.kids[0].kind == ONE) { n.op = RxN::Many; n.one = x.kids[0].one; return add(n); }
      if (reps >= 31) bad();
      n.op = RxN::Loop; n.a = reps++; int l = add(n), body = build(x.kids[0], l); p.ns[l].b = body;
      RxN e{}; e.op = RxN::Enter; e.a = n.a; e.next = l; return add(e);
    }
  }
};
// The pattern with this text: one that was compiled with the program, or one that is read now. groups is what the program expects, or -1.
inline RxP rx_pick(const Str &s, const std::unordered_map<std::string, RxP> &known, bool other, int groups, int flags, int L) {
  std::string t(s.p, s.n); auto it = known.find(t); if (it != known.end()) return it->second;
  static std::unordered_map<std::string, RxP> made; std::string key = t + char(0) + std::to_string(flags); if (auto m = made.find(key); m != made.end() && other) return m->second;
  auto p = new RxProg; RxRead r{t, L, *p, flags}; if (flags & ~(2 | 8 | 16 | 32 | 64 | 256)) r.bad(); auto tree = r.alt(); if (r.i < t.size()) r.wrong("unbalanced parenthesis", r.i); if (r.i != t.size() || !other || (groups >= 0 && r.groups != groups)) r.bad();
  RxN end{}; end.op = RxN::End; int last = r.add(end); p->start = r.build(tree, last);
  auto x = new Rx{r.groups, rx_run, {}, p, strdup(t.c_str())}; for (int g = 1; g <= r.groups; ++g) if (!r.names[g].empty()) x->names[g] = strdup(r.names[g].c_str());
  return made[key] = x;
}

struct Mo : Pooled { int64_t rc = 0; Str s; RxP rx; int last; Vec<int64_t> g; };
inline RxS rx_state(const Str &s) { RxS t; t.p = s.p; t.n = s.n; t.ascii = s.ascii(); return t; }
inline bool rx_at(RxP r, RxS &s, size_t i) { for (int k = 0; k <= 2 * r->ng + 1; ++k) s.g[k] = -1; s.last = 0; s.rx = r; if (!r->go(s, i)) return false; s.g[0] = i; s.g[1] = s.end; return true; }
// Next match at or after byte i. After an empty match the next one at the same place must not be empty.
inline bool rx_find(RxP r, RxS &s, size_t i, bool must) {
  s.from = i; s.must = must;
  while (true) { if (rx_at(r, s, i)) return true; s.must = false; if (i >= s.n) return false; i += u8len(s.p[i]); }
}
inline Ref<Mo> rx_mo(RxP r, const RxS &s, const Str &t) { auto m = mk<Mo>(); m->s = t; m->rx = r; m->last = s.last; m->g.assign(s.g, s.g + 2 * r->ng + 2); return m; }
using MoN = Un<None, Ref<Mo>>;
inline size_t rx_pos(const Str &s, OI p) { if (!p || p->v < 0) return 0; if (!p->small()) return s.n + 1; int64_t k = p->i(); if (s.ascii()) return k > (int64_t)s.n ? s.n : (size_t)k; return k > (int64_t)slen(s) ? s.n : bytepos(s, k); }
inline MoN rx_match(RxP r, const Str &t, OI pos, bool full) { RxS s = rx_state(t); s.full = full; if (rx_at(r, s, std::min(rx_pos(t, pos), t.n))) return MoN{rx_mo(r, s, t)}; return MoN{None()}; }
inline MoN rx_search(RxP r, const Str &t, OI pos) { RxS s = rx_state(t); if (rx_find(r, s, std::min(rx_pos(t, pos), t.n), false)) return MoN{rx_mo(r, s, t)}; return MoN{None()}; }
struct RxCur { RxP r; Str t; RxS s; size_t i = 0; bool must = false, over = false;
  bool step() { if (over || !rx_find(r, s, i, must)) { over = true; return false; } i = s.g[1]; must = s.g[0] == s.g[1]; return true; }
  bool next() { return step(); } Ref<Mo> get() { return rx_mo(r, s, t); } };
inline RxCur rx_iter(RxP r, const Str &t) { return {r, t, rx_state(t)}; }
inline RxCur rx_iter(RxP r, const Str &t, OI pos) { return {r, t, rx_state(t), std::min(rx_pos(t, pos), t.n)}; }
inline Un<None, Int> rx_lastindex(const Ref<Mo> &m) { if (m->last) return {Int(m->last)}; return {None()}; }
inline Str rx_part(const Str &t, const int64_t *g, int k) { return g[2 * k + 1] < 0 ? Str() : t.sub(g[2 * k], g[2 * k + 1] - g[2 * k]); }
template <class T> Ref<List<T>> rx_all(RxP r, const Str &t, OI pos = OI(0)) {
  auto o = mk<List<T>>(); auto c = rx_iter(r, t, pos);
  while (c.step()) {
    if constexpr (std::is_same_v<T, Str>) o->v.push_back(rx_part(t, c.s.g, r->ng ? 1 : 0));
    else o->v.push_back([&]<size_t... I>(std::index_sequence<I...>) { return T(rx_part(t, c.s.g, I + 1)...); }(std::make_index_sequence<std::tuple_size_v<T>>{}));
  }
  return o;
}
template <class T> T rx_grp(const Ref<Mo> &m, int k) {
  int64_t b = m->g[2 * k + 1];
  if constexpr (std::is_same_v<T, Str>) return rx_part(m->s, m->g.data(), k); else return b < 0 ? T{None()} : T{rx_part(m->s, m->g.data(), k)};
}
template <class T> Vt<T> rx_groups(const Ref<Mo> &m) { auto l = mk<List<T>>(); for (int k = 1; k <= m->rx->ng; ++k) l->v.push_back(rx_grp<T>(m, k)); return Vt<T>{l}; }
template <class T> T rx_last(const Ref<Mo> &m) { const char *n = m->last ? m->rx->names[m->last] : nullptr; if constexpr (std::is_same_v<T, Str>) return Str(n, strlen(n)); else return n ? T{Str(n, strlen(n))} : T{None()}; }
template <class K> int rx_which(const Ref<Mo> &m, const K &k, int L) {
  if constexpr (wrapped<K>) return rx_which(m, plain(k), L);
  else if constexpr (is_un<K>::value) return std::visit([&](auto &x) { return rx_which(m, x, L); }, k.v);
  else if constexpr (std::is_same_v<K, Str>) { for (int i = 1; i <= m->rx->ng; ++i) if (const char *n = m->rx->names[i]) if (k.n == strlen(n) && !memcmp(k.p, n, k.n)) return i; }
  else if constexpr (is_num<K> && !std::is_same_v<K, double>) { Int i = num(k); if (cmp(i, Int(0)) >= 0 && cmp(i, Int(m->rx->ng)) <= 0) return (int)i.i(); }
  fail(E_Index, "no such group", L);
}
// The groups of a match whose pattern is one of several.
template <class D, class T> D rx_dict(const Ref<Mo> &m) { auto r = mk<std::remove_reference_t<decltype(*std::declval<D>())>>(); for (int i = 1; i <= m->rx->ng; ++i) if (const char *n = m->rx->names[i]) r->set(Str(n, strlen(n)), rx_grp<T>(m, i)); return r; }
inline Int rx_off(const Ref<Mo> &m, int k) { int64_t b = m->g[k]; return Int(b < 0 ? -1 : m->s.ascii() ? b : (int64_t)slen(m->s.sub(0, b))); }
template <class T> Ref<List<T>> rx_split(RxP r, const Str &t, Int max) {
  auto o = mk<List<T>>(); auto c = rx_iter(r, t); size_t at = 0; int64_t k = 0;
  while ((max.v <= 0 || k < max.i()) && c.step()) { ++k; o->v.push_back(co<T>(t.sub(at, c.s.g[0] - at))); at = c.s.g[1];
    for (int j = 1; j <= r->ng; ++j) if constexpr (std::is_same_v<T, Str>) o->v.push_back(rx_part(t, c.s.g, j)); else if (c.s.g[2 * j + 1] < 0) o->v.push_back(T{None()}); else o->v.push_back(co<T>(rx_part(t, c.s.g, j))); }
  o->v.push_back(co<T>(t.sub(at, t.n - at))); return o;
}
template <class F> Str rx_sub(RxP r, const Str &t, Int max, F f) {
  std::string o; auto c = rx_iter(r, t); size_t at = 0; int64_t k = 0;
  while ((max.v <= 0 || k < max.i()) && c.step()) { ++k; o.append(t.p + at, c.s.g[0] - at); at = c.s.g[1]; f(o, c); }
  if (!k) return t; o.append(t.p + at, t.n - at); return mkstr(o);
}

template <class F> Tup<Str, Int> rx_subn(RxP r, const Str &t, Int max, F f) {
  int64_t n = 0; Str s = rx_sub(r, t, max, [&](std::string &o, RxCur &c) { ++n; f(o, c); }); return {s, Int(n)};
}
// Replacement text that is only known at run time: pieces of text, each followed by a group number or -1.
struct RxText {
  std::vector<std::pair<std::string, int>> parts;
  RxText(RxP r, const Str &text, int L) {
    if (!memchr(text.p, '\\', text.n)) { parts.push_back({text.s(), -1}); return; }
    std::vector<std::string> c; for (size_t i = 0; i < text.n;) { size_t k = u8len(text.p[i]); c.push_back(std::string(text.p + i, k)); i += k; }
    size_t i = 0, n = c.size(); std::string next, lit;
    auto bad = [&](std::string m, size_t at) {
      m += " at position " + std::to_string(at); size_t line = 1, col = 1; bool many = false;
      for (size_t k = 0; k < n; ++k) { if (c[k] == "\n") { many = true; if (k < at) { ++line; col = 1; continue; } } if (k < at) ++col; }
      if (many) m += " (line " + std::to_string(line) + ", column " + std::to_string(col) + ")";
      fail(E_Re, mkstr(m), L);
    };
    auto fetch = [&] { if (i >= n) { next.clear(); return; } next = c[i++]; if (next == "\\") { if (i >= n) bad("bad escape (end of pattern)", n - 1); next += c[i++]; } };
    auto units = [&] { return next.empty() ? 0 : next[0] == '\\' ? 2 : 1; };
    auto tell = [&] { return i - units(); };
    auto digit = [](const std::string &s, char top) { return s.size() == 1 && s[0] >= '0' && s[0] <= top; };
    auto group = [&](int g, size_t back) { if (g > r->ng) bad("invalid group reference " + std::to_string(g), tell() - back); parts.push_back({lit, g}); lit.clear(); };
    auto put8 = [&](int v) { v &= 255; if (v < 128) lit += char(v); else { lit += char(192 | v >> 6); lit += char(128 | (v & 63)); } };
    fetch();
    while (!next.empty()) {
      std::string x = next; fetch();
      if (x[0] != '\\') { lit += x; continue; }
      std::string e = x.substr(1);
      if (e == "g") {
        if (next != "<") bad("missing <", tell());
        fetch(); std::string name; size_t len = 0;
        while (true) { std::string y = next; bool end = y.empty(); size_t u = units(); fetch(); if (end) { if (name.empty()) bad("missing group name", tell()); bad("missing >, unterminated name", tell() - len); } if (y == ">") { if (name.empty()) bad("missing group name", tell() - 1); break; } name += y; len += u; }
        if (std::all_of(name.begin(), name.end(), [](char q) { return q >= '0' && q <= '9'; })) { long v = name.size() > 9 ? 999999999 : std::stol(name); if (v > r->ng) bad("invalid group reference " + name.substr(std::min(name.find_first_not_of('0'), name.size() - 1)), tell() - len - 1); group(v, 0); continue; }
        bool word = !(name[0] >= '0' && name[0] <= '9'); for (unsigned char q : name) word = word && (q >= 128 || isalnum(q) || q == '_');
        std::string q; put_quoted(q, mkstr(name)); if (!word) bad("bad character in group name " + q, tell() - len - 1);
        int g = 0; for (int k = 1; k <= r->ng; ++k) if (r->names[k] && name == r->names[k]) g = k;
        if (!g) fail(E_Index, mkstr("unknown group name " + q), L);
        group(g, 0);
      } else if (e == "0") {
        int v = 0; for (int k = 0; k < 2 && digit(next, '7'); ++k) { v = v * 8 + next[0] - '0'; fetch(); } put8(v);
      } else if (digit(e, '9')) {
        std::string d = e; bool oct = false;
        if (digit(next, '9')) { d += next; fetch(); if (d[0] < '8' && d[1] < '8' && digit(next, '7')) { d += next; fetch(); oct = true; int v = std::stoi(d, nullptr, 8); if (v > 255) bad("octal escape value \\" + d + " outside of range 0-0o377", tell() - 4); put8(v); } }
        if (!oct) group(std::stoi(d), d.size());
      } else {
        static const char from[] = "abfnrtv\\", to[] = "\a\b\f\n\r\t\v\\"; const char *at = e.size() == 1 ? strchr(from, e[0]) : nullptr;
        if (at && *at) lit += to[at - from]; else { if (e.size() == 1 && isalpha((unsigned char)e[0])) bad("bad escape \\" + e, tell() - 2); lit += x; }
      }
    }
    parts.push_back({lit, -1});
  }
  void put(std::string &o, const RxCur &c) const;
};
inline void rx_put(std::string &o, const RxCur &c, int k) { if (c.s.g[2 * k + 1] >= 0) o.append(c.t.p + c.s.g[2 * k], c.s.g[2 * k + 1] - c.s.g[2 * k]); }
inline void RxText::put(std::string &o, const RxCur &c) const { for (auto &[s, g] : parts) { o += s; if (g >= 0) rx_put(o, c, g); } }

// m.expand(text): the text of a replacement for this match.
inline Str rx_expand(const Ref<Mo> &m, const Str &text, int L) {
  RxText w(m->rx, text, L); std::string o;
  for (auto &[s, g] : w.parts) { o += s; if (g >= 0 && m->g[2 * g + 1] >= 0) o.append(m->s.p + m->g[2 * g], m->g[2 * g + 1] - m->g[2 * g]); }
  return mkstr(o);
}

// ---------- generators ----------
struct GenBase { std::exception_ptr ex; std::suspend_always initial_suspend() { return {}; } std::suspend_always final_suspend() noexcept { return {}; } void return_void() {} void unhandled_exception() { ex = std::current_exception(); } };
template <class T> struct GenP : GenBase {
  std::optional<T> v;
  std::suspend_always yield_value(T x) { v = std::move(x); return {}; }
  Ref<Iter<T>> get_return_object() {
    auto h = std::coroutine_handle<GenP>::from_promise(*this);
    struct Own { std::coroutine_handle<GenP> h; bool on = false; ~Own() { h.destroy(); } };
    auto o = std::make_shared<Own>(h); auto r = mk<Iter<T>>();
    r->f = [o](T *out) {
      if (o->h.done()) return false; if (o->on) fail(E_Value, "generator already executing", 0);
      Depth d(0); o->on = true; o->h.resume(); o->on = false;
      if (o->h.done()) { if (o->h.promise().ex) std::rethrow_exception(std::exchange(o->h.promise().ex, nullptr)); return false; }
      *out = std::move(*o->h.promise().v); return true; };
    return r;
  }
};
template <class T, class... A> struct std::coroutine_traits<Ref<Iter<T>>, A...> { using promise_type = GenP<T>; };

// ---------- statistics ----------
template <class T> auto toqv(const T &x) { if constexpr (is_un<T>::value) return std::visit([](auto &&y) { return toq(num(y)); }, x.v); else return toq(num(x)); }
// Exact sums of x and x*x. Floats are added as integers scaled by 2**1074.
template <class T> void sums(const Vec<T> &v, mpq_class &a, mpq_class *b) {
  if constexpr (std::is_same_v<T, double>) {
    mpz_class s, t, m; auto big = [&](double x, int &e) { m = std::ldexp(std::frexp(x, &e), 53); e -= 53; };
    for (double x : v) { int e; big(x, e); if (e < -1074) { m >>= -1074 - e; e = -1074; } s += m << (e + 1074); if (b) t += (m * m) << (2 * e + 2148); }
    a = mpq_class(s, mpz_class(1) << 1074); a.canonicalize(); if (b) { *b = mpq_class(t, mpz_class(1) << 2148); b->canonicalize(); }
  } else if constexpr (std::is_same_v<T, Int>) {
    Int s, t; for (Int x : v) { s = add(s, x); if (b) t = add(t, mul(x, x)); } a = toq(s); if (b) *b = toq(t);
  } else for (auto &x : v) { mpq_class q = toqv(x); a += q; if (b) *b += q * q; }
}
template <class T> bool finite_(const Vec<T> &v, int L) { if constexpr (std::is_same_v<T, double>) for (double x : v) if (!std::isfinite(x)) stop("statistics of infinite or NaN values are not supported by the experiment", L); return true; }
template <class R> R fromq_(const mpq_class &q, int L) {
  if constexpr (std::is_same_v<R, double>) return q2d(q, L); else if constexpr (std::is_same_v<R, Frac>) return fromq(q);
  else if constexpr (std::is_same_v<R, Dec>) return d_div(dec_(norm(q.get_num())), dec_(norm(q.get_den())), L);
  else return q.get_den() == 1 ? R{norm(q.get_num())} : R{q2d(q, L)};
}
[[noreturn]] COLD inline void st_fail(const char *m, int L) { fail(E_Stats, m, L); }
template <class R, class T> R st_mean(const Ref<List<T>> &x, int L) { if (x->v.empty()) st_fail("mean requires at least one data point", L); finite_(x->v, L); mpq_class a; sums(x->v, a, nullptr); return fromq_<R>(a / (unsigned long)x->v.size(), L); }
template <class T> mpq_class st_var(const Ref<List<T>> &x, bool pop, const char *m, int L) {
  size_t n = x->v.size(); if (n < (pop ? 1 : 2)) st_fail(m, L); finite_(x->v, L); mpq_class a, b; sums(x->v, a, &b);
  return (b * (unsigned long)n - a * a) / (unsigned long)n / (unsigned long)(pop ? n : n - 1);
}
inline double sqrt_q(const mpq_class &q) {
  mpz_class n = q.get_num(), m = q.get_den(); if (n == 0) return 0; long k = (long)mpz_sizeinbase(n.get_mpz_t(), 2) - (long)mpz_sizeinbase(m.get_mpz_t(), 2) - 109; k = k >= 0 ? k / 2 : -((-k + 1) / 2);
  if (k >= 0) m <<= 2 * k; else n <<= -2 * k;
  mpz_class a = sqrt(mpz_class(n / m)); if (a * a * m != n) a |= 1;
  return k >= 0 ? q2d(mpq_class(a << k), 0) : [&] { mpq_class r(a, mpz_class(1) << -k); r.canonicalize(); return q2d(r, 0); }();
}
template <class R, class T> R st_median(const Ref<List<T>> &x, int side, int L) {
  Vec<T> v = x->v; size_t n = v.size(); if (!n) st_fail("no median for empty data", L); sort_vec(v, Id(), false, L);
  if (n % 2 || side) return co<R>(v[n % 2 || side > 0 ? n / 2 : n / 2 - 1]);
  if constexpr (is_num<T> || is_ex<T>) return co<R>(o_div(o_add(v[n / 2 - 1], v[n / 2], L), Int(2), L)); else return std::visit([&](auto a, auto b) -> R {
    if constexpr (std::is_same_v<decltype(a), decltype(b)>) return co<R>(o_div(o_add(a, b, L), Int(2), L)); else return co<R>((dbl(a) + dbl(b)) / 2); }, v[n / 2 - 1].v, v[n / 2].v);
}
inline double fsum_(const Ref<List<double>> &x, int L) { for (double d : x->v) if (!std::isfinite(d)) { double s = 0; for (double y : x->v) s += y; return s; } mpq_class a; sums(x->v, a, nullptr); return q2d(a, L); }
template <class T> T st_mode(const Ref<List<T>> &x, int L) { if (x->v.empty()) st_fail("no mode for empty data", L); return std::get<0>(m_most_common(counter_<T>(x, L), OI(Int(1)), L)->v[0]); }

// zip(*rows)
template <class T> struct StarCur { Ref<List<Ref<Iter<T>>>> r; int L; Vt<T> v; bool next() { v.r = mk<List<T>>(); if (r->v.empty()) return false; for (auto &c : r->v) { T x; if (!c->f(&x)) return false; v.r->v.push_back(x); } return true; } Vt<T> &get() { return v; } };
template <class T, class X> StarCur<T> star_zip(X &&x, int L) { auto r = mk<List<Ref<Iter<T>>>>(); auto row = [&](auto &&self, auto &&y) -> void {
    if constexpr (is_un<D<decltype(y)>>::value) std::visit([&](auto &&z) { self(self, z); }, y.v);
    else if constexpr (std::is_same_v<D<decltype(y)>, None>) fail(E_Type, "'NoneType' object is not iterable", L);
    else if constexpr (is_num<D<decltype(y)>>) fail(E_Type, concat(T_("'"), tyname_(y), T_("' object is not iterable")), L);
    else if constexpr (tup_of<D<decltype(y)>>::ok) { auto l = mk<List<T>>(); std::apply([&](auto &...z) { (l->v.push_back(co<T>(z)), ...); }, tup_of<D<decltype(y)>>::get(y)); r->v.push_back(iter_<T>(l, L)); }
    else if constexpr (requires { cur(y, L); }) r->v.push_back(iter_<T>(y, L));
    else fail(E_Type, concat(T_("'"), tyname_(y), T_("' object is not iterable")), L); };
  each(x, L, [&](auto &&y) { row(row, y); return true; }); return {r, L}; }

inline Int best_of(Int n) { return n.v < 0 ? Int(0) : n; }
inline Int bit_length(Int a) { return a.v == 0 ? Int(0) : Int((int64_t)mpz_sizeinbase(a.z().get_mpz_t(), 2)); }
inline Int pop_count(Int a) { mpz_class z = abs(a.z()); return Int((int64_t)mpz_popcount(z.get_mpz_t())); }
inline Int m_factorial(Int a, int L) { if (a.v < 0) fail(E_Value, "factorial() not defined for negative values", L); mpz_class r; mpz_fac_ui(r.get_mpz_t(), a.i()); return norm(r); }
inline Int m_comb(Int n, Int k, int L) { if (n.v < 0) fail(E_Value, "n must be a non-negative integer", L); if (k.v < 0) fail(E_Value, "k must be a non-negative integer", L); if (cmp(k, n) > 0) return Int(0); mpz_class r; Int d = sub(n, k); mpz_bin_ui(r.get_mpz_t(), n.z().get_mpz_t(), cmp(k, d) < 0 ? k.i() : d.i()); return norm(r); }
inline Int m_perm(Int n, Int k, int L) { if (n.v < 0) fail(E_Value, "n must be a non-negative integer", L); if (k.v < 0) fail(E_Value, "k must be a non-negative integer", L); if (cmp(k, n) > 0) return Int(0); Int r(1); for (int64_t i = 0; i < k.i(); ++i) r = mul(r, sub(n, Int(i))); return r; }
inline Int m_lcm(Int a, Int b, int L) { Int g = gcd_(a, b); return g.v == 0 ? g : abs_(mul(floordiv(a, g, L), b)); }
inline Int m_floor(const Dec &x, int L) { return sgnd(rescale(x, 0, R_FLOOR, L)); }
inline Int m_ceil(const Dec &x, int L) { return sgnd(rescale(x, 0, R_CEIL, L)); }
inline Int m_floor(const Frac &x, int L) { return floordiv(x.n, x.d, L); }
inline Int m_ceil(const Frac &x, int L) { return neg(floordiv(neg(x.n), x.d, L)); }
// The length of a vector, with the same corrected sum of squares as Python, so the last digit agrees.
inline double vnorm_(double *v, size_t n) {
  double max = 0; bool nan = false; for (size_t i = 0; i < n; ++i) { v[i] = std::fabs(v[i]); nan |= std::isnan(v[i]); if (v[i] > max) max = v[i]; }
  if (std::isinf(max)) return max; if (nan) return NAN; if (max == 0 || n <= 1) return max;
  int e; std::frexp(max, &e);
  if (e < -1023) { for (size_t i = 0; i < n; ++i) v[i] /= DBL_MIN; return DBL_MIN * vnorm_(v, n); }
  double scale = std::ldexp(1.0, -e), sum = 1, f1 = 0, f2 = 0;
  auto add = [&](double a, double b) { double p = a * b, low = std::fma(a, b, -p), s = sum + p; f2 += p - (s - sum); sum = s; f1 += low; };
  for (size_t i = 0; i < n; ++i) add(v[i] * scale, v[i] * scale);
  double h = std::sqrt(sum - 1 + (f1 + f2)); add(-h, h);
  return (h + (sum - 1 + (f1 + f2)) / (2 * h)) / scale;
}
inline double hypot_(double x, double y) { double v[2] = {x, y}; return vnorm_(v, 2); }
inline double vnorm_list(const Ref<List<double>> &x, int) { std::vector<double> v(x->v.begin(), x->v.end()); return vnorm_(v.data(), v.size()); }
inline Int sumprod_(const Ref<List<Int>> &a, const Ref<List<Int>> &b, int L) {
  if (a->v.size() != b->v.size()) fail(E_Value, "Inputs are not the same length", L);
  Int s(0); for (size_t i = 0; i < a->v.size(); ++i) s = o_add(s, o_mul(a->v[i], b->v[i], L), L); return s;
}
inline double sumprod_(const Ref<List<double>> &a, const Ref<List<double>> &b, int L) {
  if (a->v.size() != b->v.size()) fail(E_Value, "Inputs are not the same length", L);
  if (a->v.empty()) stop("math.sumprod of empty lists of floats is not supported by the experiment", L);
  auto o = mk<List<double>>(); for (size_t i = 0; i < a->v.size(); ++i) { double x = a->v[i], y = b->v[i], p = x * y; o->v.push_back(p); if (std::isfinite(p)) o->v.push_back(std::fma(x, y, -p)); } return fsum_(o, L);
}
