// Decimal and Fraction values with the behavior of Python's decimal (default context) and fractions modules.
#pragma once
inline bool in_uni_decimal(uint32_t c, int &d) { for (auto &r : uni_decimal) if (c >= r[0] && c <= r[1]) { d = (c - r[0]) % 10; return true; } return false; }

inline int64_t digits_(Int c) {
  if (c.small()) { int64_t x = c.i(), n = 1; while (x >= 10) { x /= 10; ++n; } return n; }
  return c.z().get_str().size();
}
inline Int p10(int64_t k, int L) {
  static std::vector<Int> t{Int(1)};
  if (k > 100000) stop("this decimal exponent is too large for the experiment", L);
  while ((int64_t)t.size() <= k) t.push_back(mul(t.back(), Int(10)));
  return t[k];
}

enum Rnd { R_EVEN, R_UP, R_DOWN5, R_TRUNC, R_AWAY, R_FLOOR, R_CEIL };
inline Rnd rnd_(const Str &s, int L) {
  static const char *const names[] = {"ROUND_HALF_EVEN", "ROUND_HALF_UP", "ROUND_HALF_DOWN", "ROUND_DOWN", "ROUND_UP", "ROUND_FLOOR", "ROUND_CEILING"};
  for (int i = 0; i < 7; ++i) if (s.s() == names[i]) return (Rnd)i;
  stop("this rounding mode is not supported by the experiment", L);
}
// Divide a nonnegative coefficient by 10**k and round.
inline Int drop(Int c, int64_t k, bool neg, Rnd r, int L) {
  if (k > digits_(c) + 1) k = digits_(c) + 1;
  Int p = p10(k, L), q = floordiv(c, p, L), m = mod(c, p, L);
  if (m.v == 0) return q;
  int h = cmp(mul(m, Int(2)), p);
  bool up = r == R_EVEN ? h > 0 || (h == 0 && mod(q, Int(2), L).v) : r == R_UP ? h >= 0 : r == R_DOWN5 ? h > 0 : r == R_AWAY ? true : r == R_FLOOR ? neg : r == R_CEIL ? !neg : false;
  return up ? add(q, Int(1)) : q;
}
inline int64_t PREC = 28;  // the decimal context
inline Rnd CTXR = R_EVEN;
// Infinity and NaN have a coefficient of zero and an exponent of their own.
constexpr int64_t INF_E = int64_t(1) << 60, NAN_E = INF_E + 1;
inline void fin(const Dec &a, int L) { if (UNLIKELY(a.e >= INF_E)) stop("arithmetic with an infinite or NaN decimal is not supported by the experiment", L); }
struct Keep { int64_t p = PREC; Rnd r = CTXR; Keep(int64_t n) { PREC = n; CTXR = R_EVEN; } ~Keep() { PREC = p; CTXR = r; } };
inline Dec d_abs_(Dec a) { a.neg = false; return a; }
inline Dec fix(Dec x, int L) {
  fin(x, L);
  if (x.c.small() && x.c.i() < 1000000000000000000l && PREC >= 18) return x;
  for (int64_t n; (n = digits_(x.c)) > PREC;) { x.c = drop(x.c, n - PREC, x.neg, CTXR, L); x.e += n - PREC; }
  return x;
}
inline Dec dec_(const Dec &a) { return a; }
inline Dec dec_(Int a) { bool n = cmp(a, Int(0)) < 0; return {n ? neg(a) : a, 0, n}; }
inline Dec dec_(bool a) { return dec_(num(a)); }
inline Int sgnd(const Dec &a) { return a.neg ? neg(a.c) : a.c; }
inline Dec d_neg(Dec a, int L) { if (a.e >= INF_E) { a.neg = !a.neg; return a; } a = fix(a, L); a.neg = a.c.v ? !a.neg : false; return a; }
inline Dec d_abs(Dec a, int L) { if (a.e >= INF_E) return d_abs_(a); a = fix(a, L); a.neg = false; return a; }
inline Dec d_add(const Dec &a, const Dec &b, int L) {
  fin(a, L); fin(b, L);
  int64_t e = std::min(a.e, b.e);
  Int x = sgnd(a), y = sgnd(b);
  if (a.e != e) x = mul(x, p10(a.e - e, L)); if (b.e != e) y = mul(y, p10(b.e - e, L));
  Int s = add(x, y);
  Dec r = dec_(s); r.e = e;
  if (!s.v) r.neg = a.neg && b.neg;
  return fix(r, L);
}
inline Dec d_sub(const Dec &a, Dec b, int L) { b.neg = !b.neg; return d_add(a, b, L); }
inline Dec d_mul(const Dec &a, const Dec &b, int L) { fin(a, L); fin(b, L); return fix({mul(a.c, b.c), a.e + b.e, a.neg != b.neg}, L); }
inline Dec d_div(const Dec &a, const Dec &b, int L) {
  fin(a, L); fin(b, L);
  if (!b.c.v) { if (a.c.v) fail(E_DivZero, "[<class 'decimal.DivisionByZero'>]", L); fail(E_InvalidOp, "[<class 'decimal.DivisionUndefined'>]", L); }
  bool n = a.neg != b.neg; int64_t ideal = a.e - b.e;
  if (!a.c.v) return {Int(0), ideal, n};
  int64_t sh = digits_(b.c) - digits_(a.c) + PREC + 1, e = ideal - sh;
  Int x = sh > 0 ? mul(a.c, p10(sh, L)) : a.c, y = sh < 0 ? mul(b.c, p10(-sh, L)) : b.c, q = floordiv(x, y, L);
  if (mod(x, y, L).v) { if (!mod(q, Int(5), L).v) q = add(q, Int(1)); }
  else while (e < ideal && !mod(q, Int(10), L).v) { q = floordiv(q, Int(10), L); ++e; }
  return fix({q, e, n}, L);
}
inline int cmp_dec(const Dec &a, const Dec &b);
inline Dec d_sqrt(const Dec &a, int L) {
  fin(a, L);
  if (!a.c.v) return {Int(0), a.e >> 1, a.neg};
  if (a.neg) fail(E_InvalidOp, "[<class 'decimal.InvalidOperation'>]", L);
  int64_t e = a.e >> 1, n = digits_(a.c), l = a.e & 1 ? (n >> 1) + 1 : (n + 1) >> 1, sh = PREC + 1 - l;
  Int c = a.e & 1 ? mul(a.c, Int(10)) : a.c;
  bool exact = true;
  if (sh >= 0) c = mul(c, p10(2 * sh, L)); else { Int p = p10(-2 * sh, L); exact = !mod(c, p, L).v; c = floordiv(c, p, L); }
  e -= sh;
  Int r = isqrt_(c, L);
  if (exact && !cmp(mul(r, r), c)) { r = sh >= 0 ? floordiv(r, p10(sh, L), L) : mul(r, p10(-sh, L)); e += sh; }
  else if (!mod(r, Int(5), L).v) r = add(r, Int(1));
  Rnd keep = CTXR; CTXR = R_EVEN; Dec x = fix({r, e, false}, L); CTXR = keep; return x;
}
template <bool REM> Dec d_quot(const Dec &a, const Dec &b, int L) {
  fin(a, L); fin(b, L);
  if (!b.c.v) {
    if (!a.c.v) fail(E_InvalidOp, "[<class 'decimal.DivisionUndefined'>]", L);
    if (REM) fail(E_InvalidOp, "[<class 'decimal.InvalidOperation'>]", L);
    fail(E_DivZero, "[<class 'decimal.DivisionByZero'>]", L);
  }
  int64_t e = std::min(a.e, b.e);
  Int x = mul(a.c, p10(a.e - e, L)), y = mul(b.c, p10(b.e - e, L)), q = floordiv(x, y, L);
  if (digits_(q) > PREC) fail(E_InvalidOp, "[<class 'decimal.DivisionImpossible'>]", L);
  if (REM) return fix({mod(x, y, L), e, a.neg}, L);
  return {q, 0, a.neg != b.neg};
}
inline Dec d_fdiv(const Dec &a, const Dec &b, int L) { return d_quot<false>(a, b, L); }
inline Dec d_mod(const Dec &a, const Dec &b, int L) { return d_quot<true>(a, b, L); }
inline Dec rescale(Dec x, int64_t e, Rnd r, int L) {
  fin(x, L); if (e >= INF_E) stop("arithmetic with an infinite or NaN decimal is not supported by the experiment", L);
  if (x.e >= e) x.c = mul(x.c, p10(x.e - e, L)); else x.c = drop(x.c, e - x.e, x.neg, r, L);
  x.e = e; return x;
}
inline Rnd rnd_(Rnd r, int) { return r; }
inline Str rnd_name() { const char *n[] = {"ROUND_HALF_EVEN", "ROUND_HALF_UP", "ROUND_HALF_DOWN", "ROUND_DOWN", "ROUND_UP", "ROUND_FLOOR", "ROUND_CEILING"}; return mkstr(n[CTXR], strlen(n[CTXR])); }
inline None set_rnd(const Str &r, int L) { CTXR = rnd_(r, L); return {}; }
inline None set_prec(Int n, int L) { if (cmp(n, Int(1)) < 0 || cmp(n, Int(999999)) > 0) fail(E_Value, "valid range for prec is [1, MAX_PREC]", L); PREC = n.i(); return {}; }
template <class R> Dec quantize_(const Dec &x, const Dec &q, const R &r, int L) {
  if (x.c.v && x.e - q.e > PREC) fail(E_InvalidOp, "[<class 'decimal.InvalidOperation'>]", L);
  Dec y = rescale(x, q.e, rnd_(r, L), L);
  if (digits_(y.c) > PREC) fail(E_InvalidOp, "[<class 'decimal.InvalidOperation'>]", L);
  return y;
}
template <class R> Dec to_integral(const Dec &x, const R &r, int L) { fin(x, L); return x.e >= 0 ? x : rescale(x, 0, rnd_(r, L), L); }
inline Dec normalize_(Dec x, int L) {
  x = fix(x, L); if (!x.c.v) { x.e = 0; return x; }
  while (!mod(x.c, Int(10), L).v) { x.c = floordiv(x.c, Int(10), L); ++x.e; }
  return x;
}
inline Int int_(const Dec &x, int L) { return sgnd(rescale(x, 0, R_TRUNC, L)); }
inline Int round_(const Dec &x, int L) { return sgnd(rescale(x, 0, R_EVEN, L)); }
inline Dec round_(const Dec &x, Int n, int L) { return quantize_(x, {Int(1), -n.i(), false}, CTXR, L); }
inline mpq_class toq(const Dec &x) {
  fin(x, 0);
  mpq_class q(sgnd(x).z()); mpz_class p; mpz_ui_pow_ui(p.get_mpz_t(), 10, std::abs(x.e));
  if (x.e >= 0) q *= p; else { q = mpq_class(sgnd(x).z(), p); q.canonicalize(); }
  return q;
}
inline void put_dec(std::string &o, const Dec &x) {
  if (x.neg) o += '-';
  if (x.e >= INF_E) { o += x.e == INF_E ? "Infinity" : "NaN"; return; }
  std::string s; put_int(s, x.c);
  int64_t left = x.e + (int64_t)s.size(), dot = x.e <= 0 && left > -6 ? left : 1;
  if (dot <= 0) { o += "0."; o.append(-dot, '0'); o += s; }
  else if (dot >= (int64_t)s.size()) { o += s; o.append(dot - s.size(), '0'); }
  else { o.append(s, 0, dot); o += '.'; o.append(s, dot); }
  if (left != dot) { o += "E"; if (left > dot) o += '+'; o += std::to_string(left - dot); }
}
// Digits from any script become ASCII, as int(), Decimal() and Fraction() accept them.
inline std::string plain_digits(const Str &s) {
  if (s.ascii()) return s.s();
  std::string o; for (size_t i = 0; i < s.n;) { size_t j = i; int d; uint32_t u = u8get(s.p, i); if (in_ranges(uni_space, u)) o += ' '; else if (u >= 128 && in_uni_decimal(u, d)) o += (char)('0' + d); else o.append(s.p + j, i - j); }
  return o;
}
inline std::string trim(const std::string &s) { size_t a = 0, b = s.size(); while (a < b && sp(s[a])) ++a; while (b > a && sp(s[b - 1])) --b; return s.substr(a, b - a); }
inline bool dig(char c) { return c >= '0' && c <= '9'; }
inline Dec dec_(const Str &t, int L) {
  std::string s; for (char c : trim(plain_digits(t))) if (c != '_') s += c;
  size_t i = 0; Dec r; std::string d; int64_t frac = 0, ex = 0; bool any = false;
  if (i < s.size() && (s[i] == '+' || s[i] == '-')) r.neg = s[i++] == '-';
  for (; i < s.size() && dig(s[i]); ++i) { d += s[i]; any = true; }
  if (i < s.size() && s[i] == '.') for (++i; i < s.size() && dig(s[i]); ++i) { d += s[i]; ++frac; any = true; }
  if (any && i < s.size() && (s[i] == 'e' || s[i] == 'E')) {
    size_t j = i + 1; bool n = j < s.size() && s[j] == '-'; if (j < s.size() && (s[j] == '+' || s[j] == '-')) ++j;
    if (j < s.size() && dig(s[j]) && s.size() - j < 10) { for (ex = 0; j < s.size() && dig(s[j]); ++j) ex = ex * 10 + s[j] - '0'; if (n) ex = -ex; i = j; }
  }
  if (!any || i != s.size()) {
    std::string w; for (char c : s) if (isalpha(c)) w += tolower(c);
    std::string low = s.substr(s.size() && (s[0] == '+' || s[0] == '-')); for (char &c : low) c = tolower(c);
    if (low == "inf" || low == "infinity" || low == "nan") return {Int(0), low == "nan" ? NAN_E : INF_E, s[0] == '-'};
    if (w == "nan" || w == "snan") stop("this kind of NaN is not supported by the experiment", L);
    fail(E_InvalidOp, "[<class 'decimal.ConversionSyntax'>]", L);
  }
  r.c = d.size() < 18 ? Int(std::stoll(d)) : norm(mpz_class(d, 10)); r.e = ex - frac; return r;
}
inline Dec dec_(Int a, int) { return dec_(a); }
inline Dec dec_(bool a, int) { return dec_(a); }
inline Dec dec_(const Dec &a, int) { return a; }
inline Dec dec_(double a, int L) {
  if (!std::isfinite(a)) return {Int(0), std::isnan(a) ? NAN_E : INF_E, std::signbit(a)};
  mpq_class q(a); int64_t k = mpz_sizeinbase(q.get_den_mpz_t(), 2) - 1; mpz_class p; mpz_ui_pow_ui(p.get_mpz_t(), 5, k);
  return {norm(abs(q.get_num()) * p), -k, std::signbit(a)};
}

inline Int gcd_fast(Int a, Int b) {
  if (!a.small() || !b.small()) return gcd_(a, b);
  int64_t x = std::abs(a.i()), y = std::abs(b.i()); while (y) { int64_t t = x % y; x = y; y = t; } return Int(x);
}
inline Frac mkfrac(Int n, Int d) {
  if (cmp(d, Int(0)) < 0) { n = neg(n); d = neg(d); }
  Int g = gcd_fast(n, d); if (cmp(g, Int(1)) != 0) { n = floordiv(n, g, 0); d = floordiv(d, g, 0); }
  return {n, d};
}
[[noreturn]] COLD inline void frac_zero(Int n, int L) { std::string o = "Fraction("; put_int(o, n); fail(E_ZeroDiv, mkstr(o + ", 0)"), L); }
inline Frac frac_(const Frac &a) { return a; }
inline Frac frac_(Int a) { return {a, Int(1)}; }
inline Frac frac_(bool a) { return {num(a), Int(1)}; }
inline mpq_class toq(const Frac &x) { return mpq_class(x.n.z(), x.d.z()); }
inline Frac fromq(const mpq_class &q) { return {norm(q.get_num()), norm(q.get_den())}; }
inline Frac f_add(const Frac &a, const Frac &b, int) { return cmp(a.d, b.d) == 0 ? mkfrac(add(a.n, b.n), a.d) : mkfrac(add(mul(a.n, b.d), mul(b.n, a.d)), mul(a.d, b.d)); }
inline Frac f_neg(const Frac &a) { return {neg(a.n), a.d}; }
inline Frac f_sub(const Frac &a, const Frac &b, int L) { return f_add(a, f_neg(b), L); }
inline Frac f_mul(const Frac &a, const Frac &b, int) { return mkfrac(mul(a.n, b.n), mul(a.d, b.d)); }
inline Frac f_div(const Frac &a, const Frac &b, int L) { if (!b.n.v) frac_zero(b.d, L); return mkfrac(mul(a.n, b.d), mul(a.d, b.n)); }
inline Int f_fdiv(const Frac &a, const Frac &b, int L) { return floordiv(mul(a.n, b.d), mul(a.d, b.n), L); }
inline Frac f_mod(const Frac &a, const Frac &b, int L) { return mkfrac(mod(mul(a.n, b.d), mul(b.n, a.d), L), mul(a.d, b.d)); }
inline Int int_(const Frac &x, int L) { return cmp(x.n, Int(0)) < 0 ? neg(floordiv(neg(x.n), x.d, L)) : floordiv(x.n, x.d, L); }
inline Int half_even(const mpq_class &q) {
  mpz_class n = q.get_num() * 2 + q.get_den(), d = q.get_den() * 2, f, r; mpz_fdiv_qr(f.get_mpz_t(), r.get_mpz_t(), n.get_mpz_t(), d.get_mpz_t());
  if (r == 0 && mpz_odd_p(f.get_mpz_t())) f -= 1; return norm(f);
}
inline Int round_(const Frac &x, int) { return half_even(toq(x)); }
inline Frac round_(const Frac &x, Int n, int L) { mpq_class p(p10(std::abs(n.i()), L).z()), q = toq(x); if (n.v < 0) return fromq(half_even(q / p).z() * p); return fromq(half_even(q * p).z() / p); }
inline Frac frac_(const Str &t, int L) {
  std::string s = trim(plain_digits(t)), a, b, f; size_t i = 0; bool ng = false; int64_t ex = 0;
  auto bad = [&]() { fail(E_Value, cat(S_("Invalid literal for Fraction: "), repr_(t)), L); };
  auto run = [&](std::string &o) { size_t k = i; while (i < s.size() && (dig(s[i]) || (s[i] == '_' && i > k && i + 1 < s.size() && dig(s[i - 1]) && dig(s[i + 1])))) { if (s[i] != '_') o += s[i]; ++i; } return i > k; };
  if (i < s.size() && (s[i] == '+' || s[i] == '-')) ng = s[i++] == '-';
  bool whole = run(a); Int n, d(1);
  if (whole && i < s.size() && s[i] == '/') { ++i; if (!run(b)) bad(); d = norm(mpz_class(b, 10)); }
  else {
    if (i < s.size() && s[i] == '.') { ++i; if (!run(f) && !whole) bad(); } else if (!whole) bad();
    if (i < s.size() && (s[i] == 'e' || s[i] == 'E')) { ++i; bool m = false; std::string x; if (i < s.size() && (s[i] == '+' || s[i] == '-')) m = s[i++] == '-'; if (!run(x) || x.size() > 9) bad(); ex = std::stoll(x); if (m) ex = -ex; }
  }
  if (i != s.size()) bad();
  a += f; ex -= f.size(); n = a.size() < 18 ? Int(a.empty() ? 0 : std::stoll(a)) : norm(mpz_class(a, 10)); if (ng) n = neg(n);
  if (ex > 0) n = mul(n, p10(ex, L)); else if (ex < 0) d = p10(-ex, L);
  if (!d.v) frac_zero(n, L);
  return mkfrac(n, d);
}
inline Frac frac_(Int a, int) { return frac_(a); }
inline Frac frac_(bool a, int) { return frac_(a); }
inline Frac frac_(const Frac &a, int) { return a; }
inline Frac frac_(const Dec &a, int) { return fromq(toq(a)); }
inline Frac frac_(double a, int L) { if (std::isnan(a)) fail(E_Value, "cannot convert NaN to integer ratio", L); if (std::isinf(a)) fail(E_Overflow, "cannot convert Infinity to integer ratio", L); return fromq(mpq_class(a)); }
template <class A, class B> Frac frac2_(const A &a, const B &b, int L) {
  Frac x = frac_(a), y = frac_(b); if (!y.n.v) frac_zero(x.n, L); return f_div(x, y, L);
}
inline void put_frac(std::string &o, const Frac &x) { put_int(o, x.n); if (cmp(x.d, Int(1)) != 0) { o += '/'; put_int(o, x.d); } }

// Nearest double to a rational, ties to even.
inline double q2d(const mpq_class &q, int L) {
  if (sgn(q) == 0) return 0;
  mpz_class n = abs(q.get_num()), d = q.get_den(); long e = (long)mpz_sizeinbase(n.get_mpz_t(), 2) - (long)mpz_sizeinbase(d.get_mpz_t(), 2);
  long sh = std::min(1074L, 54 - e); // 54 or 55 quotient bits, fewer for subnormal results
  if (sh > 0) n <<= sh; else d <<= -sh;
  mpz_class k, r; mpz_fdiv_qr(k.get_mpz_t(), r.get_mpz_t(), n.get_mpz_t(), d.get_mpz_t());
  long bits = mpz_sizeinbase(k.get_mpz_t(), 2), cut = std::max(bits - 53, 0L);
  if (cut) { mpz_class low = k & ((mpz_class(1) << cut) - 1), half = mpz_class(1) << (cut - 1); k >>= cut; if (low > half || (low == half && (r != 0 || mpz_odd_p(k.get_mpz_t())))) k += 1; }
  else { mpz_class t = r * 2; if (t > d || (t == d && mpz_odd_p(k.get_mpz_t()))) k += 1; }
  double x = std::ldexp(k.get_d(), cut - sh); if (std::isinf(x)) fail(E_Overflow, "int too large to convert to float", L);
  return sgn(q) < 0 ? -x : x;
}
inline double dbl(const Dec &x) { std::string s; put_dec(s, x); return strtod(s.c_str(), nullptr); }
inline double dbl(const Frac &x) { constexpr int64_t M = 1L << 53; if (x.n.small() && x.d.small() && std::abs(x.n.i()) <= M && x.d.i() <= M) return (double)x.n.i() / (double)x.d.i(); return q2d(toq(x), 0); }
inline double float_(const Dec &x, int) { return dbl(x); }
inline double float_(const Frac &x, int) { return dbl(x); }

inline mpq_class toq(Int a) { return mpq_class(a.z()); }
inline mpq_class toq(bool a) { return mpq_class((int)a); }
inline mpq_class toq(double a) { return mpq_class(a); }
inline int cmp_dec(const Dec &a, const Dec &b) {
  if (UNLIKELY(a.e >= INF_E || b.e >= INF_E)) {
    if (a.e == NAN_E || b.e == NAN_E) stop("comparing a NaN decimal is not supported by the experiment", 0);
    auto side = [](const Dec &x) { return x.e < INF_E ? 0 : x.neg ? -1 : 1; };
    return (side(a) > side(b)) - (side(a) < side(b));
  }
  Int x = sgnd(a), y = sgnd(b); int s = cmp(x, Int(0)), t = cmp(y, Int(0)); if (s != t) return s < t ? -1 : 1; if (!s) return 0;
  if (a.e == b.e) return cmp(x, y);
  int64_t da = digits_(a.c) + a.e, db = digits_(b.c) + b.e; if (da != db) return da < db ? -s : s;
  return a.e > b.e ? cmp(mul(x, p10(a.e - b.e, 0)), y) : cmp(x, mul(y, p10(b.e - a.e, 0)));
}
// Three-way comparison when at least one side is a Decimal or Fraction; 2 means unordered.
template <class A, class B> int cmpx(const A &a, const B &b) {
  if constexpr (std::is_same_v<A, double>) { if (std::isnan(a)) return 2; if (std::isinf(a)) return a > 0 ? 1 : -1; }
  if constexpr (std::is_same_v<B, double>) { if (std::isnan(b)) return 2; if (std::isinf(b)) return b > 0 ? -1 : 1; }
  if constexpr (std::is_same_v<A, Dec> && std::is_same_v<B, Dec>) return cmp_dec(a, b);
  else if constexpr (std::is_same_v<A, Dec> && std::is_constructible_v<Int, B>) return cmp_dec(a, dec_(num(b)));
  else if constexpr (std::is_same_v<B, Dec> && std::is_constructible_v<Int, A>) return cmp_dec(dec_(num(a)), b);
  else if constexpr (std::is_same_v<A, Frac> && std::is_same_v<B, Frac>) return cmp(a.d, b.d) == 0 ? cmp(a.n, b.n) : cmp(mul(a.n, b.d), mul(b.n, a.d));
  else { int c = ::cmp(toq(a), toq(b)); return (c > 0) - (c < 0); }
}
