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
// timedelta(...) with fractions, rounded in the same steps as CPython.
template <class A, class B, class C, class D_, class E_, class F_, class G> Delta delta_parts(const A &d, const B &s, const C &us, const D_ &ms, const E_ &m, const F_ &h, const G &w, int L) {
  mpz_class x = 0; double left = 0;
  auto add = [&](auto &&self, const auto &v, int64_t factor) -> void {
    using V = D<decltype(v)>;
    if constexpr (is_un<V>::value) std::visit([&](auto &&y) { self(self, y, factor); }, v.v);
    else if constexpr (std::is_same_v<V, double>) {
      double whole, part = std::modf(v, &whole);
      x += int_(whole, L).z() * factor;
      if (part != 0) { part = std::modf((double)factor * part, &whole); x += int_(whole, L).z(); left += part; }
    } else if constexpr (std::is_same_v<V, Int> || std::is_same_v<V, Bool>) x += num(v).z() * factor;
  };
  add(add, us, 1), add(add, ms, 1000), add(add, s, 1000000), add(add, m, 60000000), add(add, h, 3600000000L), add(add, d, 86400000000L), add(add, w, 604800000000L);
  if (left != 0) {
    double r = std::round(left);
    if (std::fabs(r - left) == 0.5) { int odd = mpz_odd_p(x.get_mpz_t()) ? 1 : 0; r = 2.0 * std::round((left + odd) * 0.5) - odd; }
    x += (int64_t)r;
  }
  return delta_z(x, L);
}
inline Date date_at(int64_t n, int L) { if (n < 1 || n > MAXDAY) fail(E_Overflow, "date value out of range", L); return {n}; }
inline Date t_add(const Date &a, const Delta &b, int L) { return date_at(a.d + b.d, L); }
inline Dtm t_add(const Dtm &a, const Delta &b, int L) { int64_t u = a.us + b.us; return {date_at(a.d + b.d + u / DAYUS, L).d, u % DAYUS, a.z}; }
inline Delta t_add(const Delta &a, const Delta &b, int L) { return delta_z(usz(a) + usz(b), L); }
template <class T> T t_add(const Delta &a, const T &b, int L) requires(!std::is_same_v<T, Delta>) { return t_add(b, a, L); }
inline Delta neg(const Delta &a) { return delta_z(-usz(a), 0); }
inline Delta abs_(const Delta &a) { return a.d < 0 ? neg(a) : a; }
inline Delta num(const Delta &a) { return a; }
inline Date t_sub(const Date &a, const Delta &b, int L) { return date_at(a.d - b.d, L); }
inline Dtm t_sub(const Dtm &a, const Delta &b, int L) { return t_add(a, neg(b), L); }
inline Delta t_sub(const Delta &a, const Delta &b, int L) { return delta_z(usz(a) - usz(b), L); }
inline Delta t_sub(const Date &a, const Date &b, int) { return {a.d - b.d, 0}; }
inline Delta t_sub(const Dtm &a, const Dtm &b, int L) {
  if (!a.z != !b.z) fail(E_Type, "can't subtract offset-naive and offset-aware datetimes", L);
  if (a.z == b.z) return delta_z(mpz_class(a.d - b.d) * DAYUS + (a.us - b.us), L);
  auto x = tkey(a), y = tkey(b); return delta_z(mpz_class(x.first - y.first) * DAYUS + (x.second - y.second), L);
}
inline Delta t_mul(const Delta &a, Int b, int L) { return delta_z(usz(a) * b.z(), L); }
inline Delta t_mul(Int a, const Delta &b, int L) { return t_mul(b, a, L); }
inline Delta t_fdiv(const Delta &a, Int b, int L) { return delta_z(floordiv(norm(usz(a)), b, L).z(), L); }
inline Int t_fdiv(const Delta &a, const Delta &b, int L) { return floordiv(norm(usz(a)), norm(usz(b)), L); }
inline mpq_class ratio_(double b, int L) {
  if (std::isnan(b)) fail(E_Value, "cannot convert NaN to integer ratio", L);
  if (std::isinf(b)) fail(E_Overflow, "cannot convert Infinity to integer ratio", L);
  return mpq_class(b);
}
inline Delta t_mul(const Delta &a, double b, int L) { return delta_z(half_even(ratio_(b, L) * mpq_class(usz(a))).z(), L); }
inline Delta t_mul(double b, const Delta &a, int L) { return t_mul(a, b, L); }
inline Delta t_div(const Delta &a, double b, int L) {
  mpq_class q = ratio_(b, L);
  if (q == 0) fail(E_ZeroDiv, "integer division or modulo by zero", L);
  return delta_z(half_even(mpq_class(usz(a)) / q).z(), L);
}
inline Delta t_mod(const Delta &a, const Delta &b, int L) { return delta_z(mod(norm(usz(a)), norm(usz(b)), L).z(), L); }
inline double t_div(const Delta &a, const Delta &b, int L) { return truediv(norm(usz(a)), norm(usz(b)), L); }
inline Delta t_div(const Delta &a, Int b, int L) { if (!b.v) fail(E_ZeroDiv, "integer division or modulo by zero", L); mpq_class q(usz(a), b.z()); q.canonicalize(); return delta_z(half_even(q).z(), L); }
template <class X> Delta sum_delta(X &&x, Delta t, int L) { auto c = cur(x, L); while (c.next()) t = t_add(t, c.get(), L); return t; }
inline double total_seconds(const Delta &a) { return truediv(norm(usz(a)), Int(1000000), 0); }
inline Int weekday_(int64_t d) { return Int((d + 6) % 7); }

static const char *const MONTHS[] = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"};
static const char *const DAYS[] = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"};
template <class T> int64_t us_of(const T &x) { if constexpr (std::is_same_v<T, Dtm>) return x.us; else return 0; }
// Time zones: +05:30, with seconds and microseconds only where there are any.
inline void put_offset(std::string &o, int64_t off, const char *colon) {
  char b[60]; int64_t a = off < 0 ? -off : off, s = a / 1000000; snprintf(b, 60, "%c%02ld%s%02ld", off < 0 ? '-' : '+', (long)(s / 3600), colon, (long)(s / 60 % 60)); o += b;
  if (a % 60000000) { snprintf(b, 60, "%s%02ld", colon, (long)(s % 60)); o += b; if (a % 1000000) { snprintf(b, 60, ".%06ld", (long)(a % 1000000)); o += b; } }
}
inline std::string zone_name(const Zone &z) { if (z.named) return z.name; std::string o = "UTC"; if (z.off) put_offset(o, z.off, ":"); return o; }
inline Dtm zoned(Dtm x, Int off, bool named, const Str &name) { x.z = zone_(off.i(), named, name.s()); return x; }
inline Dtm unzoned(Dtm x) { x.z = 0; return x; }
inline Dtm in_zone(const Dtm &x, Int off, bool named, const Str &name, int L) {
  if (!x.z) stop("the local time zone is not supported by the experiment", L);
  auto k = tkey(x); int64_t u = k.second + off.i(), d = k.first; if (u < 0) { u += DAYUS; --d; } else if (u >= DAYUS) { u -= DAYUS; ++d; }
  return {date_at(d, L).d, u, zone_(off.i(), named, name.s())};
}
template <class T> Dtm of_stamp(const T &t, int L) {  // seconds since 1970, in UTC
  int64_t s, u = 0;
  if constexpr (std::is_same_v<T, double>) {
    if (std::isnan(t)) fail(E_Value, "Invalid value NaN (not a number)", L);
    if (!(std::fabs(t) < 1e15)) stop("this timestamp is not supported by the experiment", L);
    double w, f = std::modf(t, &w); u = (int64_t)std::nearbyint(f * 1e6); s = (int64_t)w; if (u >= 1000000) { u -= 1000000; ++s; } else if (u < 0) { u += 1000000; --s; }
  } else { Int n = num(t); if (cmp(n, Int(1000000000000000L)) > 0 || cmp(n, Int(-1000000000000000L)) < 0) stop("this timestamp is not supported by the experiment", L); s = n.i(); }
  int64_t d = s / 86400, r = s % 86400; if (r < 0) { r += 86400; --d; } d += 719163;
  if (d < 1 || d > MAXDAY) fail(E_Value, concat(S_("year "), Int(ymd(d % 146097 + 146097).y + (d / 146097 - 1) * 400), S_(" is out of range")), L);
  return {d, r * 1000000 + u, zone_(0, false, "")};
}
template <class T> const Zone *zone_at(const T &x) { if constexpr (std::is_same_v<T, Dtm>) return x.z ? &ZONES[x.z - 1] : nullptr; else return nullptr; }
inline int64_t iso_week(int64_t d, int64_t &year) { int64_t th = d - (d + 6) % 7 + 3; year = ymd(th).y; return (th - days_from(year, 1, 1)) / 7 + 1; }
template <class T> Str strftime_(const T &x, const Str &f, int L) {
  std::string o; Ymd c = ymd(x.d); int64_t s = us_of(x) / 1000000, y; char b[40]; const int64_t wd = (x.d + 6) % 7, yd = x.d - days_from(c.y, 1, 1);
  auto n = [&](const char *p, int64_t v) { snprintf(b, 40, p, (long)v); o += b; };
  auto one = [&](auto &&one, const char *p) -> void {
    for (; *p; ++p) {
      if (*p != '%') { o += *p; continue; }
      bool bare = p[1] == '-', colon = p[1] == ':'; if (bare || colon) ++p;
      const char *two = bare ? "%ld" : "%02ld", *three = bare ? "%ld" : "%03ld";
      if ((bare && !strchr("mdyHIMSjUWVe", p[1])) || (colon && p[1] != 'z')) stop("this strftime code is not supported by the experiment", L);
      switch (*++p) {
        case 'Y': n("%ld", c.y); break; case 'm': n(two, c.m); break; case 'd': n(two, c.d); break; case 'y': n(two, c.y % 100); break; case 'e': n(bare ? "%ld" : "%2ld", c.d); break; case 'C': n("%02ld", c.y / 100); break;
        case 'H': n(two, s / 3600); break; case 'I': n(two, (s / 3600 + 11) % 12 + 1); break; case 'M': n(two, s / 60 % 60); break; case 'S': n(two, s % 60); break; case 'f': n("%06ld", us_of(x) % 1000000); break; case 'p': o += s < 43200 ? "AM" : "PM"; break;
        case 'A': o += DAYS[wd]; break; case 'a': o.append(DAYS[wd], 3); break; case 'B': o += MONTHS[c.m - 1]; break; case 'b': case 'h': o.append(MONTHS[c.m - 1], 3); break;
        case 'j': n(three, yd + 1); break; case 'w': n("%ld", (wd + 1) % 7); break; case 'u': n("%ld", wd + 1); break; case 'U': n(two, (yd + 7 - (wd + 1) % 7) / 7); break; case 'W': n(two, (yd + 7 - wd) / 7); break;
        case 'V': n(two, iso_week(x.d, y)); break; case 'G': iso_week(x.d, y); n("%ld", y); break;
        case 'F': one(one, "%Y-%m-%d"); break; case 'T': case 'X': one(one, "%H:%M:%S"); break; case 'R': one(one, "%H:%M"); break; case 'D': case 'x': one(one, "%m/%d/%y"); break; case 'r': one(one, "%I:%M:%S %p"); break; case 'c': one(one, "%a %b %e %H:%M:%S %Y"); break;
        case 'z': if (auto z = zone_at(x)) put_offset(o, z->off, colon ? ":" : ""); break; case 'Z': if (auto z = zone_at(x)) o += zone_name(*z); break;
        case 'n': o += '\n'; break; case 't': o += '\t'; break; case '%': o += '%'; break;
        default: stop("this strftime code is not supported by the experiment", L);
      }
    }
  };
  std::string form = f.s(); if (form.find('\0') != form.npos) stop("this strftime text is not supported by the experiment", L);
  one(one, form.c_str());
  return mkstr(o);
}
template <class T> void put_time(std::string &o, const T &x, char sep) {
  char b[60];
  if constexpr (std::is_same_v<T, Delta>) {
    if (x.d) { put_int(o, Int(x.d)); o += x.d == 1 || x.d == -1 ? " day, " : " days, "; } int64_t s = x.us / 1000000, u = x.us % 1000000;
    snprintf(b, 60, "%ld:%02ld:%02ld", (long)(s / 3600), (long)(s / 60 % 60), (long)(s % 60)); o += b; if (u) { snprintf(b, 60, ".%06ld", (long)u); o += b; }
  } else {
    Ymd c = ymd(x.d); snprintf(b, 60, "%04ld-%02d-%02d", (long)c.y, c.m, c.d); o += b;
    if constexpr (std::is_same_v<T, Dtm>) { int64_t s = x.us / 1000000, u = x.us % 1000000; snprintf(b, 60, "%c%02ld:%02ld:%02ld", sep, (long)(s / 3600), (long)(s / 60 % 60), (long)(s % 60)); o += b; if (u) { snprintf(b, 60, ".%06ld", (long)u); o += b; } if (auto z = zone_at(x)) put_offset(o, z->off, ":"); }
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
    if (auto z = zone_at(x)) {
      if (!z->off && !z->named) o += ", tzinfo=datetime.timezone.utc";
      else { o += ", tzinfo=datetime.timezone("; int64_t d = z->off < 0 ? -1 : 0; repr_time(o, Delta{d, z->off - d * DAYUS}); if (z->named) { o += ", "; o += repr_(mkstr(z->name)).s(); } o += ')'; }
    }
    o += ')';
  }
}
template <class T> Str isoformat_(const T &x) { std::string o; put_time(o, x, 'T'); return mkstr(o); }
inline Str isoformat_(const Dtm &x, const Str &sep, const Str &spec, int L) {
  if (sep.n < 1 || (sep.n > 1 && (sep.p[0] & 0x80) == 0)) fail(E_Type, "isoformat() argument 1 must be a unicode character, not str", L);
  std::string o, k = spec.s(); char b[60]; Ymd c = ymd(x.d); snprintf(b, 60, "%04ld-%02d-%02d", (long)c.y, c.m, c.d); o += b; o += sep.s(); int64_t s = x.us / 1000000, u = x.us % 1000000;
  if (k == "auto") k = u ? "microseconds" : "seconds";
  int n = k == "hours" ? 1 : k == "minutes" ? 2 : k == "seconds" ? 3 : k == "milliseconds" ? 4 : k == "microseconds" ? 5 : 0;
  if (!n) fail(E_Value, "Unknown timespec value", L);
  snprintf(b, 60, "%02ld", (long)(s / 3600)); o += b; if (n > 1) { snprintf(b, 60, ":%02ld", (long)(s / 60 % 60)); o += b; } if (n > 2) { snprintf(b, 60, ":%02ld", (long)(s % 60)); o += b; }
  if (n == 4) { snprintf(b, 60, ".%03ld", (long)(u / 1000)); o += b; } if (n == 5) { snprintf(b, 60, ".%06ld", (long)u); o += b; }
  if (auto z = zone_at(x)) put_offset(o, z->off, ":"); return mkstr(o);
}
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
struct Tm { int64_t y = 1900, m = 1, d = 1, H = 0, M = 0, S = 0, f = 0, pm = -1; bool h12 = false; int64_t off = 0; bool aware = false; std::string zone; bool named = false; size_t za = 0, zb = 0; int64_t yday = 0; bool y4 = false; };
inline const char *const WDAYS[] = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"};
inline bool scan(const Str &s, size_t i, const Str &f, size_t j, Tm t, Tm &out, size_t &end) {
  while (j < f.n) {
    if (sp(f.p[j])) { while (j < f.n && sp(f.p[j])) ++j; size_t k = i; while (k < s.n && sp(s.p[k])) ++k; if (k == i) return false; i = k; continue; }
    if (f.p[j] != '%') { if (i >= s.n || tolower((unsigned char)s.p[i]) != tolower((unsigned char)f.p[j])) return false; ++i; ++j; continue; }
    char c = f.p[j + 1]; j += 2;
    if (c == '%') { if (i >= s.n || s.p[i++] != '%') return false; continue; }
    if (c == 'b' || c == 'B') {
      for (int k = 0; k < 12; ++k) { size_t n = c == 'b' ? 3 : strlen(MONTHS[k]); if (i + n <= s.n && !strncasecmp(s.p + i, MONTHS[k], n)) { Tm u = t; u.m = k + 1; if (scan(s, i + n, f, j, u, out, end)) return true; } } return false;
    }
    if (c == 'a' || c == 'A') {
      for (int k = 0; k < 7; ++k) { size_t n = c == 'a' ? 3 : strlen(WDAYS[k]); if (i + n <= s.n && !strncasecmp(s.p + i, WDAYS[k], n)) return scan(s, i + n, f, j, t, out, end); } return false;
    }
    if (c == 'p') { if (i + 2 > s.n || (strncasecmp(s.p + i, "am", 2) && strncasecmp(s.p + i, "pm", 2))) return false; t.pm = (s.p[i] | 32) == 'p'; i += 2; continue; }
    if (c == 'Z') {  // the names CPython knows where the machine is set to UTC
      if (i + 3 > s.n || (strncasecmp(s.p + i, "utc", 3) && strncasecmp(s.p + i, "gmt", 3))) return false; t.zone.assign(s.p + i, 3); t.named = true; i += 3; continue;
    }
    if (c == 'z') {
      if (i < s.n && s.p[i] == 'Z') { t.aware = true; t.off = 0; ++i; continue; }
      if (i >= s.n || (s.p[i] != '+' && s.p[i] != '-')) return false;
      bool neg = s.p[i] == '-'; size_t k = i + 1; int64_t h, m, q = 0, u = 0; if (!take(s, k, 2, h)) return false; bool colon = k < s.n && s.p[k] == ':'; k += colon; if (!take(s, k, 2, m) || m > 59) return false;
      size_t whole = k; auto done = [&](size_t end_) { Tm v = t; v.aware = true; v.off = ((h * 60 + m) * 60 + q) * 1000000 + u; if (neg) v.off = -v.off; return scan(s, end_, f, j, v, out, end); };
      size_t w = k + (k < s.n && s.p[k] == ':');
      if (take(s, w, 2, q) && q < 60) { if (colon != (s.p[whole] == ':')) stop("this form of a time zone is not supported by the experiment", 0); if (w < s.n && s.p[w] == '.') stop("this form of a time zone is not supported by the experiment", 0); if (done(w)) return true; }
      q = 0; return done(whole);
    }
    if (!strchr("YmdyHMSfIj", c) || !c) stop("this date format is not supported by the experiment", 0);
    int hi = c == 'Y' ? 4 : c == 'f' ? 6 : c == 'j' ? 3 : 2, lo = c == 'Y' ? 4 : c == 'y' ? 2 : 1;
    int64_t a = c == 'm' || c == 'd' || c == 'I' || c == 'j' ? 1 : 0, b = c == 'j' ? 366 : c == 'm' ? 12 : c == 'd' ? 31 : c == 'H' ? 23 : c == 'I' ? 12 : c == 'M' ? 59 : c == 'S' ? 61 : 999999;
    for (int n = hi; n >= lo; --n) {
      size_t k = i; int64_t v; if (!take(s, k, n, v) || v < a || v > b) continue; Tm u = t;
      if (c == 'Y') u.y = v; else if (c == 'y') u.y = v < 69 ? 2000 + v : 1900 + v; else if (c == 'm') u.m = v; else if (c == 'd') u.d = v; else if (c == 'H') u.H = v; else if (c == 'I') { u.H = v; u.h12 = true; } else if (c == 'M') u.M = v; else if (c == 'S') u.S = v; else if (c == 'j') u.yday = v; else { for (int q = n; q < 6; ++q) v *= 10; u.f = v; }
      if (scan(s, k, f, j, u, out, end)) return true;
    }
    return false;
  }
  out = t; end = i; return true;
}
inline Dtm strptime_(const Str &s, const Str &f, int L) {
  Tm t; size_t e = 0;
  if (!scan(s, 0, f, 0, Tm(), t, e)) fail(E_Value, concat(S_("time data "), repr_(s), S_(" does not match format "), repr_(f)), L);
  if (t.h12) { if (t.pm == 1) { if (t.H != 12) t.H += 12; } else if (t.H == 12) t.H = 0; }
  if (e != s.n) fail(E_Value, cat(S_("unconverted data remains: "), s.sub(e, s.n - e)), L);
  if (t.yday && t.m == 1 && t.d == 1) { Ymd c = ymd(days_from(t.y, 1, 1) + t.yday - 1); if (c.y != t.y) stop("this day of the year is not supported by the experiment", L); t.m = c.m; t.d = c.d; }
  Dtm r = dtm_(Int(t.y), Int(t.m), Int(t.d), Int(t.H), Int(t.M), Int(t.S), Int(t.f), L);
  if (t.aware) {
    if (t.off <= -DAYUS || t.off >= DAYUS) { std::string o = "offset must be a timedelta strictly between -timedelta(hours=24) and timedelta(hours=24), not "; repr_time(o, delta_z(mpz_class(t.off), L)); fail(E_Value, mkstr(o + "."), L); }
    r.z = zone_(t.off, t.named, t.zone);
  }
  return r;
}

// ---------- csv ----------
struct LinesCur { Str s; bool any; size_t i = 0, e = 0;  // io.StringIO; any: \r also ends a line
  bool next() { i = e; if (i >= s.n) return false; while (e < s.n) { char c = s.p[e++]; if (c == '\n') break; if (any && c == '\r') { if (e < s.n && s.p[e] == '\n') ++e; break; } } return true; }
  Str get() { return s.sub(i, e - i); } };
template <class C> struct CsvCur {
  C c; char delim; bool skip; int L; bool strict; Ref<List<Str>> row; std::shared_ptr<int64_t> lines = std::make_shared<int64_t>(0);
  bool next() {
    enum { START, FIELD, QUOTED, AFTER, CRNL } st = START; bool rec = true; std::string f; row = mk<List<Str>>();
    auto save = [&] { row->v.push_back(mkstr(f)); f.clear(); };
    while (true) {
      if (!c.next()) { if (rec) return false; if (strict && st == QUOTED) fail(E_Csv, "unexpected end of data", L); if (st == QUOTED || !f.empty()) { save(); return true; } return false; }
      Str s = c.get(); bool done = false; ++*lines;
      for (size_t i = 0; i <= s.n; ++i) {
        bool eol = i == s.n; char x = eol ? '\n' : s.p[i]; bool nl = eol || x == '\n' || x == '\r';
        if (rec) { if (eol) { done = true; break; } if (nl) { st = CRNL; rec = false; continue; } rec = false; st = START; }
        if (st == CRNL) { if (eol) { done = true; break; } if (nl) continue; fail(E_Csv, "new-line character seen in unquoted field - do you need to open the file with newline=''?", L); }
        if (st == QUOTED) { if (eol) break; if (x == '"') st = AFTER; else f += x; continue; }
        if (st == AFTER && x == '"' && !eol) { f += x; st = QUOTED; continue; }
        if (st == AFTER && strict && !nl && x != delim) fail(E_Csv, mkstr(std::string("'") + delim + "' expected after '\"'"), L);
        if (st == START && x == '"' && !eol) { st = QUOTED; continue; }
        if (st == START && x == ' ' && skip) continue;
        if (nl) { save(); if (eol) { done = true; break; } st = CRNL; } else if (x == delim) { save(); st = START; } else { f += x; st = FIELD; }
      }
      if (done) return true;
    }
  }
  Ref<List<Str>> &get() { return row; }
};
template <class C> CsvCur<C> csv_(C c, char d, bool skip, int L, bool strict) { return {std::move(c), d, skip, L, strict, {}}; }
inline char csv_delim(const Str &d, int L) { if (slen(d) != 1) fail(E_Type, "\"delimiter\" must be a 1-character string", L); if (d.n != 1 || (unsigned char)d.p[0] > 127) stop("this delimiter is not supported yet", L); return d.p[0]; }
template <class V, class C> struct CsvDict {
  CsvCur<C> c; bool fixed; Ref<List<Str>> names; bool on = false;  // fixed: the program can't see extra fields
  Ref<Dict<Str, V>> d; std::shared_ptr<int64_t> lines = c.lines;
  bool next() {
    if (!on) { on = true; if (!c.next()) return false; names = c.row; }
    do if (!c.next()) return false; while (c.row->v.empty());
    d = mk<Dict<Str, V>>(); auto &n = names->v; auto &r = c.row->v; if (!fixed && r.size() > n.size()) stop("a CSV row with more fields than the header is not supported by the experiment", c.L);
    for (size_t i = 0; i < n.size(); ++i) if (i < r.size()) d->set(n[i], co<V>(r[i])); else if (!d->has(n[i])) d->set(n[i], co<V>(None())); else d->set(n[i], co<V>(None())); return true;
  }
  Ref<Dict<Str, V>> &get() { return d; }
};
template <class V, class C> CsvDict<V, C> csv_dict(C c, char d, bool skip, int L, bool strict, bool fixed) { return {csv_(std::move(c), d, skip, L, strict), fixed, {}, false, {}}; }

template <class K, class V> None move_to_end(const Ref<Dict<K, V>> &x, const K &k, int L) { int64_t i = x->find(k); if (i < 0) key_fail(k, L); K q = x->e[i].k; V v = std::move(x->e[i].v); uint64_t h = x->e[i].h; x->drop(i); x->insert(q, h, std::move(v)); return {}; }
template <class K, class V> std::tuple<K, V> pop_first(const Ref<Dict<K, V>> &x, int L) { if (!x->live) fail(E_Key, "'dictionary is empty'", L); size_t i = x->first; while (!x->e[i].on) ++i; std::tuple<K, V> r(x->e[i].k, x->e[i].v); x->drop(i); return r; }

// ---------- text helpers ----------
// Only for lists, dicts, sets and objects: other values have no place of their own here.
template <class T> Int id_(const T &x, int L) {
  return visit_([L](const auto &y) -> Int { if constexpr (std::is_same_v<std::decay_t<decltype(y)>, None>) return Int(16); else if constexpr (requires { y.r.p->rc; }) return !y.r.p || y.r.p->v.empty() ? Int(32) : Int((int64_t)(uintptr_t)y.r.p); else if constexpr (requires { y.p->rc; }) return Int((int64_t)(uintptr_t)y.p); else { stop("id() of this value is not supported by the experiment", L); return Int(0); } }, x);
}
inline Str m_swapcase(const Str &s, int) {
  std::string o; for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (is_capital(c)) put_small(o, s, j, i, c); else if (!is_small(c)) o.append(s.p + j, i - j); else if (c < 128) o += (char)toupper(c); else put_mapped(o, map_upper, c, s.p + j, i - j); }
  return mkstr(o);
}
inline Str m_casefold(const Str &s, int L) {
  if (s.ascii()) return m_lower(s, L);
  std::string o; for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (c < 128) o += (char)tolower(c); else put_mapped(o, map_fold, c, s.p + j, i - j); } return mkstr(o);
}
inline Str m_expandtabs(const Str &s, Int n, int) {
  std::string o; int64_t w = n.i(), col = 0;
  for (size_t i = 0; i < s.n;) { size_t k = u8len(s.p[i]); if (s.p[i] == '\t') { if (w > 0) { int64_t d = w - col % w; o.append(d, ' '); col += d; } } else { o.append(s.p + i, k); col = s.p[i] == '\n' || s.p[i] == '\r' ? 0 : col + 1; } i += k; }
  return mkstr(o);
}
inline Str m_expandtabs(const Str &s, int L) { return m_expandtabs(s, Int(8), L); }
inline bool m_isidentifier(const Str &s, int) {
  for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (c < 128 ? !(isalpha(c) || c == '_' || (j && isdigit(c))) : !(j ? in_ranges(uni_later, c) : in_ranges(uni_first, c))) return false; }
  return s.n;
}
inline Ref<List<Str>> splitlines_keep(const Str &s) {
  auto r = mk<List<Str>>(); auto plain = m_splitlines(s, 0); size_t at = 0;
  for (auto &x : plain->v) { size_t e = at + x.n; if (e < s.n) e += s.p[e] == '\r' && e + 1 < s.n && s.p[e + 1] == '\n' ? 2 : u8len(s.p[e]); r->v.push_back(s.sub(at, e - at)); at = e; }
  return r;
}
inline Ref<Dict<Int, Un<None, Str>>> maketrans_(const Str &a, const Str &b, const Str &c, int L) {
  auto r = mk<Dict<Int, Un<None, Str>>>(); if (slen(a) != slen(b)) fail(E_Value, "the first two maketrans arguments must have equal length", L);
  size_t j = 0; for (size_t i = 0; i < a.n;) { size_t k = u8len(b.p[j]); size_t q = j; j += k; r->set(Int((int64_t)u8get(a.p, i)), Un<None, Str>{b.sub(q, k)}); }
  for (size_t i = 0; i < c.n;) r->set(Int((int64_t)u8get(c.p, i)), Un<None, Str>{None()}); return r;
}
template <class V> Str m_translate(const Str &s, const Ref<Dict<Int, V>> &d, int L) {
  std::string o;
  auto one = [&](auto &&v) { using T = D<decltype(v)>; if constexpr (std::is_same_v<T, Str>) o.append(v.p, v.n); else if constexpr (std::is_same_v<T, Int>) { Str c = chr_(v, L); o.append(c.p, c.n); } else if constexpr (!std::is_same_v<T, None>) fail(E_Type, "character mapping must return integer, None or str", L); };
  for (size_t i = 0; i < s.n;) { size_t q = i; Int c((int64_t)u8get(s.p, i)); int64_t f = d->find(c); if (f < 0) o.append(s.p + q, i - q); else if constexpr (is_un<V>::value) std::visit(one, d->e[f].v.v); else one(d->e[f].v); }
  return mkstr(o);
}
inline Int byte_len(const Str &s) { return Int((int64_t)s.n); }

// The pieces that textwrap may break between, as in its regular expression.
inline Ref<List<Str>> chunks_(const Str &t0, bool hyphens, int L) {
  std::string t = m_expandtabs(t0, L).s(); for (auto &c : t) if (c == '\n' || c == '\v' || c == '\f' || c == '\r') c = ' ';
  Str t1 = mkstr(t); std::vector<uint32_t> u; std::vector<size_t> at;
  for (size_t i = 0; i < t1.n;) { at.push_back(i); u.push_back(u8get(t1.p, i)); } at.push_back(t1.n);
  size_t n = u.size(); auto r = mk<List<Str>>(); auto cut = [&](size_t a, size_t b) { r->v.push_back(t1.sub(at[a], at[b] - at[a])); };
  auto word = [&](size_t i) { return u[i] < 128 ? isalnum(u[i]) || u[i] == '_' : m_isalnum(t1.sub(at[i], at[i + 1] - at[i]), 0); };
  auto letter = [&](size_t i) { return i < n && word(i) && !(u[i] < 128 ? isdigit(u[i]) : m_isdecimal(t1.sub(at[i], at[i + 1] - at[i]), 0)); };
  auto before = [&](size_t i) { return i > 0 && (word(i - 1) || (u[i - 1] < 128 && strchr("!\"'&.,?", (int)u[i - 1]))); };
  auto dash = [&](size_t i) { size_t j = i; while (j < n && u[j] == '-') ++j; return j - i >= 2 && j < n && word(j) ? j : 0; };
  for (size_t i = 0; i < n;) {
    size_t j = i + 1; if (u[i] == ' ') { while (j < n && u[j] == ' ') ++j; cut(i, j); i = j; continue; }
    if (hyphens) {
      if (u[i] == '-' && before(i) && (j = dash(i))) { cut(i, j); i = j; continue; }
      for (j = i + 1;; ++j) {
        if (j < n && u[j] == '-' && ((j >= 2 && letter(j - 1) && letter(j - 2)) || (j >= 3 && letter(j - 1) && u[j - 2] == '-' && letter(j - 3))) && letter(j + 1) && (letter(j + 2) || (j + 2 < n && u[j + 2] == '-' && letter(j + 3)))) { ++j; break; }
        if (j >= n || u[j] == ' ') break;
        if (u[j] == '-' && before(j) && dash(j)) break;
      }
    } else while (j < n && u[j] != ' ') ++j;
    cut(i, j); i = j;
  }
  return r;
}
inline Int month_len(Int y, Int m) { int64_t a = y.i(), b = m.i(); static const int len[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}; return Int(len[b - 1] + (b == 2 && a % 4 == 0 && (a % 100 || a % 400 == 0))); }
inline Int month_day(Int y, Int m) { return weekday_(days_from(y.i(), m.i(), 1)); }

// ---------- Counter arithmetic ----------
template <int OP, class K, class V> Ref<Dict<K, V>> c_op(const Ref<Dict<K, V>> &a, const Ref<Dict<K, V>> &b) {  // 0 +, 1 -, 2 |, 3 &
  auto r = mk<Dict<K, V>>(); r->mode = 2; auto keep = [&](auto &e, V n) { if (lt(Int(0), n, 0)) r->insert(e.k, e.h, V(n)); };
  for (auto &e : a->e) if (e.on) { int64_t i = b->find(e.k, e.h); V o = i < 0 ? zero_<V>() : b->e[i].v; keep(e, OP == 0 ? c_add<V>(e.v, o) : OP == 1 ? c_sub<V>(e.v, o) : lt(e.v, o, 0) == (OP == 2) ? o : e.v); }
  if (OP != 3) for (auto &e : b->e) if (e.on && a->find(e.k, e.h) < 0) keep(e, OP == 1 ? c_sub<V>(Int(0), e.v) : e.v);
  return r;
}
template <class K, class V> None c_assign(const Ref<Dict<K, V>> &a, const Ref<Dict<K, V>> &b) { a->e = b->e; a->tab = b->tab; a->live = b->live; a->first = b->first; a->used = b->used; return {}; }
template <class K, class V> V c_total(const Ref<Dict<K, V>> &a) { V r = zero_<V>(); for (auto &e : a->e) if (e.on) r = c_add<V>(r, e.v); return r; }
template <class K, class V = Int, class X> Ref<Dict<K, V>> counter_from(const X &d, int L) { auto r = mk<Dict<K, V>>(); r->mode = 2; for (auto &e : d->e) if (e.on) r->set(co<K>(e.k), co<V>(e.v)); return r; }

// ---------- deque ----------
template <class T> None m_rotate(const Ref<Deque<T>> &x, Int n, int) { int64_t k = x->v.size(); if (k < 2) return {}; int64_t r = mod(n, Int(k), 0).i(); std::rotate(x->v.begin(), x->v.end() - r, x->v.end()); return {}; }
template <class T> None m_rotate(const Ref<Deque<T>> &x, int L) { return m_rotate(x, Int(1), L); }
template <class T, class X> None m_extendleft(const Ref<Deque<T>> &x, X &&y, int L) { auto l = list_<T>(std::forward<X>(y), L); for (auto &a : l->v) m_appendleft(x, a, L); return {}; }
template <class T> None m_reverse(const Ref<Deque<T>> &x, int) { std::reverse(x->v.begin(), x->v.end()); return {}; }
template <class T, class U> Int m_count(const Ref<Deque<T>> &x, const U &y, int) { int64_t n = 0; for (auto &a : x->v) n += eq(a, y); return Int(n); }
template <class T, class U> Int m_index(const Ref<Deque<T>> &x, const U &y, int L) { int64_t i = 0; for (auto &a : x->v) { if (eq(a, y)) return Int(i); ++i; } fail(E_Value, not_in(y, " is not in deque"), L); }

// ---------- copies ----------
// Copies made so far, by the address of the original, so that shared and circular structures keep their shape.
struct Copies { std::unordered_map<const void *, std::shared_ptr<void>> seen; };
template <class T> T deep_(const T &x, Copies &m, int L);
template <class T, class F> T copied(const T &x, Copies &m, const T &fresh, F fill) {
  m.seen[&*x] = std::make_shared<std::pair<T, T>>(x, fresh); fill(fresh); return fresh;
}
template <class T> const T *copy_of(const T &x, Copies &m) { auto i = m.seen.find(&*x); return i == m.seen.end() ? nullptr : &((std::pair<T, T> *)i->second.get())->second; }
template <class T> Late<T> deep_(const Late<T> &x, Copies &m, int L) { Late<T> r; if (x.set) r = deep_(x.v, m, L); return r; }
template <class T> T deep_(const T &x, Copies &m, int L) {
  if constexpr (wrapped<T>) return T(deep_(plain(x), m, L));
  else if constexpr (is_un<T>::value) return std::visit([&](auto &&y) -> T { return T{deep_(y, m, L)}; }, x.v);
  else if constexpr (is_list<T>::value) { if (auto p = copy_of(x, m)) return *p; return copied(x, m, mk<List<typename D<decltype(*x)>::E>>(), [&](auto &r) { r->v.reserve(x->v.size()); for (size_t i = 0; i < x->v.size(); ++i) r->v.push_back(deep_(x->v[i], m, L)); }); }
  else if constexpr (is_vt<T>::value) { auto r = mk<List<typename T::E>>(); for (auto &a : x.r->v) r->v.push_back(deep_(a, m, L)); return T{r}; }
  else if constexpr (is_tup<T>::value) return std::apply([&](auto &&...a) { return T{deep_(a, m, L)...}; }, x);
  else if constexpr (tup_of<T>::ok) return std::apply([&](auto &...a) { return mk<D<decltype(*x)>>(deep_(a, m, L)...); }, x->v);
  else if constexpr (is_table<T>::value) {
    if (auto p = copy_of(x, m)) return *p;
    auto n = mk<D<decltype(*x)>>(); n->mode = x->mode;
    if constexpr (requires { n->make; }) n->make = x->make;
    return copied(x, m, n, [&](auto &r) { for (auto &e : x->e) if (e.on) { if constexpr (std::is_same_v<D<decltype(e.v)>, Unit>) r->set(deep_(e.k, m, L), Unit()); else r->set(deep_(e.k, m, L), deep_(e.v, m, L)); } });
  }
  else if constexpr (requires { x->cap; }) { if (auto p = copy_of(x, m)) return *p; return copied(x, m, mk<D<decltype(*x)>>(), [&](auto &r) { r->cap = x->cap; for (auto &a : x->v) r->v.push_back(deep_(a, m, L)); }); }
  else if constexpr (requires(T r) { x->z_deep(r, m, L); }) { if (auto p = copy_of(x, m)) return *p; return copied(x, m, mk<D<decltype(*x)>>(), [&](auto &r) { x->z_deep(r, m, L); }); }
  else return x;
}
template <class T> T deepcopy_(const T &x, int L) { Copies m; return deep_(x, m, L); }
template <class T> T copy_obj(const T &x) { if constexpr (!requires(T r) { x->z_copy(r); }) return x; else { auto r = mk<D<decltype(*x)>>(); x->z_copy(r); return r; } }

// ---------- * arguments ----------
[[noreturn]] void arity_fail(const char *name, std::initializer_list<const char *> params, size_t most, size_t own, size_t given, int L);
template <class T> void star_count(const Ref<List<T>> &l, int low, int high, const char *f, std::initializer_list<const char *> needed, int most, size_t own, size_t before, int L) {
  int n = l->v.size(); if (n >= low && (high < 0 || n <= high)) return;
  if (most < 0) stop("this number of arguments is not supported by the experiment", L);
  arity_fail(f, needed, most, own, before + n, L); }
template <class E, class T> Vt<E> star_rest(const Ref<List<T>> &l, size_t k) { auto r = mk<List<E>>(); for (size_t i = k; i < l->v.size(); ++i) r->v.push_back(co<E>(l->v[i])); return Vt<E>{r}; }

// ---------- csv writing ----------
template <class T> void csv_cell(std::string &o, const T &x, char delim, const Str &end, bool alone) {
  if constexpr (is_un<T>::value) std::visit([&](auto &&y) { csv_cell(o, y, delim, end, alone); }, x.v);
  else {
    std::string s; bool quote = false; if constexpr (std::is_same_v<T, None>) quote = alone; else put(s, x);
    if (s.empty() && alone) quote = true;
    for (char c : s) if (c == delim || c == '"' || c == '\n' || c == '\r' || memchr(end.p, c, end.n)) quote = true;
    if (!quote) { o += s; return; } o += '"'; for (char c : s) { if (c == '"') o += '"'; o += c; } o += '"';
  }
}
template <class X> Str csv_row(X &&row, char delim, const Str &end, int L) {
  std::string o; std::vector<std::function<void(bool)>> cells; int64_t n = 0, k = 0;
  if constexpr (is_tup<D<X>>::value) { constexpr size_t m = std::tuple_size_v<D<X>>; std::apply([&](auto &&...a) { ((o += k++ ? std::string(1, delim) : "", csv_cell(o, a, delim, end, m == 1)), ...); }, row); }
  else { auto l = cur(row, L); std::string first; bool one = false; while (l.next()) { std::string s; auto x = l.get(); if (n) o += delim; csv_cell(s, x, delim, end, false); if (!n) { first = s; one = true; } o += s; ++n; } if (one && n == 1 && first.empty()) o = "\"\""; }
  o.append(end.p, end.n); return mkstr(o);
}

// ---------- json ----------
inline void json_str(std::string &o, const Str &s, bool ascii) {
  o += '"'; char b[16];
  for (size_t i = 0; i < s.n;) {
    size_t q = i; uint32_t c = u8get(s.p, i);
    if (c == '"') o += "\\\""; else if (c == '\\') o += "\\\\"; else if (c == '\n') o += "\\n"; else if (c == '\r') o += "\\r"; else if (c == '\t') o += "\\t"; else if (c == '\b') o += "\\b"; else if (c == '\f') o += "\\f";
    else if (c < 32 || (ascii && c == 127)) { snprintf(b, 16, "\\u%04x", c); o += b; }
    else if (c < 128 || !ascii) o.append(s.p + q, i - q);
    else if (c < 0x10000) { snprintf(b, 16, "\\u%04x", c); o += b; } else { c -= 0x10000; snprintf(b, 16, "\\u%04x\\u%04x", 0xd800 + (c >> 10), 0xdc00 + (c & 1023)); o += b; }
  }
  o += '"';
}
struct JsonOut { Str item, key; int64_t indent; Str pad; bool sort, ascii; };
// What json.dumps is given as default=, with one case for each type that needs it.
struct NoHook {};
template <class... F> struct Hooks : F... { using F::operator()...; };
template <class... F> Hooks(F...) -> Hooks<F...>;
template <class T, class H> void json_put(std::string &o, const T &x, const JsonOut &j, int d, int L, const H &h);
inline void json_line(std::string &o, const JsonOut &j, int d) { if (j.indent < 0) return; o += '\n'; for (int i = 0; i < d; ++i) o.append(j.pad.p, j.pad.n); }
template <class C, class H> void json_seq(std::string &o, const C &c, const JsonOut &j, int d, int L, const H &h) { if (c.empty()) { o += "[]"; return; } o += '['; bool f = true; for (auto &x : c) { if (!f) o.append(j.item.p, j.item.n); f = false; json_line(o, j, d + 1); json_put(o, x, j, d + 1, L, h); } json_line(o, j, d); o += ']'; }
template <class T> std::string json_key(const T &k, int L) {
  if constexpr (is_un<T>::value) return std::visit([&](auto &&y) { return json_key(y, L); }, k.v);
  else if constexpr (std::is_same_v<T, Str>) return k.s(); else if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) return (bool)k ? "true" : "false"; else if constexpr (std::is_same_v<T, None>) return "null";
  else if constexpr (is_num<T>) { std::string s; put(s, k); return s; } else fail(E_Type, concat(T_("keys must be str, int, float, bool or None, not "), tyname_(k)), L);
}
template <class T, class H> void json_put(std::string &o, const T &x, const JsonOut &j, int d, int L, const H &h) {
  if constexpr (requires { h(x); }) json_put(o, h(x), j, d, L, h);
  else if constexpr (wrapped<T>) json_put(o, plain(x), j, d, L, h);
  else if constexpr (is_un<T>::value) std::visit([&](auto &&y) { json_put(o, y, j, d, L, h); }, x.v);
  else if constexpr (std::is_same_v<T, None>) o += "null"; else if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) o += (bool)x ? "true" : "false";
  else if constexpr (std::is_same_v<T, Str>) json_str(o, x, j.ascii);
  else if constexpr (std::is_same_v<T, double>) { if (std::isnan(x)) o += "NaN"; else if (std::isinf(x)) o += x > 0 ? "Infinity" : "-Infinity"; else put(o, x); }
  else if constexpr (std::is_same_v<T, Int>) put(o, x);
  else if constexpr (is_tup<T>::value) { if constexpr (std::tuple_size_v<T> == 0) o += "[]"; else { o += '['; bool f = true; std::apply([&](auto &&...a) { ((f ? void() : void(o.append(j.item.p, j.item.n)), f = false, json_line(o, j, d + 1), json_put(o, a, j, d + 1, L, h)), ...); }, x); json_line(o, j, d); o += ']'; } }
  else if constexpr (is_vt<T>::value) json_seq(o, x.r->v, j, d, L, h);
  else if constexpr (is_list<T>::value) json_seq(o, x->v, j, d, L, h);
  else if constexpr (tup_of<T>::ok) json_put(o, tup_of<T>::get(x), j, d, L, h);
  else if constexpr (!is_table<T>::value) fail(E_Type, concat(T_("Object of type "), tyname_(x), T_(" is not JSON serializable")), L);
  else if constexpr (is_table<T>::value && !std::is_same_v<D<decltype(x->e[0].v)>, Unit>) {
    if (!x->live) { o += "{}"; return; } using E = D<decltype(x->e[0])>; std::vector<const E *> es; for (auto &e : x->e) if (e.on) es.push_back(&e);
    if (j.sort) std::stable_sort(es.begin(), es.end(), [&](auto *a, auto *b) { return lt(a->k, b->k, L); });
    o += '{'; bool f = true; for (auto *e : es) { if (!f) o.append(j.item.p, j.item.n); f = false; json_line(o, j, d + 1); json_str(o, mkstr(json_key(e->k, L)), j.ascii); o.append(j.key.p, j.key.n); json_put(o, e->v, j, d + 1, L, h); } json_line(o, j, d); o += '}';
  }
  else fail(E_Type, concat(T_("Object of type "), tyname_(x), T_(" is not JSON serializable")), L);
}
template <class T, class H = NoHook> Str json_dumps(const T &x, const JsonOut &j, int L, const H &h = {}) { std::string o; json_put(o, x, j, 0, L, h); return mkstr(o); }

// The keys of the dictionaries in R: text, unless the program puts other keys into them too.
template <class R, class U> struct dict_key_of { using type = Str; };
template <class R, class A, class... B> struct dict_key_of<R, Un<A, B...>> : dict_key_of<R, Un<B...>> {};
template <class R> struct dict_key_of<R, Un<>> { using type = Str; };
template <class R, class K, class... B> struct dict_key_of<R, Un<Ref<Dict<K, R>>, B...>> { using type = K; };
template <class R> struct JsonIn {
  const Str &s; int L; bool strict = true; size_t i = 0; int depth = 0;
  using A = Ref<List<R>>; using K = typename dict_key_of<R, typename un_of<R>::type>::type; using O = Ref<Dict<K, R>>;
  [[noreturn]] void bad(const char *m, size_t at) { int64_t line = 1, col = 1, ch = 0; for (size_t k = 0; k < at && k < s.n;) { ++ch; if (s.p[k] == '\n') { ++line; col = 1; } else ++col; k += u8len(s.p[k]); } fail(E_Json, concat(mkstr(m, strlen(m)), T_(": line "), Int(line), T_(" column "), Int(col), T_(" (char "), Int(ch), T_(")")), L); }
  void ws() { while (i < s.n && (s.p[i] == ' ' || s.p[i] == '\t' || s.p[i] == '\n' || s.p[i] == '\r')) ++i; }
  bool word(const char *w) { size_t n = strlen(w); if (i + n > s.n || memcmp(s.p + i, w, n)) return false; i += n; return true; }
  Str text() {
    size_t open = i++; std::string o;
    auto hex = [&](size_t at) -> uint32_t { uint32_t v = 0; for (int k = 0; k < 4; ++k) { char c = at + k < s.n ? s.p[at + k] : 0; if (!isxdigit((unsigned char)c)) bad("Invalid \\uXXXX escape", at - 1); v = v * 16 + (c <= '9' ? c - '0' : (c | 32) - 'a' + 10); } return v; };
    while (true) {
      if (i >= s.n) bad("Unterminated string starting at", open); unsigned char c = s.p[i];
      if (c == '"') { ++i; return mkstr(o); }
      if (c < 32 && strict) bad("Invalid control character at", i);
      if (c != '\\') { o += c; ++i; continue; }
      if (i + 1 >= s.n) bad("Unterminated string starting at", open); char e = s.p[i + 1];
      if (e == 'u') {
        uint32_t v = hex(i + 2); i += 6; if (v >= 0xd800 && v < 0xdc00 && i + 1 < s.n && s.p[i] == '\\' && s.p[i + 1] == 'u') { uint32_t w = hex(i + 2); if (w >= 0xdc00 && w < 0xe000) { v = 0x10000 + ((v - 0xd800) << 10) + (w - 0xdc00); i += 6; } }
        if (v >= 0xd800 && v < 0xe000) stop("unpaired surrogates are not supported by the experiment", L); u8put(o, v); continue;
      }
      const char *from = "\"\\/bfnrt", *to = "\"\\/\b\f\n\r\t", *q = strchr(from, e); if (!e || !q) bad("Invalid \\escape", i); o += to[q - from]; i += 2;
    }
  }
  R flt(double x) { if constexpr (in_un<double, R>::value) return R(x); else stop("NaN and Infinity in JSON are not supported here by the experiment", L); }
  R value() {
    if (i >= s.n) bad("Expecting value", i); char c = s.p[i]; struct Deep { JsonIn &j; Deep(JsonIn &j) : j(j) { if (++j.depth > 900) fail(E_Recursion, "maximum recursion depth exceeded while decoding a JSON document from a unicode string", j.L); } ~Deep() { --j.depth; } } deep(*this);
    if (c == '"') return R(text());
    if (c == '[') {
      auto r = mk<List<R>>(); ++i; ws(); if (i < s.n && s.p[i] == ']') { ++i; return R(r); }
      while (true) { r->v.push_back(value()); ws(); if (i < s.n && s.p[i] == ']') { ++i; return R(r); } if (i >= s.n || s.p[i] != ',') bad("Expecting ',' delimiter", i); size_t comma = i++; ws(); if (i < s.n && s.p[i] == ']') bad("Illegal trailing comma before end of array", comma); }
    }
    if (c == '{') {
      auto r = mk<Dict<K, R>>(); ++i; ws(); if (i < s.n && s.p[i] == '}') { ++i; return R(r); }
      while (true) {
        if (i >= s.n || s.p[i] != '"') bad("Expecting property name enclosed in double quotes", i); Str k = text(); ws(); if (i >= s.n || s.p[i] != ':') bad("Expecting ':' delimiter", i); ++i; ws(); R v = value(); r->set(K(k), std::move(v)); ws();
        if (i < s.n && s.p[i] == '}') { ++i; return R(r); } if (i >= s.n || s.p[i] != ',') bad("Expecting ',' delimiter", i); size_t comma = i++; ws(); if (i < s.n && s.p[i] == '}') bad("Illegal trailing comma before end of object", comma);
      }
    }
    if (word("null")) return R(None()); if (word("true")) return R(Bool(true)); if (word("false")) return R(Bool(false)); if (word("NaN")) return flt(NAN); if (word("Infinity")) return flt(INFINITY); if (word("-Infinity")) return flt(-INFINITY);
    size_t a = i, k = i; if (k < s.n && s.p[k] == '-') ++k; if (k >= s.n || !dig(s.p[k])) bad("Expecting value", a);
    if (s.p[k] == '0') ++k; else while (k < s.n && dig(s.p[k])) ++k; bool fl = false;
    if (k + 1 < s.n && s.p[k] == '.' && dig(s.p[k + 1])) { fl = true; ++k; while (k < s.n && dig(s.p[k])) ++k; }
    if (k < s.n && (s.p[k] == 'e' || s.p[k] == 'E')) { size_t q = k + 1; if (q < s.n && (s.p[q] == '+' || s.p[q] == '-')) ++q; if (q < s.n && dig(s.p[q])) { fl = true; while (q < s.n && dig(s.p[q])) ++q; k = q; } }
    i = k; Str t = s.sub(a, k - a); if (fl) { if constexpr (in_un<double, R>::value) return R(float_(t, L)); else return R(dec_(t, L)); } return R(int_(t, L));
  }
};
template <class R> R json_loads(const Str &s, int L, bool strict = true) { JsonIn<R> j{s, L, strict}; j.ws(); R r = j.value(); j.ws(); if (j.i != s.n) j.bad("Extra data", j.i); return r; }
inline double clock_() { timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
inline None sleep_(double s, int L) {
  if (std::isnan(s)) fail(E_Value, "Invalid value NaN (not a number)", L);
  if (s < 0) fail(E_Value, "sleep length must be non-negative", L);
  flush_out();
  timespec t{(time_t)s, (long)((s - std::floor(s)) * 1e9)}; while (nanosleep(&t, &t)) {}
  return None();
}
inline double now_() { timespec t; clock_gettime(CLOCK_REALTIME, &t); return t.tv_sec + t.tv_nsec / 1e9; }
template <class T> T replace_(const T &x, OI y, OI m, OI d, int L) { Ymd c = ymd(x.d); T r = x; r.d = date_(y ? *y : Int(c.y), m ? *m : Int(c.m), d ? *d : Int(c.d), L).d; return r; }
inline Dtm replace_(const Dtm &x, OI y, OI m, OI d, OI H, OI M, OI S, OI U, int L) {
  Ymd c = ymd(x.d); int64_t s = x.us / 1000000; auto or_ = [](const OI &a, int64_t b) { return a ? *a : Int(b); };
  Dtm r = dtm_(or_(y, c.y), or_(m, c.m), or_(d, c.d), or_(H, s / 3600), or_(M, s / 60 % 60), or_(S, s % 60), or_(U, x.us % 1000000), L); r.z = x.z; return r;
}
inline std::tuple<Int, Int, Int> isocal(int64_t d) { int64_t wd = (d + 6) % 7, th = d - wd + 3, y = ymd(th).y; return {Int(y), Int((th - days_from(y, 1, 1)) / 7 + 1), Int(wd + 1)}; }
// Iterate over a value that may be one of several collections.
template <class E> struct AnyCur { std::function<bool(E *)> f; E v; bool next() { return f(&v); } E &get() { return v; } };
template <class E, class U> AnyCur<E> any_cur(const U &u, int L) {
  if constexpr (wrapped<U>) return any_cur<E>(plain(u), L);
  else return std::visit([&](auto &&x) -> AnyCur<E> {
    if constexpr (is_tup<D<decltype(x)>>::value) { if constexpr (std::tuple_size_v<D<decltype(x)>> == 0) return {[](E *) { return false; }, E()}; else return any_cur<E>(Un<Ref<List<E>>>{{std::apply([](auto... a) { auto r = mk<List<E>>(); (r->v.push_back(co<E>(a)), ...); return r; }, x)}}, L); }
    else if constexpr (requires { cur(x, L); }) return {[c = cur(x, L)](E *o) mutable { if (!c.next()) return false; *o = co<E>(c.get()); return true; }, E()};
    else __builtin_trap();
  }, u.v);
}
// Stop the program if there is anything to iterate over.
template <class X> None only_empty(X &&x, int L) {
  if constexpr (is_tup<D<X>>::value) { if (std::tuple_size_v<D<X>> > 0) dead<None>(L); }
  else if constexpr (is_push<D<X>>::value) each(x, L, [&](auto &&) -> bool { dead<None>(L); });
  else { auto c = cur(x, L); if (c.next()) dead<None>(L); }
  return {};
}
// sum() of values that are not numbers.
template <class X> Int no_sum(X &&x, int L) {
  auto c = cur(x, L); if (c.next()) fail(E_Type, concat(T_("unsupported operand type(s) for +: 'int' and '"), tpname_(c.get()), T_("'")), L);
  return Int(0);
}
// a, b = x, where x may be one of several collections.
template <class R, class U> R unpack_any(const U &u, int L) {
  constexpr size_t N = std::tuple_size_v<R>;
  if constexpr (wrapped<U>) return unpack_any<R>(plain(u), L);
  else if constexpr (is_un<U>::value) return std::visit([&](auto &&x) -> R { return unpack_any<R>(x, L); }, u.v);
  else if constexpr (is_tup<U>::value) {
    if constexpr (std::tuple_size_v<U> == N) return [&]<size_t... I>(std::index_sequence<I...>) { return R(co<std::tuple_element_t<I, R>>(std::get<I>(u))...); }(std::make_index_sequence<N>());
    else unpack_fail(N, std::tuple_size_v<U>, L);
  } else if constexpr (tup_of<U>::ok) return unpack_any<R>(u->v, L);  // a list whose length is known
  else if constexpr (requires { cur(u, L); }) {
    auto c = cur(u, L); std::vector<D<decltype(c.get())>> v;
    while (v.size() <= N && c.next()) v.push_back(c.get());
    if (v.size() != N) unpack_fail(N, v.size(), L);
    return [&]<size_t... I>(std::index_sequence<I...>) { return R(co<std::tuple_element_t<I, R>>(v[I])...); }(std::make_index_sequence<N>());
  } else fail(E_Type, concat(T_("cannot unpack non-iterable "), tpname_(u), T_(" object")), L);
}
// The same with a starred name at place S. Place K of the result gets x, or the starred list if K is past the end.
template <size_t S, size_t K, class R, class X> void rest_at(R &r, const X &x) {
  if constexpr (K < std::tuple_size_v<R>) std::get<K>(r) = co<std::tuple_element_t<K, R>>(x);
  else { auto &v = std::get<S>(r)->v; v.push_back(co<D<decltype(v[0])>>(x)); }
}
template <size_t S, size_t K, class R, class V> void rest_set(R &r, const V &v) {
  if constexpr (K != S) std::get<K>(r) = co<std::tuple_element_t<K, R>>(v[K < S ? K : v.size() - std::tuple_size_v<R> + K]);
}
template <class R, size_t S, class U> R unpack_rest(const U &u, int L) {
  constexpr size_t N = std::tuple_size_v<R>, After = N - 1 - S;
  if constexpr (wrapped<U>) return unpack_rest<R, S>(plain(u), L);
  else if constexpr (is_un<U>::value) return std::visit([&](auto &&x) -> R { return unpack_rest<R, S>(x, L); }, u.v);
  else if constexpr (tup_of<U>::ok && !is_tup<U>::value) return unpack_rest<R, S>(u->v, L);
  else {
    R r{}; auto &rest = std::get<S>(r); rest = mk<D<decltype(*rest)>>();
    using E = D<decltype(rest->v[0])>;
    auto few = [&](size_t n) { fail(E_Value, concat(T_("not enough values to unpack (expected at least "), Int(int64_t(N - 1)), T_(", got "), Int(int64_t(n)), T_(")")), L); };
    if constexpr (is_tup<U>::value) {
      constexpr size_t M = std::tuple_size_v<U>;
      if constexpr (M + 1 < N) few(M);
      else [&]<size_t... I>(std::index_sequence<I...>) { (rest_at<S, (I >= S && I < M - After) ? N : I < S ? I : I + N - M>(r, std::get<I>(u)), ...); }(std::make_index_sequence<M>());
    } else if constexpr (requires { cur(u, L); }) {
      auto c = cur(u, L); std::vector<D<decltype(c.get())>> v;
      while (c.next()) v.push_back(c.get());
      if (v.size() + 1 < N) few(v.size());
      for (size_t i = S; i < v.size() - After; ++i) rest->v.push_back(co<E>(v[i]));
      [&]<size_t... I>(std::index_sequence<I...>) { (rest_set<S, I>(r, v), ...); }(std::make_index_sequence<N>());
    } else fail(E_Type, concat(T_("cannot unpack non-iterable "), tpname_(u), T_(" object")), L);
    return r;
  }
}
template <class T> constexpr bool is_seq_ = std::is_same_v<T, Str> || is_tup<T>::value || is_vt<T>::value || seq_of<T>::ok || tup_of<T>::ok;
template <class A, class B> [[noreturn]] COLD void bad_op(const char *op, const A &a, const B &b, int L) {
  if constexpr (is_un<A>::value) std::visit([&](auto &&x) { bad_op(op, x, b, L); }, a.v);
  else if constexpr (is_un<B>::value) std::visit([&](auto &&x) { bad_op(op, a, x, L); }, b.v);
  else {
    if constexpr (is_list<A>::value || tup_of<A>::ok && !is_tup<A>::value) if (!strcmp(op, "+=")) fail(E_Type, concat(T_("'"), tpname_(b), T_("' object is not iterable")), L);
    if constexpr (is_seq_<A>) if (op[0] == '+') fail(E_Type, concat(T_("can only concatenate "), tpname_(a), T_(" (not \""), tpname_(b), T_("\") to "), tpname_(a)), L);
    if constexpr (is_seq_<A> || is_seq_<B>) if (!strcmp(op, "*") || !strcmp(op, "*=")) { constexpr bool l = is_seq_<A>; fail(E_Type, concat(T_("can't multiply sequence by non-int of type '"), l ? tpname_(b) : tpname_(a), T_("'")), L); }
    if constexpr (std::is_same_v<A, Str>) if (op[0] == '%') { if (memchr(a.p, '%', a.n)) stop("% formatting with text that is only known at run time is not supported here by the experiment", L); fail(E_Type, "not all arguments converted during string formatting", L); }
    fail(E_Type, concat(T_("unsupported operand type(s) for "), mkstr(op, strlen(op)), T_(": '"), tpname_(a), T_("' and '"), tpname_(b), T_("'")), L);
  }
  __builtin_unreachable();
}
template <class T> Str named_repr(const T &t, const char *name, std::initializer_list<const char *> fields) {
  std::string o = name; o += '('; auto f = fields.begin(); bool first = true;
  std::apply([&](auto &...x) { ((o += first ? "" : ", ", first = false, o += *f++, o += '=', o += repr_(x).s()), ...); }, t); o += ')'; return mkstr(o);
}
[[noreturn]] void slice_fail(int64_t have, int64_t want, int L) { fail(E_Value, concat(T_("attempt to assign sequence of size "), Int(have), T_(" to extended slice of size "), Int(want)), L); }
inline Str exc_arg(const PyErr &e, int L) {
  untold(e.msg);
  if (e.many > 0) stop("args of an error made with these values is not supported by the experiment", L);
  if (e.kind != E_Key) return e.msg;
  const Str &m = e.msg; if (m.n >= 2 && (m.p[0] == '\'' || m.p[0] == '"') && !memchr(m.p, '\\', m.n)) return m.sub(1, m.n - 2);
  stop("args of this KeyError is not supported by the experiment", L);
}
// params: the names that need a value; most: how many are named in all; own: 1 for a method, which also counts self.
[[noreturn]] COLD void arity_fail(const char *name, std::initializer_list<const char *> params, size_t most, size_t own, size_t given, int L) {
  size_t n = params.size(); std::string o = std::string(name) + "() ";
  if (given >= n) { o += "takes " + (n == most ? "" : "from " + std::to_string(n + own) + " to ") + std::to_string(most + own) + " positional argument" + (most + own == 1 ? "" : "s") + " but " + std::to_string(given + own) + (given + own == 1 ? " was given" : " were given"); }
  else { size_t miss = n - given; o += "missing " + std::to_string(miss) + " required positional argument" + (miss == 1 ? "" : "s") + ": "; size_t i = 0; for (auto p : params) { if (i >= given) { size_t k = i - given; if (k) o += miss == 2 ? " and " : k + 1 == miss ? ", and " : ", "; o += std::string("'") + p + "'"; } ++i; } }
  fail(E_Type, mkstr(o), L);
}
// text % values, where the text is only known at run time.
using PctArg = std::function<Str(char, const std::string &)>;
template <class T> Str pct_one(const T &x, char k, const std::string &spec, int L) {
  auto put = [&](auto &&v, char c) -> Str { return str_(fmt_(v, mkstr(spec + c), L)); };
  if constexpr (is_un<T>::value) return std::visit([&](auto &&y) { return pct_one(y, k, spec, L); }, x.v);
  else if (k == 's' || k == 'r') {
    size_t from = spec.find_first_not_of("0=<>+ #"); std::string rest = from == std::string::npos ? "" : spec.substr(from);
    if (!rest.empty() && rest[0] != '.') rest = (spec.find('<') != std::string::npos ? "<" : ">") + rest;
    Str s = k == 's' ? str_(str_(x)) : str_(repr_(x)); return rest.empty() ? s : str_(fmt_(s, mkstr(rest + "s"), L));
  } else if constexpr (is_num<T>) {
    if (strchr("diu", k)) {
      if (spec.find('.') != std::string::npos) stop("this % format is not supported by the experiment", L);
      if constexpr (std::is_same_v<T, double>) return put(int_(x, L), 'd'); else if constexpr (std::is_same_v<T, Int>) return put(x, 'd'); else return put(Int((long)(bool)x), 'd');
    }
    if (strchr("xXo", k)) {
      if constexpr (std::is_same_v<T, double>) fail(E_Type, concat(T_("%"), mkstr(std::string(1, k)), T_(" format: an integer is required, not float")), L);
      else if constexpr (std::is_same_v<T, Int>) return put(x, k); else return put(Int((long)(bool)x), k);
    }
    if (strchr("eEfFgG", k)) { if constexpr (std::is_same_v<T, Int> || std::is_same_v<T, double>) return put(x, k); else return put(Int((long)(bool)x), k); }
  } else if constexpr (std::is_same_v<T, Str> || std::is_same_v<T, None>) {
    if (strchr("diuxXo", k)) fail(E_Type, concat(T_("%"), mkstr(std::string(1, k)), strchr("diu", k) ? T_(" format: a real number is required, not ") : T_(" format: an integer is required, not "), tpname_(x)), L);
    if (strchr("eEfFgG", k)) fail(E_Type, concat(T_("must be real number, not "), tpname_(x)), L);
  }
  stop("this value in a % format is not supported by the experiment", L);
}
template <class T> PctArg pct_arg(const T &x, int L) { return [x, L](char k, const std::string &spec) { return pct_one(x, k, spec, L); }; }
inline Str pct_run(const Str &text, const std::vector<PctArg> &args, const std::function<PctArg(const Str &)> &named, bool loose, int L) {
  std::string t(text.p, text.n), o, spec; size_t i = 0, used = 0;
  while (i < t.size()) {
    if (t[i] != '%') { o += t[i++]; continue; }
    size_t from = i++; PctArg one; bool by_name = false;
    if (i < t.size() && t[i] == '(') { size_t end = t.find(')', i); if (end == std::string::npos) fail(E_Value, "incomplete format key", L); if (!named) fail(E_Type, "format requires a mapping", L); one = named(mkstr(t.substr(i + 1, end - i - 1))); by_name = true; i = end + 1; }
    std::string flags, width, prec; bool dot = false;
    while (i < t.size() && strchr("-+ 0#", t[i])) flags += t[i++];
    while (i < t.size() && isdigit((unsigned char)t[i])) width += t[i++];
    if (i < t.size() && t[i] == '.') { dot = true; ++i; while (i < t.size() && isdigit((unsigned char)t[i])) prec += t[i++]; if (prec.empty()) prec = "0"; }
    if (i < t.size() && t[i] == '*') stop("this % format is not supported by the experiment", L);
    while (i < t.size() && strchr("hlL", t[i])) ++i;
    if (i >= t.size()) fail(E_Value, "incomplete format", L);
    char k = t[i++]; if (k == '%') { if (i - from > 2) stop("this % format is not supported by the experiment", L); o += '%'; continue; }
    if (!by_name) { if (used >= args.size()) fail(E_Type, "not enough arguments for format string", L); one = args[used++]; }
    if (k == 'a' || k == 'c') stop("this % format is not supported by the experiment", L);
    if (!strchr("srdiuxXoeEfFgG", k)) { char b[80]; snprintf(b, sizeof b, "unsupported format character '%c' (0x%x) at index %zu", k, (unsigned char)k, i - 1); fail(E_Value, mkstr(b, strlen(b)), L); }
    auto has = [&](char c) { return flags.find(c) != std::string::npos; };
    spec = width.empty() ? "" : has('-') ? "<" : has('0') && k != 's' && k != 'r' ? "0=" : ">";
    spec += has('+') ? "+" : has(' ') ? " " : ""; if (has('#')) spec += '#';
    o += one(k, spec + width + (dot ? "." + prec : "")).s();
  }
  if (used < args.size() && !loose) fail(E_Type, "not all arguments converted during string formatting", L);
  return mkstr(o);
}
template <class A> Str percent_(const Str &t, const A &v, int L) {
  std::vector<PctArg> args;
  if constexpr (is_un<A>::value) return std::visit([&](auto &&y) { return percent_(t, y, L); }, v.v);
  else if constexpr (is_tup<A>::value) { std::apply([&](auto &...x) { (args.push_back(pct_arg(x, L)), ...); }, v); return pct_run(t, args, {}, false, L); }
  else if constexpr (is_vt<A>::value) { for (auto &x : v.r->v) args.push_back(pct_arg(x, L)); return pct_run(t, args, {}, false, L); }
  else if constexpr (tup_of<A>::ok) stop("this value in a % format is not supported by the experiment", L);
  else { args.push_back(pct_arg(v, L));
    if constexpr (is_dict<A>) return pct_run(t, args, [&](const Str &k) -> PctArg {
      if constexpr (requires { v->find(k); }) { auto j = v->find(k); if (j >= 0) return pct_arg(v->e[j].v, L); fail(E_Key, str_(repr_(k)), L); } else stop("this mapping in a % format is not supported by the experiment", L); }, true, L);
    else return pct_run(t, args, {}, seq_of<A>::ok, L); }
}
template <class U> Int m_count(RangeCur r, const U &y, int) {
  if constexpr (std::is_same_v<U, Int>) { bool up = r.c.v > 0; return Int((int64_t)((up ? cmp(y, r.a) >= 0 && cmp(y, r.b) < 0 : cmp(y, r.a) <= 0 && cmp(y, r.b) > 0) && cmp(mod(sub(y, r.a), r.c, 0), Int(0)) == 0)); }
  else { int64_t n = 0; while (r.next()) n += eq(r.get(), y); return Int(n); }
}
template <class U> Int m_index(RangeCur r, const U &y, int L) {
  if constexpr (std::is_same_v<U, Int>) { if (m_count(r, y, L).v) return floordiv(sub(y, r.a), r.c, L); }
  else for (int64_t i = 0; r.next(); ++i) if (eq(r.get(), y)) return Int(i);
  fail(E_Value, not_in(y, " is not in range"), L);
}
// Whether x is a set of this kind: frozen or not.
template <bool F, class T> bool frozen_is(const T &x) {
  return visit_([](const auto &y) -> bool { if constexpr (requires { y->mode; y->e[0].v; }) { if constexpr (std::is_same_v<D<decltype(y->e[0].v)>, Unit>) return (y->mode == 4) == F; } return false; }, x);
}
