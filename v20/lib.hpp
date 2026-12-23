// Dates, times and CSV reading.
#pragma once

inline int64_t days_from(int64_t y, int m, int d) { // proleptic Gregorian ordinal, 0001-01-01 is 1
  y -= m <= 2; int64_t era = y / 400, yoe = y - era * 400, doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1; return era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + doy - 305;
}
struct Ymd { int64_t y; int m, d; };
inline Ymd ymd(int64_t n) {
  n += 305; int64_t era = n / 146097, doe = n - era * 146097, yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365, doy = doe - (365 * yoe + yoe / 4 - yoe / 100), mp = (5 * doy + 2) / 153;
  int m = mp < 10 ? mp + 3 : mp - 9; return {yoe + era * 400 + (m <= 2), m, (int)(doy - (153 * mp + 2) / 5 + 1)};
}
constexpr int64_t MAXDAY = 3652059, DAYUS = 86400000000L;
inline Date date_(Int Y, Int M, Int D, int L) {
  if (!Y.small() || !M.small() || !D.small()) fail(E_Overflow, "Python int too large to convert to C int", L);
  int64_t y = Y.i(), m = M.i(), d = D.i();
  if (y < 1 || y > 9999) fail(E_Value, concat(S_("year "), Y, S_(" is out of range")), L);
  if (m < 1 || m > 12) fail(E_Value, "month must be in 1..12", L);
  static const int len[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}; bool leap = y % 4 == 0 && (y % 100 || y % 400 == 0);
  if (d < 1 || d > len[m - 1] + (m == 2 && leap)) fail(E_Value, "day is out of range for month", L);
  return {days_from(y, m, d)};
}
inline Dtm dtm_(Int Y, Int M, Int D, Int h, Int m, Int s, Int u, int L) {
  Date d = date_(Y, M, D, L);
  auto in = [&](Int x, int64_t top, const char *msg) { if (!x.small() || x.i() < 0 || x.i() > top) fail(E_Value, msg, L); return x.i(); };
  int64_t H = in(h, 23, "hour must be in 0..23"), N = in(m, 59, "minute must be in 0..59"), S = in(s, 59, "second must be in 0..59"), U = in(u, 999999, "microsecond must be in 0..999999");
  return {d.d, ((H * 60 + N) * 60 + S) * 1000000 + U};
}
inline Delta delta_z(const mpz_class &us, int L) {
  mpz_class d, r; mpz_fdiv_qr_ui(d.get_mpz_t(), r.get_mpz_t(), us.get_mpz_t(), DAYUS);
  if (!d.fits_sint_p()) fail(E_Overflow, "Python int too large to convert to C int", L);
  if (abs(d) > 999999999) fail(E_Overflow, mkstr("days=" + d.get_str() + "; must have magnitude <= 999999999"), L);
  return {d.get_si(), r.get_si()};
}
inline mpz_class usz(const Delta &a) { return mpz_class(a.d) * DAYUS + a.us; }
inline Delta delta_(Int d, Int s, Int us, Int ms, Int m, Int h, Int w, int L) {
  return delta_z((((d.z() + w.z() * 7) * 24 + h.z()) * 60 + m.z()) * 60000000 + s.z() * 1000000 + ms.z() * 1000 + us.z(), L);
}
inline Date date_at(int64_t n, int L) { if (n < 1 || n > MAXDAY) fail(E_Overflow, "date value out of range", L); return {n}; }
inline Date t_add(const Date &a, const Delta &b, int L) { return date_at(a.d + b.d, L); }
inline Dtm t_add(const Dtm &a, const Delta &b, int L) { int64_t u = a.us + b.us; return {date_at(a.d + b.d + u / DAYUS, L).d, u % DAYUS}; }
inline Delta t_add(const Delta &a, const Delta &b, int L) { return delta_z(usz(a) + usz(b), L); }
template <class T> T t_add(const Delta &a, const T &b, int L) requires(!std::is_same_v<T, Delta>) { return t_add(b, a, L); }
inline Delta neg(const Delta &a) { return delta_z(-usz(a), 0); }
inline Delta abs_(const Delta &a) { return a.d < 0 ? neg(a) : a; }
inline Delta num(const Delta &a) { return a; }
inline Date t_sub(const Date &a, const Delta &b, int L) { return date_at(a.d - b.d, L); }
inline Dtm t_sub(const Dtm &a, const Delta &b, int L) { return t_add(a, neg(b), L); }
inline Delta t_sub(const Delta &a, const Delta &b, int L) { return delta_z(usz(a) - usz(b), L); }
inline Delta t_sub(const Date &a, const Date &b, int) { return {a.d - b.d, 0}; }
inline Delta t_sub(const Dtm &a, const Dtm &b, int L) { return delta_z(mpz_class(a.d - b.d) * DAYUS + (a.us - b.us), L); }
inline Delta t_mul(const Delta &a, Int b, int L) { return delta_z(usz(a) * b.z(), L); }
inline Delta t_mul(Int a, const Delta &b, int L) { return t_mul(b, a, L); }
inline Delta t_fdiv(const Delta &a, Int b, int L) { return delta_z(floordiv(norm(usz(a)), b, L).z(), L); }
inline Int t_fdiv(const Delta &a, const Delta &b, int L) { return floordiv(norm(usz(a)), norm(usz(b)), L); }
inline Delta t_mod(const Delta &a, const Delta &b, int L) { return delta_z(mod(norm(usz(a)), norm(usz(b)), L).z(), L); }
inline double t_div(const Delta &a, const Delta &b, int L) { return truediv(norm(usz(a)), norm(usz(b)), L); }
inline Delta t_div(const Delta &a, Int b, int L) { if (!b.v) fail(E_ZeroDiv, "integer division or modulo by zero", L); mpq_class q(usz(a), b.z()); q.canonicalize(); return delta_z(half_even(q).z(), L); }
template <class X> Delta sum_delta(X &&x, Delta t, int L) { auto c = cur(x, L); while (c.next()) t = t_add(t, c.get(), L); return t; }
inline double total_seconds(const Delta &a) { return truediv(norm(usz(a)), Int(1000000), 0); }
inline Int weekday_(int64_t d) { return Int((d + 6) % 7); }

static const char *const MONTHS[] = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"};
static const char *const DAYS[] = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"};
template <class T> int64_t us_of(const T &x) { if constexpr (std::is_same_v<T, Dtm>) return x.us; else return 0; }
template <class T> Str strftime_(const T &x, const Str &f, int L) {
  std::string o; Ymd c = ymd(x.d); int64_t s = us_of(x) / 1000000; char b[40];
  auto n = [&](const char *p, int64_t v) { snprintf(b, 40, p, (long)v); o += b; };
  for (size_t i = 0; i < f.n; ++i) {
    if (f.p[i] != '%' || i + 1 == f.n) { o += f.p[i]; continue; }
    switch (f.p[++i]) {
      case 'Y': n("%ld", c.y); break; case 'm': n("%02ld", c.m); break; case 'd': n("%02ld", c.d); break; case 'y': n("%02ld", c.y % 100); break;
      case 'H': n("%02ld", s / 3600); break; case 'I': n("%02ld", (s / 3600 + 11) % 12 + 1); break; case 'M': n("%02ld", s / 60 % 60); break; case 'S': n("%02ld", s % 60); break; case 'f': n("%06ld", us_of(x) % 1000000); break; case 'p': o += s < 43200 ? "AM" : "PM"; break;
      case 'A': o += DAYS[(x.d + 6) % 7]; break; case 'a': o.append(DAYS[(x.d + 6) % 7], 3); break; case 'B': o += MONTHS[c.m - 1]; break; case 'b': o.append(MONTHS[c.m - 1], 3); break;
      case 'j': n("%03ld", x.d - days_from(c.y, 1, 1) + 1); break; case 'F': n("%ld", c.y); n("-%02ld", c.m); n("-%02ld", c.d); break; case 'T': n("%02ld", s / 3600); n(":%02ld", s / 60 % 60); n(":%02ld", s % 60); break; case '%': o += '%'; break;
      default: fail(E_Value, "this strftime code is not supported by the experiment", L);
    }
  }
  return mkstr(o);
}
template <class T> void put_time(std::string &o, const T &x, char sep) {
  char b[60];
  if constexpr (std::is_same_v<T, Delta>) {
    if (x.d) { put_int(o, Int(x.d)); o += x.d == 1 || x.d == -1 ? " day, " : " days, "; } int64_t s = x.us / 1000000, u = x.us % 1000000;
    snprintf(b, 60, "%ld:%02ld:%02ld", (long)(s / 3600), (long)(s / 60 % 60), (long)(s % 60)); o += b; if (u) { snprintf(b, 60, ".%06ld", (long)u); o += b; }
  } else {
    Ymd c = ymd(x.d); snprintf(b, 60, "%04ld-%02d-%02d", (long)c.y, c.m, c.d); o += b;
    if constexpr (std::is_same_v<T, Dtm>) { int64_t s = x.us / 1000000, u = x.us % 1000000; snprintf(b, 60, "%c%02ld:%02ld:%02ld", sep, (long)(s / 3600), (long)(s / 60 % 60), (long)(s % 60)); o += b; if (u) { snprintf(b, 60, ".%06ld", (long)u); o += b; } }
  }
}
template <class T> void repr_time(std::string &o, const T &x) {
  auto list = [&](std::initializer_list<int64_t> v) { bool f = true; for (int64_t n : v) { if (!f) o += ", "; f = false; put_int(o, Int(n)); } };
  if constexpr (std::is_same_v<T, Delta>) {
    o += "datetime.timedelta("; int64_t s = x.us / 1000000, u = x.us % 1000000; std::string p; auto add1 = [&](const char *n, int64_t v) { if (!v) return; if (!p.empty()) p += ", "; p += n; put_int(p, Int(v)); };
    add1("days=", x.d); add1("seconds=", s); add1("microseconds=", u); o += p.empty() ? "0" : p; o += ')';
  } else {
    Ymd c = ymd(x.d); if constexpr (std::is_same_v<T, Date>) { o += "datetime.date("; list({c.y, c.m, c.d}); }
    else { int64_t s = x.us / 1000000, u = x.us % 1000000; o += "datetime.datetime("; if (u) list({c.y, c.m, c.d, s / 3600, s / 60 % 60, s % 60, u}); else if (s % 60) list({c.y, c.m, c.d, s / 3600, s / 60 % 60, s % 60}); else list({c.y, c.m, c.d, s / 3600, s / 60 % 60}); }
    o += ')';
  }
}
template <class T> Str isoformat_(const T &x) { std::string o; put_time(o, x, 'T'); return mkstr(o); }
[[noreturn]] COLD inline void iso_fail(const Str &s, int L) { fail(E_Value, cat(S_("Invalid isoformat string: "), repr_(s)), L); }
inline bool take(const Str &s, size_t &i, int n, int64_t &v) { v = 0; if (i + n > s.n) return false; for (int k = 0; k < n; ++k, ++i) { if (!dig(s.p[i])) return false; v = v * 10 + s.p[i] - '0'; } return true; }
inline Date iso_date(const Str &s, size_t &i, int L) {
  int64_t y, m, d; if (!take(s, i, 4, y)) iso_fail(s, L); bool sep = i < s.n && s.p[i] == '-'; i += sep;
  if (i < s.n && s.p[i] == 'W') {
    ++i; int64_t w, k = 1; if (!take(s, i, 2, w)) iso_fail(s, L); if (i < s.n) { if (sep && s.p[i++] != '-') iso_fail(s, L); if (!take(s, i, 1, k)) iso_fail(s, L); }
    if (y < 1) iso_fail(s, L);
    int64_t j = days_from(y, 1, 1), wd = (j + 6) % 7, start = wd <= 3 ? j - wd : j + 7 - wd; bool longy = wd == 3 || (wd == 2 && y % 4 == 0 && (y % 100 || y % 400 == 0));
    if (w < 1 || w > 52 + longy || k < 1 || k > 7) iso_fail(s, L);
    int64_t n = start + (w - 1) * 7 + k - 1; if (n > MAXDAY) fail(E_Value, "year 10000 is out of range", L); return date_at(n, L);
  }
  if (!take(s, i, 2, m) || (sep && (i >= s.n || s.p[i++] != '-')) || !take(s, i, 2, d)) iso_fail(s, L);
  return date_(Int(y), Int(m), Int(d), L);
}
inline Date date_iso(const Str &s, int L) { if (s.n != 7 && s.n != 8 && s.n != 10) iso_fail(s, L); size_t i = 0; Date d = iso_date(s, i, L); if (i != s.n) iso_fail(s, L); return d; }
inline Date from_ordinal(Int n, int L) { if (cmp(n, Int(1)) < 0) fail(E_Value, "ordinal must be >= 1", L); if (cmp(n, Int(MAXDAY)) > 0) fail(E_Value, "year is out of range", L); return {n.i()}; }

// strptime for the numeric and month-name codes.
struct Tm { int64_t y = 1900, m = 1, d = 1, H = 0, M = 0, S = 0, f = 0; };
inline bool scan(const Str &s, size_t i, const Str &f, size_t j, Tm t, Tm &out, size_t &end) {
  while (j < f.n) {
    if (sp(f.p[j])) { while (j < f.n && sp(f.p[j])) ++j; size_t k = i; while (k < s.n && sp(s.p[k])) ++k; if (k == i) return false; i = k; continue; }
    if (f.p[j] != '%') { if (i >= s.n || tolower((unsigned char)s.p[i]) != tolower((unsigned char)f.p[j])) return false; ++i; ++j; continue; }
    char c = f.p[j + 1]; j += 2;
    if (c == '%') { if (i >= s.n || s.p[i++] != '%') return false; continue; }
    if (c == 'b' || c == 'B') {
      for (int k = 0; k < 12; ++k) { size_t n = c == 'b' ? 3 : strlen(MONTHS[k]); if (i + n <= s.n && !strncasecmp(s.p + i, MONTHS[k], n)) { Tm u = t; u.m = k + 1; if (scan(s, i + n, f, j, u, out, end)) return true; } } return false;
    }
    int hi = c == 'Y' ? 4 : c == 'f' ? 6 : 2, lo = c == 'Y' ? 4 : c == 'y' ? 2 : 1;
    int64_t a = c == 'm' || c == 'd' ? 1 : 0, b = c == 'm' ? 12 : c == 'd' ? 31 : c == 'H' ? 23 : c == 'M' ? 59 : c == 'S' ? 61 : 999999;
    for (int n = hi; n >= lo; --n) {
      size_t k = i; int64_t v; if (!take(s, k, n, v) || v < a || v > b) continue; Tm u = t;
      if (c == 'Y') u.y = v; else if (c == 'y') u.y = v < 69 ? 2000 + v : 1900 + v; else if (c == 'm') u.m = v; else if (c == 'd') u.d = v; else if (c == 'H') u.H = v; else if (c == 'M') u.M = v; else if (c == 'S') u.S = v; else { for (int q = n; q < 6; ++q) v *= 10; u.f = v; }
      if (scan(s, k, f, j, u, out, end)) return true;
    }
    return false;
  }
  out = t; end = i; return true;
}
inline Dtm strptime_(const Str &s, const Str &f, int L) {
  Tm t; size_t e = 0;
  if (!scan(s, 0, f, 0, Tm(), t, e)) fail(E_Value, concat(S_("time data "), repr_(s), S_(" does not match format "), repr_(f)), L);
  if (e != s.n) fail(E_Value, cat(S_("unconverted data remains: "), s.sub(e, s.n - e)), L);
  return dtm_(Int(t.y), Int(t.m), Int(t.d), Int(t.H), Int(t.M), Int(t.S), Int(t.f), L);
}

// ---------- csv ----------
struct LinesCur { Str s; bool any; size_t i = 0, e = 0;  // io.StringIO; any: \r also ends a line
  bool next() { i = e; if (i >= s.n) return false; while (e < s.n) { char c = s.p[e++]; if (c == '\n') break; if (any && c == '\r') { if (e < s.n && s.p[e] == '\n') ++e; break; } } return true; }
  Str get() { return s.sub(i, e - i); } };
template <class C> struct CsvCur {
  C c; char delim; int L; Ref<List<Str>> row;
  bool next() {
    enum { START, FIELD, QUOTED, AFTER, CRNL } st = START; bool rec = true; std::string f; row = mk<List<Str>>();
    auto save = [&] { row->v.push_back(mkstr(f)); f.clear(); };
    while (true) {
      if (!c.next()) { if (rec) return false; if (st == QUOTED || !f.empty()) { save(); return true; } return false; }
      Str s = c.get(); bool done = false;
      for (size_t i = 0; i <= s.n; ++i) {
        bool eol = i == s.n; char x = eol ? '\n' : s.p[i]; bool nl = eol || x == '\n' || x == '\r';
        if (rec) { if (eol) { done = true; break; } if (nl) { st = CRNL; rec = false; continue; } rec = false; st = START; }
        if (st == CRNL) { if (eol) { done = true; break; } if (nl) continue; fail(E_Csv, "new-line character seen in unquoted field - do you need to open the file with newline=''?", L); }
        if (st == QUOTED) { if (eol) break; if (x == '"') st = AFTER; else f += x; continue; }
        if (st == AFTER && x == '"' && !eol) { f += x; st = QUOTED; continue; }
        if (st == START && x == '"' && !eol) { st = QUOTED; continue; }
        if (nl) { save(); if (eol) { done = true; break; } st = CRNL; } else if (x == delim) { save(); st = START; } else { f += x; st = FIELD; }
      }
      if (done) return true;
    }
  }
  Ref<List<Str>> &get() { return row; }
};
template <class C> CsvCur<C> csv_(C c, char d, int L) { return {std::move(c), d, L, {}}; }
template <class V, class C> struct CsvDict {
  CsvCur<C> c; bool fixed; Ref<List<Str>> names; bool on = false;  // fixed: the program can't see extra fields
  Ref<Dict<Str, V>> d;
  bool next() {
    if (!on) { on = true; if (!c.next()) return false; names = c.row; }
    do if (!c.next()) return false; while (c.row->v.empty());
    d = mk<Dict<Str, V>>(); auto &n = names->v; auto &r = c.row->v; if (!fixed && r.size() > n.size()) fail(E_Runtime, "a CSV row with more fields than the header is not supported by the experiment", c.L);
    for (size_t i = 0; i < n.size(); ++i) if (i < r.size()) d->set(n[i], co<V>(r[i])); else if (!d->has(n[i])) d->set(n[i], co<V>(None())); else d->set(n[i], co<V>(None())); return true;
  }
  Ref<Dict<Str, V>> &get() { return d; }
};
template <class V, class C> CsvDict<V, C> csv_dict(C c, char d, int L, bool fixed) { return {csv_(std::move(c), d, L), fixed, {}, false, {}}; }

template <class K, class V> None move_to_end(const Ref<Dict<K, V>> &x, const K &k, int L) { int64_t i = x->find(k); if (i < 0) key_fail(k, L); K q = x->e[i].k; V v = std::move(x->e[i].v); uint64_t h = x->e[i].h; x->drop(i); x->insert(q, h, std::move(v)); return {}; }
template <class K, class V> std::tuple<K, V> pop_first(const Ref<Dict<K, V>> &x, int L) { if (!x->live) fail(E_Key, "'dictionary is empty'", L); size_t i = x->first; while (!x->e[i].on) ++i; std::tuple<K, V> r(x->e[i].k, x->e[i].v); x->drop(i); return r; }
