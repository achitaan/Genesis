// Regular expressions: regex.py turns each pattern into C++ functions; this file runs them. Also generators and statistics.
#pragma once

struct RxS {  // state of one match attempt; positions are byte offsets
  const char *p; size_t n; bool ascii, full = false, must = false; size_t from = 0, end = 0; int last = 0, depth = 0;
  int64_t g[64], st[32], cnt[32], at[32];
};
struct Rx { int ng; bool (*go)(RxS &, size_t); const char *names[32]; };
using RxP = const Rx *;
struct RxDeep { RxS &s; RxDeep(RxS &t) : s(t) { if (++s.depth > 20000) fail(E_Runtime, "this text needs too much backtracking", 0); } ~RxDeep() { --s.depth; } };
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

struct Mo : Pooled { int64_t rc = 0; Str s; RxP rx; int last; Vec<int64_t> g; };
inline RxS rx_state(const Str &s) { RxS t; t.p = s.p; t.n = s.n; t.ascii = s.ascii(); return t; }
inline bool rx_at(RxP r, RxS &s, size_t i) { for (int k = 0; k <= 2 * r->ng + 1; ++k) s.g[k] = -1; s.last = 0; if (!r->go(s, i)) return false; s.g[0] = i; s.g[1] = s.end; return true; }
// Next match at or after byte i. After an empty match the next one at the same place must not be empty.
inline bool rx_find(RxP r, RxS &s, size_t i, bool must) {
  s.from = i; s.must = must;
  while (true) { if (rx_at(r, s, i)) return true; s.must = false; if (i >= s.n) return false; i += u8len(s.p[i]); }
}
inline Ref<Mo> rx_mo(RxP r, const RxS &s, const Str &t) { auto m = mk<Mo>(); m->s = t; m->rx = r; m->last = s.last; m->g.assign(s.g, s.g + 2 * r->ng + 2); return m; }
using MoN = Un<None, Ref<Mo>>;
inline size_t rx_pos(const Str &s, OI p) { if (!p || p->v < 0) return 0; if (!p->small()) return s.n + 1; int64_t k = p->i(); return k > (int64_t)slen(s) ? s.n : bytepos(s, k); }
inline MoN rx_match(RxP r, const Str &t, OI pos, bool full) { RxS s = rx_state(t); s.full = full; if (rx_at(r, s, std::min(rx_pos(t, pos), t.n))) return MoN{rx_mo(r, s, t)}; return MoN{None()}; }
inline MoN rx_search(RxP r, const Str &t, OI pos) { RxS s = rx_state(t); if (rx_find(r, s, std::min(rx_pos(t, pos), t.n), false)) return MoN{rx_mo(r, s, t)}; return MoN{None()}; }
struct RxCur { RxP r; Str t; RxS s; size_t i = 0; bool must = false, over = false;
  bool step() { if (over || !rx_find(r, s, i, must)) { over = true; return false; } i = s.g[1]; must = s.g[0] == s.g[1]; return true; }
  bool next() { return step(); } Ref<Mo> get() { return rx_mo(r, s, t); } };
inline RxCur rx_iter(RxP r, const Str &t) { return {r, t, rx_state(t)}; }
inline Str rx_part(const Str &t, const int64_t *g, int k) { return g[2 * k + 1] < 0 ? Str() : t.sub(g[2 * k], g[2 * k + 1] - g[2 * k]); }
template <class T> Ref<List<T>> rx_all(RxP r, const Str &t) {
  auto o = mk<List<T>>(); auto c = rx_iter(r, t);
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
template <class T> T rx_last(const Ref<Mo> &m) { const char *n = m->last ? m->rx->names[m->last] : nullptr; if constexpr (std::is_same_v<T, Str>) return Str(n, strlen(n)); else return n ? T{Str(n, strlen(n))} : T{None()}; }
template <class K> int rx_which(const Ref<Mo> &m, const K &k, int L) {
  if constexpr (wrapped<K>) return rx_which(m, plain(k), L);
  else if constexpr (is_un<K>::value) return std::visit([&](auto &x) { return rx_which(m, x, L); }, k.v);
  else if constexpr (std::is_same_v<K, Str>) { for (int i = 1; i <= m->rx->ng; ++i) if (const char *n = m->rx->names[i]) if (k.n == strlen(n) && !memcmp(k.p, n, k.n)) return i; }
  else if constexpr (is_num<K> && !std::is_same_v<K, double>) { Int i = num(k); if (cmp(i, Int(0)) >= 0 && cmp(i, Int(m->rx->ng)) <= 0) return (int)i.i(); }
  fail(E_Index, "no such group", L);
}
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

inline void rx_put(std::string &o, const RxCur &c, int k) { if (c.s.g[2 * k + 1] >= 0) o.append(c.t.p + c.s.g[2 * k], c.s.g[2 * k + 1] - c.s.g[2 * k]); }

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
template <class T> bool finite_(const Vec<T> &v, int L) { if constexpr (std::is_same_v<T, double>) for (double x : v) if (!std::isfinite(x)) fail(E_Runtime, "statistics of infinite or NaN values are not supported by the experiment", L); return true; }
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
  if constexpr (is_num<T> || is_ex<T>) return co<R>(o_div(o_add(v[n / 2 - 1], v[n / 2], L), Int(2), L)); else fail(E_Type, "median of mixed values", L);
}
inline double fsum_(const Ref<List<double>> &x, int L) { for (double d : x->v) if (!std::isfinite(d)) { double s = 0; for (double y : x->v) s += y; return s; } mpq_class a; sums(x->v, a, nullptr); return q2d(a, L); }
template <class T> T st_mode(const Ref<List<T>> &x, int L) { if (x->v.empty()) st_fail("no mode for empty data", L); return std::get<0>(m_most_common(counter_<T>(x, L), OI(Int(1)), L)->v[0]); }

// zip(*rows)
template <class T> struct StarCur { Ref<List<Ref<Iter<T>>>> r; int L; Vt<T> v; bool next() { v.r = mk<List<T>>(); if (r->v.empty()) return false; for (auto &c : r->v) { T x; if (!c->f(&x)) return false; v.r->v.push_back(x); } return true; } Vt<T> &get() { return v; } };
template <class T, class X> StarCur<T> star_zip(X &&x, int L) { auto r = mk<List<Ref<Iter<T>>>>(); each(x, L, [&](auto &&y) {
    if constexpr (tup_of<D<decltype(y)>>::ok) { auto l = mk<List<T>>(); std::apply([&](auto &...z) { (l->v.push_back(co<T>(z)), ...); }, tup_of<D<decltype(y)>>::get(y)); r->v.push_back(iter_<T>(l, L)); }
    else r->v.push_back(iter_<T>(y, L));
    return true; }); return {r, L}; }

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
inline double hypot_(double x, double y) { if (!std::isfinite(x) || !std::isfinite(y)) return std::hypot(x, y); mpq_class a(x), b(y); return sqrt_q(a * a + b * b); }
