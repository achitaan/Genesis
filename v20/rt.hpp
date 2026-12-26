// Runtime for the Genesis 2 experiment: Python values with static types.
#pragma once
#include <algorithm>
#include <charconv>
#include <cmath>
#include <coroutine>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <exception>
#include <functional>
#include <gmpxx.h>
#include <memory>
#include <optional>
#include <string>
#include <tuple>
#include <type_traits>
#include <sys/mman.h>
#include <ucontext.h>
#include <unistd.h>
#include <utility>
#include <variant>
#include <vector>
#include "unicode.inc"

// CHECK(P, bad): the test disappears once the compiler has proved P.
#ifdef PARANOID  // keep every test and abort if a proof was wrong
#define CHECK(P, ...) ((__VA_ARGS__) ? ((P) ? (fputs("WRONG PROOF\n", stderr), abort(), true) : true) : false)
#else
#define CHECK(P, ...) (!(P) && (__VA_ARGS__))
#endif
#define HOT inline __attribute__((always_inline))
#define COLD __attribute__((noinline, cold))
#define LIKELY(...) __builtin_expect(!!(__VA_ARGS__), 1)
#define UNLIKELY(...) __builtin_expect(!!(__VA_ARGS__), 0)

// ---------- memory: free lists for small blocks (programs are single-threaded) ----------
struct Pool {
  static constexpr size_t MAX = 512;
  static inline void *lists[MAX / 16 + 1];
  static inline char *at = nullptr, *end = nullptr;
  static HOT void *get(size_t n) {
    if (UNLIKELY(n > MAX)) return ::operator new(n);
    size_t k = (n + 15) / 16; void *p = lists[k];
    if (LIKELY(p)) { lists[k] = *(void **)p; return p; }
    return more(k * 16);
  }
  static __attribute__((noinline)) void *more(size_t n) {
    if (!n) n = 16;
    if ((size_t)(end - at) < n) { at = (char *)::operator new(1 << 18); end = at + (1 << 18); }
    void *p = at; at += n; return p;
  }
  static HOT void put(void *p, size_t n) { if (UNLIKELY(n > MAX)) return ::operator delete(p); size_t k = (n + 15) / 16; *(void **)p = lists[k]; lists[k] = p; }
};
struct Pooled {
  static void *operator new(size_t n) { return Pool::get(n); }
  static void operator delete(void *p, size_t n) { Pool::put(p, n); }
};
#ifdef PARANOID  // plain allocation lets the sanitizers see every block
template <class T> using Al = std::allocator<T>;
#else
template <class T> struct Al {
  using value_type = T;
  Al() = default;
  template <class U> Al(const Al<U> &) {}
  T *allocate(size_t n) { return (T *)Pool::get(n * sizeof(T)); }
  void deallocate(T *p, size_t n) { Pool::put(p, n * sizeof(T)); }
  template <class U> bool operator==(const Al<U> &) const { return true; }
};
#endif
template <class T> using Vec = std::vector<T, Al<T>>;

// ---------- references ----------
template <class T> struct Ref {
  T *p = nullptr;
  Ref() = default;
  explicit Ref(T *q) : p(q) { if (p) ++p->rc; }
  HOT Ref(const Ref &o) : p(o.p) { if (p) ++p->rc; }
  HOT Ref(Ref &&o) noexcept : p(o.p) { o.p = nullptr; }
  Ref &operator=(Ref o) noexcept { std::swap(p, o.p); return *this; }
  HOT ~Ref() { if (p && --p->rc == 0) gone(p); }
  static __attribute__((noinline)) void gone(T *p) { delete p; }  // apart, so that each place that lets go of a value stays small
  T *operator->() const { return p; }
  T &operator*() const { return *p; }
};
template <class T, class... A> Ref<T> mk(A &&...a) { return Ref<T>(new T(std::forward<A>(a)...)); }
// A local variable that function values share: it lives until the last of them is gone.
template <class T> struct Held { int64_t rc = 0; T v; template <class... A> explicit Held(A &&...a) : v(std::forward<A>(a)...) {} };
template <class T> struct Hold {
  Ref<Held<T>> r;
  explicit Hold(Ref<Held<T>> x) : r(std::move(x)) {}
  Hold(T &v) : r(reinterpret_cast<Held<T> *>(reinterpret_cast<char *>(&v) - offsetof(Held<T>, v))) {}  // v is in a Held
  T *get() const { return &r->v; }
  T &operator*() const { return r->v; }
};
template <class T, class... A> Hold<T> hold(A &&...a) { return Hold<T>(mk<Held<T>>(std::forward<A>(a)...)); }
template <class T> Hold<T> held_by(T &v) { return Hold<T>(v); }
// An attribute that __init__ does not set.
[[noreturn]] inline void no_attribute(int L, const char *why);
template <class T> struct Late {
  T v{};
  bool set = false;
  Late &operator=(T x) { v = std::move(x); set = true; return *this; }
  void drop(int L, const char *why) { if (!set) no_attribute(L, why); v = T{}; set = false; }
  const T &get(int L, const char *why) const { if (!set) [[unlikely]] no_attribute(L, why); return v; }
};
struct None {};
struct Unit {};  // the value of a set's entries, so that a dict of Nones stays a dict

// ---------- strings: views into shared buffers ----------
struct Buf { int64_t rc; size_t cap; bool ascii; char d[]; };
__attribute__((noinline)) inline void freebuf(Buf *b) { Pool::put(b, sizeof(Buf) + b->cap + 1); }
inline bool all_ascii(const char *p, size_t n) {
  size_t i = 0;
  for (; i + 8 <= n; i += 8) { uint64_t w; memcpy(&w, p + i, 8); if (w & 0x8080808080808080ull) return false; }
  for (; i < n; ++i) if (p[i] & 0x80) return false;
  return true;
}
struct Str {
  Buf *b = nullptr;
  const char *p = "";
  size_t n = 0;
  Str() = default;
  Str(const char *lit, size_t len) : p(lit), n(len) {}          // static storage
  Str(Buf *q, const char *s, size_t len) : b(q), p(s), n(len) { if (b) ++b->rc; }
  HOT Str(const Str &o) : b(o.b), p(o.p), n(o.n) { if (b) ++b->rc; }
  HOT Str(Str &&o) noexcept : b(o.b), p(o.p), n(o.n) { o.b = nullptr; o.p = ""; o.n = 0; }
  Str &operator=(Str o) noexcept { std::swap(b, o.b); std::swap(p, o.p); std::swap(n, o.n); return *this; }
  HOT ~Str() { if (b && --b->rc == 0) freebuf(b); }
  bool ascii() const { return (b && b->ascii) || all_ascii(p, n); }
  Str sub(size_t i, size_t len) const { return len ? Str(b, p + i, len) : Str(); }
  std::string s() const { return std::string(p, n); }
};
inline Buf *newbuf(size_t n) {
  Buf *b = (Buf *)Pool::get(sizeof(Buf) + n + 1);
  b->rc = 0; b->cap = n; b->ascii = false; b->d[n] = 0;
  return b;
}
// Copies a text that is mostly short, without a call for up to 16 bytes.
HOT void copy(char *d, const char *p, size_t n) {
  if (n > 16) memcpy(d, p, n);
  else if (n >= 8) { uint64_t a, b; memcpy(&a, p, 8); memcpy(&b, p + n - 8, 8); memcpy(d, &a, 8); memcpy(d + n - 8, &b, 8); }
  else if (n >= 4) { uint32_t a, b; memcpy(&a, p, 4); memcpy(&b, p + n - 4, 4); memcpy(d, &a, 4); memcpy(d + n - 4, &b, 4); }
  else if (n) { char a = p[0], b = p[n / 2], c = p[n - 1]; d[0] = a; d[n / 2] = b; d[n - 1] = c; }
}
inline Str mkstr(const char *p, size_t n) {
  if (!n) return Str();
  Buf *b = newbuf(n); memcpy(b->d, p, n); b->ascii = all_ascii(p, n);
  return Str(b, b->d, n);
}
inline Str mkstr(const std::string &s) { return mkstr(s.data(), s.size()); }
#define S_(x) Str(x, sizeof(x) - 1)
// A single ASCII character is a piece of this table: no buffer to count or to keep alive.
struct Ones { char d[256]; constexpr Ones() : d() { for (int i = 0; i < 128; ++i) d[2 * i] = (char)i; } };
inline constexpr Ones ONES;
HOT Str one(const Str &s, size_t i, size_t k) { return LIKELY(k == 1) ? Str(ONES.d + 2 * (unsigned char)s.p[i], 1) : s.sub(i, k); }
// Room for n more elements, at least doubling, so that many small additions stay cheap.
template <class V> HOT void room(V &v, size_t n) { if (v.capacity() < v.size() + n) v.reserve(std::max(v.size() + n, 2 * v.capacity())); }
struct Lit { const char *p; size_t n; };
#define T_(x) Lit{x, sizeof(x) - 1}

// ---------- errors ----------
struct PyErr { int kind; Str msg; int line; int many = 0; Str args{}; };  // many: 0 if msg is the only argument, -1 for none, else how many there are; args: their texts
struct Cls { Str name; bool operator==(const Cls &o) const { return name.n == o.name.n && !memcmp(name.p, o.name.p, name.n); } };  // a class used as a value
enum { E_Base, E_Exception, E_Arith, E_ZeroDiv, E_Lookup, E_Key, E_Index, E_Value, E_Type, E_Attr, E_Runtime,
       E_Recursion, E_StopIter, E_Name, E_Unbound, E_Overflow, E_Unicode, E_Assert, E_OS, E_EOF, E_Exit, E_Syntax, E_NotImpl, E_InvalidOp, E_DivZero, E_DecimalEx, E_Stats, E_NoFile, E_Interrupt, E_Csv, E_Re, E_Json, E_Perm, E_Exists, E_IsDir, E_NotDir, E_Timeout, E_Conn, E_Import, E_NoMod, E_Float, E_Memory, E_Buffer, E_Uni, E_Warn, E_UserWarn, E_DepWarn, E_RunWarn, E_GenExit, E_UniEnc, E_Frozen, E_Dead, E_User };
extern const int err_parent[];
extern const char *const err_name[];
extern const char *const own_classes[];
inline void (*at_end)() = nullptr;  // what is left to do before the program ends
struct Stop { Str msg; int line; };
// The text of an error whose values can't be shown: only a program that asks for it stops.
inline const char *const UNTOLD = "(this text is not supported by the experiment)";
template <class F> Str told_(F f) { try { return f(); } catch (Stop &) { return Str(UNTOLD, strlen(UNTOLD)); } }
// An operation that always fails here, with an error that was not worked out: only "except Exception" may take it.
[[noreturn]] COLD inline void unknown_error(int L = 0) { throw Stop{S_("the kind of this error is not known to the experiment"), L}; }
inline bool err_is(int k, int want) {
  if (UNLIKELY(k == E_Dead)) { if (want == E_Exception || want == E_Base) return true; unknown_error(); } while (k != want) { if (k == E_Base) return false; k = err_parent[k]; } return true; }
// A comparison keeps the operator that the program wrote above its line number, for the error message: < > <= >=.
enum { GT_ = 1 << 28, LE_ = 2 << 28, GE_ = 3 << 28 };
inline int line_(int L) { return L < 0 ? L : L & (GT_ - 1); }
template <class A, class B> [[noreturn]] void no_order(const A &a, const B &b, int L);
// What the experiment does not support ends the program: no except clause of the program may take it for one of its own errors.
[[noreturn]] COLD inline void stop(const char *m, int L) { throw Stop{mkstr(m, strlen(m)), line_(L)}; }
inline void untold(const Str &m) { if (UNLIKELY(m.p == UNTOLD)) throw Stop{Str("this value cannot be printed", 28), 0}; }
[[noreturn]] COLD inline void stop(Str m, int L) { throw Stop{m, line_(L)}; }
[[noreturn]] COLD inline void fail(int k, const char *m, int L) { throw PyErr{k, mkstr(m, strlen(m)), line_(L), *m ? 0 : -1}; }
[[noreturn]] COLD inline void fail(int k, Str m, int L) { throw PyErr{k, m, line_(L)}; }

// An error on its way to its handler without a C++ throw, which costs over a microsecond. A function that may end
// this way has a second version, NAME_x, whose callers look at soft_on right after the call.
inline bool soft_on = false;
inline PyErr soft_err;
COLD inline void soft(int k, Str m, int L) { soft_on = true; soft_err = PyErr{k, std::move(m), line_(L)}; }
COLD inline void soft(PyErr e) { soft_on = true; soft_err = std::move(e); }
COLD inline PyErr soft_take() { soft_on = false; return std::move(soft_err); }

// ---------- integers: 63-bit inline, GMP beyond that ----------
struct Int {
  int64_t v = 0;  // even: value*2. odd: mpz_class* | 1 (never freed)
  Int() = default;
  constexpr Int(int64_t x, bool) : v(x) {}
  template <class I, class = std::enable_if_t<std::is_integral_v<I> && !std::is_same_v<I, bool>>>
  HOT Int(I x) {
    if (LIKELY(!__builtin_mul_overflow(x, (int64_t)2, &v))) return;
    mpz_class *z = new mpz_class;
    if constexpr (std::is_signed_v<I>) mpz_set_si(z->get_mpz_t(), (long)x); else mpz_set_ui(z->get_mpz_t(), (unsigned long)x);
    v = (int64_t)z | 1;
  }
  bool small() const { return LIKELY(!(v & 1)); }
  int64_t i() const { return v >> 1; }
  mpz_class z() const { return v & 1 ? *(mpz_class *)(v ^ 1) : mpz_class((long)(v >> 1)); }
};
COLD inline Int norm(const mpz_class &z) {
  if (z.fits_slong_p()) { long x = z.get_si(); if (x >= -(1L << 62) && x < (1L << 62)) return Int(x); }
  return Int((int64_t)(new mpz_class(z)) | 1, true);
}
COLD inline Int add_big(Int a, Int b) { return norm(a.z() + b.z()); }
COLD inline Int sub_big(Int a, Int b) { return norm(a.z() - b.z()); }
COLD inline Int mul_big(Int a, Int b) { return norm(a.z() * b.z()); }
HOT Int add(Int a, Int b) { int64_t r; if (LIKELY(!((a.v | b.v) & 1) && !__builtin_add_overflow(a.v, b.v, &r))) return Int(r, true); return add_big(a, b); }
HOT Int sub(Int a, Int b) { int64_t r; if (LIKELY(!((a.v | b.v) & 1) && !__builtin_sub_overflow(a.v, b.v, &r))) return Int(r, true); return sub_big(a, b); }
HOT Int mul(Int a, Int b) { int64_t r; if (LIKELY(!((a.v | b.v) & 1) && !__builtin_mul_overflow(a.v >> 1, b.v, &r))) return Int(r, true); return mul_big(a, b); }
HOT int cmp(Int a, Int b) {
  if (LIKELY(!((a.v | b.v) & 1))) return (a.v > b.v) - (a.v < b.v);
  int c = ::cmp(a.z(), b.z()); return (c > 0) - (c < 0);
}
HOT Int neg(Int a) { return sub(Int(0), a); }
HOT Int abs_(Int a) { return a.small() ? (a.v < 0 ? neg(a) : a) : norm(abs(a.z())); }
COLD inline Int fdiv_big(Int a, Int b) { mpz_class q; mpz_fdiv_q(q.get_mpz_t(), a.z().get_mpz_t(), b.z().get_mpz_t()); return norm(q); }
COLD inline Int fmod_big(Int a, Int b) { mpz_class q; mpz_fdiv_r(q.get_mpz_t(), a.z().get_mpz_t(), b.z().get_mpz_t()); return norm(q); }
template <bool P = false> HOT Int floordiv(Int a, Int b, int L) {
  if (CHECK(P, UNLIKELY(b.v == 0))) fail(E_ZeroDiv, "integer division or modulo by zero", L);
  if (UNLIKELY((a.v | b.v) & 1)) return fdiv_big(a, b);
  int64_t x = a.v >> 1, y = b.v >> 1, q = x / y;
  if (x % y && ((x < 0) != (y < 0))) --q;
  return Int(q);
}
template <bool P = false> HOT Int mod(Int a, Int b, int L) {
  if (CHECK(P, UNLIKELY(b.v == 0))) fail(E_ZeroDiv, "integer modulo by zero", L);
  if (UNLIKELY((a.v | b.v) & 1)) return fmod_big(a, b);
  int64_t x = a.v >> 1, y = b.v >> 1, r = x % y;
  if (r && ((r < 0) != (y < 0))) r += y;
  return Int(r);
}
inline Int ipow(Int a, Int b, int L) {
  if (b.v < 0 && a.v == 0) fail(E_ZeroDiv, "0.0 cannot be raised to a negative power", L);
  if (b.v < 0) stop("negative integer powers are not supported", L);
  if (!b.small()) fail(E_Overflow, "exponent too large", L);
  mpz_class r; mpz_pow_ui(r.get_mpz_t(), a.z().get_mpz_t(), b.i()); return norm(r);
}
template <class T> T ipow_any(Int a, Int b, int L);
inline Int ipow3(Int a, Int b, Int m, int L) {
  if (m.v == 0) fail(E_Value, "pow() 3rd argument cannot be 0", L);
  mpz_class r, base = a.z(), power = b.z();
  if (b.v < 0) { if (!mpz_invert(base.get_mpz_t(), base.get_mpz_t(), m.z().get_mpz_t())) fail(E_Value, "base is not invertible for the given modulus", L); power = -power; }
  mpz_powm(r.get_mpz_t(), base.get_mpz_t(), power.get_mpz_t(), m.z().get_mpz_t());
  if (sgn(r) && sgn(m.z()) < 0) r += m.z();
  return norm(r);
}
inline Int shl(Int a, Int b, int L) {
  if (b.v < 0) fail(E_Value, "negative shift count", L);
  if (!b.small()) fail(E_Overflow, "too many digits in integer", L);
  mpz_class r; mpz_mul_2exp(r.get_mpz_t(), a.z().get_mpz_t(), b.i()); return norm(r);
}
inline Int shr(Int a, Int b, int L) {
  if (b.v < 0) fail(E_Value, "negative shift count", L);
  if (a.small()) return Int(a.i() >> (b.small() && b.i() < 63 ? b.i() : 63));
  mpz_class r; mpz_fdiv_q_2exp(r.get_mpz_t(), a.z().get_mpz_t(), b.i()); return norm(r);
}
#define BIT(NAME, OP) inline Int NAME(Int a, Int b) { if (LIKELY(!((a.v | b.v) & 1))) return Int(a.v OP b.v, true); return norm(mpz_class(a.z() OP b.z())); }
BIT(band, &) BIT(bor, |) BIT(bxor, ^)
inline Int inv(Int a) { return sub(Int(-1), a); }
inline Int isqrt_(Int a, int L) { if (a.v < 0) fail(E_Value, "isqrt() argument must be nonnegative", L); return norm(sqrt(a.z())); }
inline Int gcd_(Int a, Int b) { return norm(gcd(a.z(), b.z())); }
inline double q2d(const mpq_class &q, int L);
inline double todbl(Int a) { return a.small() ? (double)a.i() : q2d(mpq_class(a.z()), 0); }
HOT Int num(Int a) { return a; }
HOT Int num(bool a) { return Int((int64_t)a * 2, true); }
HOT double num(double a) { return a; }
template <class T> HOT double dbl(const T &a) { if constexpr (std::is_same_v<T, double>) return a; else return todbl(num(a)); }

// ---------- compound types ----------
template <class... T> struct Un { std::variant<T...> v; };
template <class... T> using Tup = std::tuple<T...>;
template <class T> struct List : Pooled { using E = T; int64_t rc = 0; Vec<T> v; List() = default; List(Vec<T> &&x) : v(std::move(x)) {} };
template <class... T> struct Rec : Pooled { int64_t rc = 0; std::tuple<T...> v; Rec(T... a) : v(std::move(a)...) {} };
template <class T> struct Vt { using E = T; Ref<List<T>> r; };
template <class T> struct Deque : Pooled { using E = T; int64_t rc = 0; std::deque<T> v; std::optional<Int> cap; };
template <class T> struct Iter { using E = T; int64_t rc = 0; std::function<bool(T *)> f; std::shared_ptr<int64_t> lines; };  // lines: how many lines a CSV reader has read
template <class T, class C> Ref<Iter<T>> iter_(C c, int L);
template <class T> struct is_iter : std::false_type {};
template <class T> struct is_iter<Ref<Iter<T>>> : std::true_type { using E = T; };
// Each function value has an identity, which copies keep: functions are equal when they are the same function.
inline uint64_t fn_ids = 0;
template <class S> struct Fn : std::function<S> { using std::function<S>::function; const char *name = "<lambda>"; uint64_t id = ++fn_ids; };
template <class F, class L> F ident(uint64_t id, L &&l) { F f(std::forward<L>(l)); f.id = id; return f; }
inline uint64_t fn_id(uint64_t h, std::initializer_list<const void *> ps) { for (auto p : ps) h = (h ^ (uint64_t)p) * 0x9e3779b97f4a7c15ull; return h | (1ull << 63); }
template <class F, class L> F named(const char *n, L &&l) { F f(std::forward<L>(l)); f.name = n; return f; }
template <class F, class L, class M> F wraps_(const M &m, L &&l) { F f(std::forward<L>(l)); f.name = m.name; return f; }
template <class T> struct is_fn : std::false_type {};
template <class S> struct is_fn<Fn<S>> : std::true_type {};
// A bool with its own storage, so vector elements are addressable.
struct Bool { bool x = false; Bool() = default; Bool(bool b) : x(b) {} operator bool() const { return x; } };
HOT Int num(Bool a) { return num(a.x); }

template <class T> struct base_of { using type = T; };  // a type that contains itself is a structure around another type
template <class T> constexpr bool wrapped = !std::is_same_v<typename base_of<T>::type, T>;
template <class T> const typename base_of<T>::type &plain(const T &x) { return x; }
template <class T> struct un_of { using type = T; };
template <class T> struct is_un : std::false_type {};
template <class... T> struct is_un<Un<T...>> : std::true_type {};
template <class T> struct is_tup : std::false_type {};
template <class... T> struct is_tup<std::tuple<T...>> : std::true_type {};
template <class T> struct is_ref : std::false_type {};
template <class T> struct is_ref<Ref<T>> : std::true_type {};
template <class T> struct is_list : std::false_type {};
template <class T> struct is_list<Ref<List<T>>> : std::true_type {};
template <class T> struct is_vt : std::false_type {};
template <class T> struct is_vt<Vt<T>> : std::true_type {};
template <class T, class U> struct in_un : std::false_type {};
template <class T, class... U> struct in_un<T, Un<U...>> : std::disjunction<std::is_same<T, U>...> {};
template <class T> constexpr bool is_num = std::is_same_v<T, Int> || std::is_same_v<T, bool> || std::is_same_v<T, Bool> || std::is_same_v<T, double>;
template <class T> using D = std::decay_t<T>;
struct Dec { Int c; int64_t e = 0; bool neg = false; };  // coefficient * 10**e
struct Frac { Int n, d = Int(1); };
template <class T> constexpr bool is_ex = std::is_same_v<T, Dec> || std::is_same_v<T, Frac>;
template <class A, class B> int cmpx(const A &a, const B &b);
inline mpq_class toq(const Dec &x); inline mpq_class toq(const Frac &x); inline Frac fromq(const mpq_class &q);
inline void put_dec(std::string &o, const Dec &x); inline void put_frac(std::string &o, const Frac &x);
struct Date { int64_t d = 1; };               // days, 0001-01-01 is 1
struct Dtm { int64_t d = 1, us = 0; int64_t z = 0; };  // and microseconds of the day; z: 0 without a time zone, else 1 + its place in ZONES
struct Zone { int64_t off; bool named; std::string name; };  // microseconds east of UTC
inline std::vector<Zone> ZONES;
inline int64_t zone_(int64_t off, bool named, std::string name) {
  for (size_t i = 0; i < ZONES.size(); ++i) if (ZONES[i].off == off && ZONES[i].named == named && ZONES[i].name == name) return i + 1;
  ZONES.push_back({off, named, name}); return ZONES.size();
}
struct Delta { int64_t d = 0, us = 0; };
template <class T> constexpr bool is_time = std::is_same_v<T, Date> || std::is_same_v<T, Dtm> || std::is_same_v<T, Delta>;
inline std::pair<int64_t, int64_t> tkey(const Date &x) { return {x.d, 0}; } inline std::pair<int64_t, int64_t> tkey(const Dtm &x) {
  if (!x.z) return {x.d, x.us}; int64_t u = x.us - ZONES[x.z - 1].off, d = x.d; if (u < 0) { u += 86400000000L; --d; } else if (u >= 86400000000L) { u -= 86400000000L; ++d; } return {d, u}; } inline std::pair<int64_t, int64_t> tkey(const Delta &x) { return {x.d, x.us}; }
template <class T> void put_time(std::string &o, const T &x, char sep); template <class T> void repr_time(std::string &o, const T &x);
inline double hash_arg(const mpq_class &q) { return q.get_d(); }

HOT Int num(const Un<Bool, Int> &a) { return std::visit([](auto &&x) { return num(x); }, a.v); }

// The same type once the names given to recursive types are removed.
template <class A, class B> constexpr bool same_plain = (wrapped<A> || wrapped<B>) && std::is_same_v<D<decltype(plain(std::declval<const A &>()))>, D<decltype(plain(std::declval<const B &>()))>>;
template <class A> constexpr bool wrapped_vt() { if constexpr (wrapped<A> && !is_un<A>::value) return is_vt<typename base_of<A>::type>::value; else return false; }
template <class A, class B> constexpr bool same_size() { if constexpr (is_tup<A>::value && is_tup<B>::value) return std::tuple_size_v<A> == std::tuple_size_v<B>; else return false; }
// Convert a value to its storage type. Every conversion here is one inference has allowed.
template <class To, class From> HOT decltype(auto) co(From &&x) {
  using F = D<From>;
  if constexpr (std::is_same_v<To, F>) return To(std::forward<From>(x));
  else if constexpr (wrapped<To> && !is_un<To>::value && !wrapped<F> && is_tup<typename base_of<To>::type>::value && is_tup<F>::value) return To(co<typename base_of<To>::type>(std::forward<From>(x)));
  else if constexpr (wrapped_vt<To>() && (is_tup<F>::value || is_vt<F>::value)) return To(co<typename base_of<To>::type>(std::forward<From>(x)));
  else if constexpr (std::is_same_v<F, None> && (std::is_same_v<To, Bool> || std::is_same_v<To, bool> || std::is_same_v<To, Int> || std::is_same_v<To, double>)) return []() -> To { stop("a value of an unexpected type is not supported by the experiment", 0); }();
  else if constexpr (std::is_same_v<To, None> && !is_un<F>::value) return []() -> None { stop("a value of an unexpected type is not supported by the experiment", 0); }();
  else if constexpr ((std::is_same_v<To, Bool> || std::is_same_v<To, bool>) && is_un<F>::value) {
    return std::visit([](auto &&y) -> To { if constexpr (std::is_same_v<D<decltype(y)>, Bool> || std::is_same_v<D<decltype(y)>, bool>) return To((bool)y); else stop("a value of an unexpected type is not supported by the experiment", 0); }, x.v); }
  else if constexpr (std::is_same_v<To, Bool> || (std::is_same_v<To, bool> && std::is_same_v<F, Bool>)) return To((bool)x);
  else if constexpr (is_un<F>::value) {
    if constexpr (is_un<To>::value) return std::visit([](auto &&y) -> To {
      if constexpr (in_un<D<decltype(y)>, To>::value) return To{y}; else return co<To>(y); }, x.v);
    else if constexpr (!in_un<To, F>::value) return std::visit([](auto &&y) -> To { if constexpr (same_plain<To, D<decltype(y)>>) return To(plain(y)); else if constexpr (is_vt<To>::value && (is_tup<D<decltype(y)>>::value || is_vt<D<decltype(y)>>::value)) return co<To>(y);
      else if constexpr (same_size<To, D<decltype(y)>>()) return co<To>(y); else stop("a value of an unexpected type is not supported by the experiment", 0); }, x.v);
    else { if (auto *p = std::get_if<To>(&x.v); LIKELY(p)) return To(*p); stop("a value of an unexpected type is not supported by the experiment", 0); }
  } else if constexpr (is_un<To>::value) {
    if constexpr (in_un<F, To>::value) return To{std::forward<From>(x)};
    else if constexpr (std::is_same_v<F, bool>) return To{Bool(x)};
    else return std::apply([&](auto... t) { To r; bool hit = false; ((void)([&] { using C = typename decltype(t)::type;
      if constexpr (same_plain<C, F>) { r.v = C(plain(x)); hit = true; }
      else if constexpr (is_tup<C>::value && is_tup<F>::value) { if constexpr (std::tuple_size_v<C> == std::tuple_size_v<F>) { r.v = co<C>(x); hit = true; } }
      else if constexpr (is_tup<C>::value && wrapped<F>) { using B = D<decltype(plain(x))>; if constexpr (is_tup<B>::value) if constexpr (std::tuple_size_v<C> == std::tuple_size_v<B>) { r.v = co<C>(plain(x)); hit = true; } }
      else if constexpr (is_vt<C>::value && (is_tup<F>::value || is_vt<F>::value)) { r.v = co<C>(x); hit = true; }
      else if constexpr (is_fn<C>::value && std::is_class_v<F> && std::is_constructible_v<C, F>) { r.v = C(x); hit = true; } }()), ...); if (!hit) stop("a value of an unexpected type is not supported by the experiment", 0); return r; },
      []<class... C>(std::type_identity<Un<C...>>) { return std::tuple<std::type_identity<C>...>{}; }(std::type_identity<typename un_of<To>::type>{}));
  } else if constexpr (is_tup<To>::value && is_tup<F>::value)
    return [&]<size_t... I>(std::index_sequence<I...>) { return To(co<std::tuple_element_t<I, To>>(std::get<I>(x))...); }(std::make_index_sequence<std::tuple_size_v<To>>{});
  else if constexpr (is_tup<To>::value && wrapped<F> && is_tup<D<decltype(plain(x))>>::value) return co<To>(plain(x));
  else if constexpr (is_vt<To>::value && is_tup<F>::value) {
    auto l = mk<List<typename To::E>>(); std::apply([&](auto &&...a) { (l->v.push_back(co<typename To::E>(a)), ...); }, x); return To{l};
  } else if constexpr (is_vt<To>::value && is_vt<F>::value) {
    auto l = mk<List<typename To::E>>(); for (auto &a : x.r->v) l->v.push_back(co<typename To::E>(a)); return To{l};
  } else if constexpr (std::is_same_v<F, None> && !std::is_constructible_v<To, From>) return []() -> To { stop("a value of an unexpected type is not supported by the experiment", 0); }();  // from an always empty collection
  else if constexpr (is_iter<To>::value && requires { x.next(); x.get(); }) return iter_<typename is_iter<To>::E>(x, 0);
  else if constexpr (std::is_constructible_v<To, From &&>) return To(std::forward<From>(x));
  else return []() -> To { stop("a value of an unexpected type is not supported by the experiment", 0); }();
}
template <class F, class T> decltype(auto) visit_(F &&f, T &&x) { if constexpr (requires { std::visit(f, x.v); }) return std::visit(f, x.v); else return f(x); }
template <class K, class F> bool any_class(const K &k, F f) {
  if constexpr (std::is_same_v<K, Cls>) return f(k);
  else if constexpr (requires { std::visit([](auto &&) {}, k.v); }) return std::visit([&](auto &&y) { return any_class(y, f); }, k.v);
  else if constexpr (requires { std::tuple_size<K>::value; }) return std::apply([&](auto &&...y) { return (any_class(y, f) || ...); }, k);
  else { for (auto &y : k.r->v) if (any_class(y, f)) return true; return false; }
}
inline Str fn_name(const char *s) { return mkstr(s, strlen(s)); }
// Narrow to a subset of the possible types, or raise TypeError.
template <class T> Str tpname_(const T &x);
template <class A, class B> [[noreturn]] void bad_op(const char *op, const A &a, const B &b, int L);
template <class Y> [[noreturn]] void wrong_(int kind, const char *m, const Y &y, int L);
// The same type, except that in one of them a part that contains itself is written as the structure around it.
template <class A, class B> struct alike_ : std::bool_constant<std::is_same_v<A, B> || same_plain<A, B> || std::is_same_v<typename un_of<A>::type, typename un_of<B>::type>> {};
template <class... A, class... B> requires(sizeof...(A) == sizeof...(B) && !std::is_same_v<std::tuple<A...>, std::tuple<B...>>) struct alike_<std::tuple<A...>, std::tuple<B...>> : std::bool_constant<(alike_<A, B>::value && ...)> {};
template <class A, class B> constexpr bool alike = alike_<A, B>::value;
template <class To, class F> HOT bool fits(const F &x) {
  if constexpr (std::is_same_v<To, F>) return true;
  else if constexpr (std::is_same_v<F, None>) return false;
  else if constexpr (wrapped<F>) return fits<To>(plain(x));
  else if constexpr (!is_un<F>::value) return same_plain<F, To> || in_un<F, To>::value;
  else return std::visit([&](auto &&y) -> bool {
    using Y = D<decltype(y)>;
    if constexpr (alike<Y, To> || in_un<Y, To>::value) return true;
    else if constexpr (wrapped<Y> || same_plain<Y, To>) return fits<To>(plain(y));
    else return requires { requires D<decltype(*y)>::also_plain; requires std::is_same_v<D<decltype(y->m_value)>, To> || in_un<D<decltype(y->m_value)>, To>::value; };
  }, x.v);
}
// A function called with a list of values believes the annotations of its parameters: these types are not meant for this one.
template <class... No, class F> HOT void not_meant(const F &x, int L) {
  std::visit([&](auto &&y) { if constexpr ((std::is_same_v<D<decltype(y)>, No> || ...)) stop("a value given with * does not have the type that the parameter's annotation says, which the experiment does not support", L); }, x.v);
}
template <class To, class F> HOT To want(const F &x, int L, int kind = E_Type, const char *why = "unsupported operand type") {
  if constexpr (std::is_same_v<To, F>) return x;
  else if constexpr (std::is_same_v<F, None>) wrong_(kind, why, x, L);
  else if constexpr (wrapped<F>) return want<To>(plain(x), L, kind, why);
  else if constexpr (!is_un<F>::value) { if constexpr (same_plain<F, To> || in_un<F, To>::value) return co<To>(x); else wrong_(kind, why, x, L); }
  else return std::visit([&](auto &&y) -> To {
    using Y = D<decltype(y)>;
    if constexpr (alike<Y, To> || in_un<Y, To>::value) return co<To>(y);
    else if constexpr (wrapped<Y> || same_plain<Y, To>) return want<To>(plain(y), L, kind, why);
    else if constexpr (requires { requires D<decltype(*y)>::also_plain; requires std::is_same_v<D<decltype(y->m_value)>, To> || in_un<D<decltype(y->m_value)>, To>::value; }) return co<To>(y->m_value);
    else wrong_(kind, why, y, L);
  }, x.v);
}

template <class To, class F> To or_empty(const F &x) {
  if constexpr (std::is_same_v<To, F>) return x;
  else { auto p = std::get_if<To>(&x.v); return p ? *p : mk<D<decltype(*std::declval<To>())>>(); }
}

// ---------- truth, equality, order, hash ----------
template <class K, class V> struct Dict;
template <class T> bool truth(const T &x);
// An operator method that returns NotImplemented raises this instead; the operator then asks the other side.
inline bool is_declined(const PyErr &e) { return e.kind == E_Type && e.msg.n == 9 && e.msg.p[0] == 1; }
template <class R, class F, class G> R ask_(F &&f, G &&g) {
  using X = D<decltype(f())>; using Y = D<decltype(g())>; constexpr bool none = std::is_same_v<R, None> || in_un<None, R>::value;
  try { if constexpr (std::is_same_v<X, None> && !none) f(); else return co<R>(f()); } catch (PyErr &e) { if (!is_declined(e)) throw; }
  if constexpr (std::is_same_v<Y, None> && !none) { g(); __builtin_trap(); } else return co<R>(g());
}
inline bool DECLINED = false;  // an __eq__ has just returned NotImplemented
inline bool declined() { DECLINED = true; return false; }
template <class A, class B> bool eq(const A &a, const B &b);
template <class A, class B> bool lt(const A &a, const B &b, int L);
template <class A, class B> bool le(const A &a, const B &b, int L);
template <class R> HOT bool ref_truth(const Ref<R> &r) {
  if constexpr (requires { r->v.empty(); }) return !r->v.empty();
  else if constexpr (requires { r->live; }) return r->live != 0;
  else return true;
}
template <class T> HOT bool truth(const T &x) {
  if constexpr (wrapped<T>) return truth(plain(x)); else
  if constexpr (requires { x->also_plain; }) return truth(x->m_value); else
  if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) return x;
  else if constexpr (std::is_same_v<T, Int>) return x.v != 0;
  else if constexpr (std::is_same_v<T, double>) return x != 0;
  else if constexpr (is_ex<T>) return cmpx(x, Int(0)) != 0;
  else if constexpr (requires { x->z_truth(); }) return x->z_truth();
  else if constexpr (std::is_same_v<T, Delta>) return x.d || x.us;
  else if constexpr (std::is_same_v<T, Str>) return x.n != 0;
  else if constexpr (std::is_same_v<T, None>) return false;
  else if constexpr (is_un<T>::value) return std::visit([](auto &&y) { return truth(y); }, x.v);
  else if constexpr (is_tup<T>::value) return std::tuple_size_v<T> != 0;
  else if constexpr (is_vt<T>::value) return !x.r->v.empty();
  else if constexpr (is_ref<T>::value) return ref_truth(x);
  else if constexpr (requires { x.empty(); }) return !x.empty();
  else return true;
}
template <class T> constexpr bool enumish = false;
template <class T> constexpr bool enumish<Ref<T>> = requires { T::also_plain; };  // a member of IntEnum and similar
template <class T> decltype(auto) bare(const T &x) { if constexpr (enumish<T>) return (x->m_value); else return (x); }
template <class T> struct seq_of { static constexpr bool ok = false; };
template <class T> struct seq_of<Ref<List<T>>> { static constexpr bool ok = true; static auto &get(const Ref<List<T>> &r) { return r->v; } };
template <class T> struct seq_of<Ref<Deque<T>>> { static constexpr bool ok = true; static auto &get(const Ref<Deque<T>> &r) { return r->v; } };
template <class T> struct seq_of<Vt<T>> { static constexpr bool ok = true; static auto &get(const Vt<T> &r) { return r.r->v; } };
template <class T> struct tup_of { static constexpr bool ok = false; };
template <class... T> struct tup_of<std::tuple<T...>> { static constexpr bool ok = true; static constexpr size_t n = sizeof...(T); static auto &get(const std::tuple<T...> &t) { return t; } };
template <class... T> struct tup_of<Ref<Rec<T...>>> { static constexpr bool ok = true; static constexpr size_t n = sizeof...(T); static auto &get(const Ref<Rec<T...>> &t) { return t->v; } };
template <class T> struct is_table : std::false_type {};
template <class K, class V> struct is_table<Ref<Dict<K, V>>> : std::true_type {};
template <class T> constexpr bool is_dict = false;
template <class K, class V> constexpr bool is_dict<Ref<Dict<K, V>>> = !std::is_same_v<V, Unit>;
template <class T> constexpr bool is_counter = false;
template <class K, class V> constexpr bool is_counter<Ref<Dict<K, V>>> = std::is_constructible_v<V, Int>;
template <class T> bool cnt_le(const T &a, const T &b, int L);

struct RangeCur;
bool range_eq(const RangeCur &a, const RangeCur &b);
uint64_t hash_(const RangeCur &r);
template <size_t I, class A, class B> bool tup_eq(const A &a, const B &b) {
  if constexpr (I == std::tuple_size_v<A>) return true; else return eq(std::get<I>(a), std::get<I>(b)) && tup_eq<I + 1>(a, b);
}
template <class A, class B> HOT bool eq(const A &a, const B &b) {
  if constexpr (wrapped<A> || wrapped<B>) return eq(plain(a), plain(b)); else
  if constexpr (enumish<A> || enumish<B>) return eq(bare(a), bare(b)); else
  if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return eq(x, b); }, a.v);
  else if constexpr (is_un<B>::value) return std::visit([&](auto &&x) { return eq(a, x); }, b.v);
  else if constexpr (is_ex<A> || is_ex<B>) { if constexpr ((is_ex<A> || is_num<A>) && (is_ex<B> || is_num<B>)) return cmpx(a, b) == 0; else return false; }
  else if constexpr (std::is_same_v<A, Cls> && std::is_same_v<B, Cls>) return a == b;
  else if constexpr (is_fn<A>::value && std::is_same_v<A, B>) return a.id == b.id;
  else if constexpr (is_time<A> && std::is_same_v<A, B>) { if constexpr (std::is_same_v<A, Dtm>) if (!a.z != !b.z) return false; return tkey(a) == tkey(b); }
  else if constexpr (std::is_same_v<A, RangeCur> && std::is_same_v<B, RangeCur>) return range_eq(a, b);
  else if constexpr (is_num<A> && is_num<B>) {
    if constexpr (std::is_same_v<A, double> || std::is_same_v<B, double>) return dbl(a) == dbl(b);
    else { Int x = num(a), y = num(b); return x.v == y.v || (UNLIKELY(x.v & y.v & 1) && cmp(x, y) == 0); }
  } else if constexpr (std::is_same_v<A, Str> && std::is_same_v<B, Str>) return a.n == b.n && (a.p == b.p || memcmp(a.p, b.p, a.n) == 0);
  else if constexpr ((std::is_same_v<A, None> && std::is_same_v<B, None>) || (std::is_same_v<A, Unit> && std::is_same_v<B, Unit>)) return true;
  else if constexpr (tup_of<A>::ok && tup_of<B>::ok && is_tup<A>::value == is_tup<B>::value) {
    if constexpr (tup_of<A>::n != tup_of<B>::n) return false; else return tup_eq<0>(tup_of<A>::get(a), tup_of<B>::get(b));
  } else if constexpr (seq_of<A>::ok && seq_of<B>::ok && (std::is_same_v<A, B> || (is_vt<A>::value && is_vt<B>::value) || (is_list<A>::value && is_list<B>::value))) {
    auto &x = seq_of<A>::get(a); auto &y = seq_of<B>::get(b);
    if (x.size() != y.size()) return false;
    for (size_t i = 0; i < x.size(); ++i) if (!eq(x[i], y[i])) return false;
    return true;
  } else if constexpr (is_table<A>::value && is_table<B>::value) {
    if constexpr (is_counter<A> && std::is_same_v<A, B>) if (a->mode == 2 && b->mode == 2) return cnt_le(a, b, 0) && cnt_le(b, a, 0);
    return a->same(*b);
  }
  else if constexpr (is_tup<B>::value && requires { a->z_tuple(); }) return eq(a->z_tuple(), b);
  else if constexpr (is_tup<A>::value && requires { b->z_tuple(); }) return eq(a, b->z_tuple());
  else if constexpr (is_ref<A>::value && std::is_same_v<A, B>) { if constexpr (requires { a->z_eq(b); }) return a.p == b.p || a->z_eq(b); else return a.p == b.p; }
  else if constexpr (requires { a->z_eq(b); b->z_eq(a); }) {  // the method of a derived class goes first; the other one is only asked after NotImplemented
    auto ask = [](const auto &x, const auto &y) { if constexpr (requires { x->m_unsure(); }) { DECLINED = false; bool r = x->z_eq(y); return r || !std::exchange(DECLINED, false) ? r : y->z_eq(x); } else return x->z_eq(y); };
    if constexpr (requires { a.p->cid; b.p->cid; }) { if constexpr (std::remove_pointer_t<D<decltype(b.p)>>::kin(std::remove_pointer_t<D<decltype(a.p)>>::cid)) return ask(b, a); else return ask(a, b); }
    else return ask(a, b);
  }
  else if constexpr (requires { a->z_eq(b); }) return a->z_eq(b);
  else if constexpr (requires { b->z_eq(a); }) return b->z_eq(a);
  else return false;
}
template <class A, class B> HOT bool lt(const A &a, const B &b, int L);
template <size_t I, class A, class B> HOT bool tup_lt(const A &a, const B &b, int L) {
  constexpr size_t n = std::tuple_size_v<A>, m = std::tuple_size_v<B>;
  if constexpr (I == n) return n < m;
  else if constexpr (I == m) return false;
  else {
    auto &x = std::get<I>(a); auto &y = std::get<I>(b);
    if constexpr (std::is_same_v<D<decltype(x)>, Int> && std::is_same_v<D<decltype(y)>, Int>) { int c = cmp(x, y); if (c) return c < 0; }
    else if constexpr (std::is_same_v<D<decltype(x)>, Str> && std::is_same_v<D<decltype(y)>, Str>) {
      size_t k = std::min(x.n, y.n); int c = memcmp(x.p, y.p, k); if (c) return c < 0; if (x.n != y.n) return x.n < y.n;
    } else if (!eq(x, y)) return lt(x, y, L);
    return tup_lt<I + 1>(a, b, L);
  }
}
template <class A, class B> HOT bool lt(const A &a, const B &b, int L) {
  if constexpr (wrapped<A> || wrapped<B>) return lt(plain(a), plain(b), L); else
  if constexpr (enumish<A> || enumish<B>) return lt(bare(a), bare(b), L); else
  if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return lt(x, b, L); }, a.v);
  else if constexpr (is_un<B>::value) return std::visit([&](auto &&x) { return lt(a, x, L); }, b.v);
  else if constexpr (is_time<A> && std::is_same_v<A, B>) { if constexpr (std::is_same_v<A, Dtm>) if (!a.z != !b.z) fail(E_Type, "can't compare offset-naive and offset-aware datetimes", L); return tkey(a) < tkey(b); }
  else if constexpr (is_ex<A> || is_ex<B>) { if constexpr ((is_ex<A> || is_num<A>) && (is_ex<B> || is_num<B>)) return cmpx(a, b) == -1; else no_order(a, b, L); }
  else if constexpr (is_num<A> && is_num<B>) {
    if constexpr (std::is_same_v<A, double> || std::is_same_v<B, double>) return dbl(a) < dbl(b);
    else return cmp(num(a), num(b)) < 0;
  } else if constexpr (std::is_same_v<A, Str> && std::is_same_v<B, Str>) {
    int c = memcmp(a.p, b.p, std::min(a.n, b.n)); return c ? c < 0 : a.n < b.n;
  } else if constexpr (tup_of<A>::ok && tup_of<B>::ok && is_tup<A>::value == is_tup<B>::value) return tup_lt<0>(tup_of<A>::get(a), tup_of<B>::get(b), L);
  else if constexpr (seq_of<A>::ok && seq_of<B>::ok) {
    auto &x = seq_of<A>::get(a); auto &y = seq_of<B>::get(b);
    for (size_t i = 0; i < x.size() && i < y.size(); ++i) if (!eq(x[i], y[i])) return lt(x[i], y[i], L);
    return x.size() < y.size();
  } else if constexpr (is_table<A>::value && std::is_same_v<A, B>) {
    if constexpr (is_counter<A>) if (a->mode == 2) return cnt_le(a, b, L) && !cnt_le(b, a, L);
    if constexpr (is_dict<A>) no_order(a, b, L);
    else return a->live < b->live && a->subset(*b);
  }
  else if constexpr (requires { a->z_lt(b); }) { if constexpr (requires { a->m_unsure_lt(); }) try { return a->z_lt(b); } catch (PyErr &e) { if (!is_declined(e)) throw; no_order(a, b, L); } else return a->z_lt(b); }
  else no_order(a, b, L);
}
template <class A, class B> HOT bool le(const A &a, const B &b, int L) {
  if constexpr (enumish<A> || enumish<B>) return le(bare(a), bare(b), L); else
  if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return le(x, b, L); }, a.v);
  else if constexpr (is_un<B>::value) return std::visit([&](auto &&x) { return le(a, x, L); }, b.v);
  else if constexpr (std::is_same_v<A, None> || std::is_same_v<B, None> || std::is_same_v<A, Cls>) no_order(a, b, L);
  else if constexpr (is_num<A> && is_num<B>) {
    if constexpr (std::is_same_v<A, double> || std::is_same_v<B, double>) return dbl(a) <= dbl(b); else return cmp(num(a), num(b)) <= 0;
  } else if constexpr (is_table<A>::value && std::is_same_v<A, B>) {
    if constexpr (is_counter<A>) if (a->mode == 2) return cnt_le(a, b, L);
    if constexpr (is_dict<A>) no_order(a, b, L);
    else return a->subset(*b);
  }
  else return eq(a, b) || lt(a, b, L);
}
HOT uint64_t mix(uint64_t x) { unsigned __int128 r = (unsigned __int128)(x ^ 0x9e3779b97f4a7c15ull) * 0xa0761d6478bd642full; return (uint64_t)r ^ (uint64_t)(r >> 64); }
HOT uint64_t hash_(Int a) { return a.small() ? mix(a.v) : mix(mpz_fdiv_ui(a.z().get_mpz_t(), 4294967291ul) + 77); }
HOT uint64_t hash_(bool a) { return hash_(num(a)); }
HOT uint64_t hash_(Bool a) { return hash_(num(a)); }
inline uint64_t hash_(double a) { if (a == std::floor(a) && std::fabs(a) < 1e18) return hash_(Int((int64_t)a)); uint64_t w; memcpy(&w, &a, 8); return mix(w); }
HOT uint64_t hash_(None) { return 12345; }
inline uint64_t hash_(const Frac &a) { return cmp(a.d, Int(1)) == 0 ? hash_(a.n) : hash_(hash_arg(toq(a))); }
template <class T> requires(is_time<T>) uint64_t hash_(const T &a) { return mix(tkey(a).first * 0x9e3779b97f4a7c15ull ^ tkey(a).second); }
inline uint64_t hash_(const Dec &a) { return hash_(fromq(toq(a))); }
HOT uint64_t hash_(const Str &s) {
  uint64_t h = s.n * 0x9e3779b97f4a7c15ull, w = 0; const char *p = s.p; size_t n = s.n;
  if (n >= 8) { for (size_t i = 0; i + 8 < n; i += 8) { memcpy(&w, p + i, 8); h = mix(h ^ w); } memcpy(&w, p + n - 8, 8); }  // the last part may overlap the one before
  else if (n >= 4) { uint32_t a, b; memcpy(&a, p, 4); memcpy(&b, p + n - 4, 4); w = (uint64_t)a << 32 | b; }
  else if (n) w = (uint64_t)(unsigned char)p[0] << 16 | (uint64_t)(unsigned char)p[n / 2] << 8 | (unsigned char)p[n - 1];
  return mix(h ^ w);
}
inline uint64_t hash_(const Cls &c) { return hash_(c.name); }
template <class... T> uint64_t hash_(const std::tuple<T...> &t);
template <class S> uint64_t hash_(const Fn<S> &f) { return mix(f.id); }
template <class T> uint64_t hash_(const Vt<T> &t);
template <class... T> uint64_t hash_(const Un<T...> &u) { return std::visit([](auto &&x) { return hash_(x); }, u.v); }
template <class T> uint64_t hash_(const Ref<T> &r) { if constexpr (enumish<Ref<T>>) return hash_(r->m_value); else if constexpr (requires { r->z_hash(); }) return r->z_hash(); else if constexpr (is_table<Ref<T>>::value) {
    if constexpr (requires { requires std::is_same_v<D<decltype(r->e[0].v)>, Unit>; }) {
      // The same items give the same hash in whatever order they were added.
      if (r->mode == 4) { uint64_t h = r->live * 0x9e3779b97f4a7c15ull; for (auto &x : r->e) if (x.on) h += mix(x.h ^ 0x517cc1b727220a95ull); return mix(h); }
      fail(E_Type, "unhashable type: 'set'", 0);
    } else fail(E_Type, "unhashable type: 'dict'", 0); }
  else if constexpr (is_list<Ref<T>>::value) fail(E_Type, "unhashable type: 'list'", 0);
  else if constexpr (requires { r->cap; }) fail(E_Type, "unhashable type: 'collections.deque'", 0);
  else if constexpr (requires { std::tuple_size<D<decltype(r->v)>>::value; }) fail(E_Type, "unhashable type: 'list'", 0);  // a list whose length is known
  else return mix((uint64_t)r.p); }
template <class... T> HOT uint64_t hash_(const std::tuple<T...> &t) {
  uint64_t h = 7; std::apply([&](auto &&...a) { ((h = h * 0x9e3779b97f4a7c15ull + hash_(a)), ...); }, t); return mix(h);
}
template <class T> uint64_t hash_(const Vt<T> &t) { uint64_t h = 7; for (auto &a : t.r->v) h = h * 0x9e3779b97f4a7c15ull + hash_(a); return mix(h); }

// ---------- insertion-ordered hash table; a set is Dict<T, Unit> ----------
template <class K, class V> struct Dict : Pooled {
  struct Ent { uint64_t h; K k; [[no_unique_address]] V v; bool on; };
  int64_t rc = 0;
  Vec<Ent> e;
  Vec<int32_t> tab;
  size_t live = 0, first = 0, used = 0;  // used: slots taken, including deleted ones
  int mode = 0;  // 1: defaultdict, 2: Counter, 3: OrderedDict, 4: frozenset
  std::function<V()> make;
  int64_t find(const K &k, uint64_t h) const {
    if (tab.empty()) return -1;
    size_t m = tab.size() - 1;
    for (size_t i = h & m;; i = (i + 1) & m) {
      int32_t t = tab[i];
      if (t == -1) return -1;
      if (t >= 0 && e[t].h == h && eq(e[t].k, k)) return t;
    }
  }
  int64_t find(const K &k) const { return find(k, hash_(k)); }
  void rebuild() {
    if (live != e.size()) {
      size_t j = 0;
      for (size_t i = 0; i < e.size(); ++i) if (e[i].on) { if (i != j) e[j] = std::move(e[i]); ++j; }
      e.erase(e.begin() + j, e.end());
    }
    first = 0;
    size_t n = 8; while (n < live * 3 + 3) n *= 2;
    tab.assign(n, -1); used = 0;
    for (size_t i = 0; i < e.size(); ++i) place(e[i].h, i);
  }
  void place(uint64_t h, size_t t) { size_t m = tab.size() - 1, i = h & m; while (tab[i] != -1) i = (i + 1) & m; tab[i] = t; ++used; }
  V &insert(const K &k, uint64_t h, V v) {
    if ((used + 1) * 3 > tab.size() * 2) rebuild();
    place(h, e.size()); e.push_back(Ent{h, k, std::move(v), true}); ++live;
    return e.back().v;
  }
  void set(const K &k, V v) { uint64_t h = hash_(k); int64_t i = find(k, h); if (i >= 0) e[i].v = std::move(v); else insert(k, h, std::move(v)); }
  bool has(const K &k) const { return find(k) >= 0; }
  bool erase(const K &k) { int64_t i = find(k); if (i < 0) return false; drop(i); return true; }
  void drop(size_t i) {
    size_t m = tab.size() - 1, s = e[i].h & m; while (tab[s] != (int32_t)i) s = (s + 1) & m;
    tab[s] = -2; e[i].on = false; e[i].k = K(); e[i].v = V(); --live;
    if (i == first) while (first < e.size() && !e[first].on) ++first;
    while (!e.empty() && !e.back().on && first < e.size()) e.pop_back();
    if (!live) clear();
  }
  void clear() { e.clear(); tab.clear(); live = first = used = 0; }
  bool subset(const Dict &o) const { for (auto &x : e) if (x.on && o.find(x.k, x.h) < 0) return false; return true; }
  bool same(const Dict &o) const {
    if (live != o.live) return false;
    for (auto &x : e) if (x.on) { int64_t i = o.find(x.k, x.h); if (i < 0 || !eq(x.v, o.e[i].v)) return false; }
    return true;
  }
  template <class A, class B> bool same(const Dict<A, B> &) const { return false; }
};
template <class T> using Set = Dict<T, Unit>;
// Counters are compared by their counts, and a missing one is zero.
template <class T> bool cnt_le(const T &a, const T &b, int L) {
  using V = D<decltype(a->e[0].v)>; const V zero(Int(0));
  for (auto &x : a->e) if (x.on) { int64_t i = b->find(x.k, x.h); if (!le(x.v, i < 0 ? zero : b->e[i].v, L)) return false; }
  for (auto &x : b->e) if (x.on && a->find(x.k, x.h) < 0 && !le(zero, x.v, L)) return false;
  return true;
}

// ---------- UTF-8 ----------
inline size_t u8len(unsigned char c) { return c < 0x80 ? 1 : c < 0xe0 ? 2 : c < 0xf0 ? 3 : 4; }
inline uint32_t u8get(const char *p, size_t &i) {
  unsigned char c = p[i]; size_t n = u8len(c); uint32_t r = n == 1 ? c : n == 2 ? c & 31 : n == 3 ? c & 15 : c & 7;
  for (size_t k = 1; k < n; ++k) r = r << 6 | (p[i + k] & 63);
  i += n; return r;
}
inline void u8put(std::string &o, uint32_t c) {
  if (c < 0x80) o += (char)c;
  else if (c < 0x800) { o += (char)(0xc0 | c >> 6); o += (char)(0x80 | (c & 63)); }
  else if (c < 0x10000) { o += (char)(0xe0 | c >> 12); o += (char)(0x80 | (c >> 6 & 63)); o += (char)(0x80 | (c & 63)); }
  else { o += (char)(0xf0 | c >> 18); o += (char)(0x80 | (c >> 12 & 63)); o += (char)(0x80 | (c >> 6 & 63)); o += (char)(0x80 | (c & 63)); }
}
template <size_t N> bool in_ranges(const uint32_t (&r)[N][2], uint32_t c) {
  size_t a = 0, b = N; while (a < b) { size_t m = (a + b) / 2; if (c > r[m][1]) a = m + 1; else if (c < r[m][0]) b = m; else return true; } return false;
}
inline bool sp(unsigned char c) { return c == ' ' || (c >= 9 && c <= 13) || (c >= 0x1c && c <= 0x1f); }
inline size_t slen(const Str &s) { if (s.ascii()) return s.n; size_t k = 0; for (size_t i = 0; i < s.n; ++i) k += (s.p[i] & 0xc0) != 0x80; return k; }
inline size_t bytepos(const Str &s, size_t cp) { size_t i = 0; while (cp-- && i < s.n) i += u8len(s.p[i]); return i; }

// ---------- length and indexing ----------
template <class T> HOT int64_t len_(const T &x) {
  if constexpr (std::is_same_v<T, Str>) return slen(x);
  else if constexpr (is_vt<T>::value) return x.r->v.size();
  else if constexpr (is_table<T>::value) return x->live;
  else if constexpr (tup_of<T>::ok) return tup_of<T>::n;
  else return x->v.size();
}
template <bool P> HOT size_t norm_idx(Int i, size_t n, int L, const char *what) {
  int64_t k = i.i(); if (k < 0) k += n;
  if (CHECK(P, UNLIKELY((uint64_t)k >= n || !i.small()))) fail(E_Index, what, L);
  return k;
}
template <bool P = false, class T> HOT T &idx(const Ref<List<T>> &x, Int i, int L) { return x->v[norm_idx<P>(i, x->v.size(), L, "list index out of range")]; }
template <bool P = false, class T> HOT T &idx(const Ref<Deque<T>> &x, Int i, int L) { return x->v[norm_idx<P>(i, x->v.size(), L, "deque index out of range")]; }
template <bool P = false, class T> HOT T &idx(const Vt<T> &x, Int i, int L) { return x.r->v[norm_idx<P>(i, x.r->v.size(), L, "tuple index out of range")]; }
template <bool P = false> inline Str idx(const Str &x, Int i, int L) {
  if (x.ascii()) return one(x, norm_idx<P>(i, x.n, L, "string index out of range"), 1);
  size_t k = bytepos(x, norm_idx<P>(i, slen(x), L, "string index out of range")); return one(x, k, u8len(x.p[k]));
}
template <class T> Str repr_(const T &x);
// The text of a value in an error. A named tuple does not know its class here, so its text can be shown but not used.
inline bool tuples_named = false;
template <class T> Str told_repr(const T &x) { if constexpr (is_tup<T>::value || is_vt<T>::value || is_un<T>::value) if (tuples_named && (!is_un<T>::value || repr_(x).p[0] == '(')) return Str(UNTOLD, strlen(UNTOLD)); return repr_(x); }
template <class T> [[noreturn]] COLD void key_fail(const T &k, int L) { fail(E_Key, told_repr(k), L); }
// What a Counter holds for a missing key.
template <class V> V zero_() { if constexpr (std::is_constructible_v<V, Int>) return V(Int(0)); else return V(); }
template <bool P = false, class K, class V> HOT V &idx(const Ref<Dict<K, V>> &x, const K &k, int L) {
  uint64_t h = hash_(k); int64_t i = x->find(k, h);
  if (CHECK(P, UNLIKELY(i < 0))) {
    if (x->mode == 1) return x->insert(k, h, x->make());
    if (x->mode == 2) { static V zero; zero = zero_<V>(); return zero; }
    key_fail(k, L);
  }
  return x->e[i].v;
}
template <size_t I, class... T> HOT auto &at(const std::tuple<T...> &t) { return std::get<I>(t); }
template <size_t I, class... T> HOT auto &at(const Ref<Rec<T...>> &t) { return std::get<I>(t->v); }
template <class K, class V> HOT V &slot(const Ref<Dict<K, V>> &x, const K &k) {
  uint64_t h = hash_(k); int64_t i = x->find(k, h); return i >= 0 ? x->e[i].v : x->insert(k, h, V());
}
using OI = std::optional<Int>;
inline bool slice_(OI a, OI b, OI c, int64_t n, int64_t &s, int64_t &e, int64_t &st, int L) {
  auto clampi = [](Int x) { return x.small() ? x.i() : (sgn(x.z()) < 0 ? INT64_MIN / 4 : INT64_MAX / 4); };
  st = c ? clampi(*c) : 1; if (!st) fail(E_Value, "slice step cannot be zero", L);
  auto fix = [&](OI x, int64_t d) { if (!x) return d; int64_t k = clampi(*x); if (k < 0) { k += n; if (k < 0) k = st < 0 ? -1 : 0; } else if (k >= n) k = st < 0 ? n - 1 : n; return k; };
  s = fix(a, st < 0 ? n - 1 : 0); e = fix(b, st < 0 ? -1 : n); return st == 1;
}
template <class C> C slice_vec(const C &v, OI a, OI b, OI c, int L) {
  int64_t s, e, st; C r;
  if (slice_(a, b, c, v.size(), s, e, st, L)) { if (s < e) r.assign(v.begin() + s, v.begin() + e); }
  else for (int64_t i = s; st > 0 ? i < e : i > e; i += st) r.push_back(v[i]);
  return r;
}
template <class T> Ref<List<T>> slice(const Ref<List<T>> &x, OI a, OI b, OI c, int L) { return mk<List<T>>(slice_vec(x->v, a, b, c, L)); }
template <class T> Vt<T> slice(const Vt<T> &x, OI a, OI b, OI c, int L) { return Vt<T>{mk<List<T>>(slice_vec(x.r->v, a, b, c, L))}; }
inline Str slice_any(const Str &x, OI a, OI b, OI c, int L) {
  int64_t s, e, st; bool as = x.ascii();
  if (slice_(a, b, c, as ? x.n : slen(x), s, e, st, L)) {
    if (s >= e) return Str();
    if (as) return x.sub(s, e - s);
    size_t i = bytepos(x, s), j = bytepos(x, e); return x.sub(i, j - i);
  }
  std::string o; Vec<Str> cs; size_t i = 0;
  if (!as) while (i < x.n) { size_t k = u8len(x.p[i]); cs.push_back(x.sub(i, k)); i += k; }
  for (int64_t k = s; st > 0 ? k < e : k > e; k += st) { if (as) o += x.p[k]; else o.append(cs[k].p, cs[k].n); }
  return mkstr(o);
}
// x[a:b] of a text that is known to be ASCII, for a and b that are not huge.
inline Str cut(const Str &x, int64_t a, int64_t b) {
  int64_t n = x.n; if (a < 0) a = std::max<int64_t>(0, a + n); if (b < 0) b += n; if (b > n) b = n; return a < b ? x.sub(a, b - a) : Str();
}
HOT Str slice(const Str &x, OI a, OI b, OI c, int L) {
  if (!c && x.b && x.b->ascii && (!a || a->small()) && (!b || b->small())) return cut(x, a ? a->i() : 0, b ? b->i() : INT64_MAX);
  return slice_any(x, a, b, c, L);
}
[[noreturn]] void slice_fail(int64_t have, int64_t want, int L);
template <class T> None del_slice(const Ref<List<T>> &x, OI a, OI b, OI c, int L) {
  int64_t s, e, st; if (!slice_(a, b, c, x->v.size(), s, e, st, L)) {
    std::vector<bool> gone(x->v.size()); for (int64_t i = s; st > 0 ? i < e : i > e; i += st) gone[i] = true;
    size_t j = 0; for (size_t i = 0; i < gone.size(); ++i) if (!gone[i]) { if (i != j) x->v[j] = std::move(x->v[i]); ++j; } x->v.erase(x->v.begin() + j, x->v.end()); return {};
  }
  if (s < e) x->v.erase(x->v.begin() + s, x->v.begin() + e); return {};
}
template <class T> None set_slice(const Ref<List<T>> &x, OI a, OI b, OI c, const Ref<List<T>> &y, int L) {
  int64_t s, e, st; if (!slice_(a, b, c, x->v.size(), s, e, st, L)) {
    auto w = y->v; std::vector<int64_t> at; for (int64_t i = s; st > 0 ? i < e : i > e; i += st) at.push_back(i);
    if (at.size() != w.size()) slice_fail(w.size(), at.size(), L);
    for (size_t i = 0; i < at.size(); ++i) x->v[at[i]] = w[i]; return {};
  }
  if (e < s) e = s;
  if (y.p != x.p && y->v.size() == size_t(e - s)) { std::copy(y->v.begin(), y->v.end(), x->v.begin() + s); return {}; }
  auto w = y->v; x->v.erase(x->v.begin() + s, x->v.begin() + e); x->v.insert(x->v.begin() + s, w.begin(), w.end()); return {};
}

// ---------- iteration: a cursor has next() then get() ----------
template <class C> struct is_cur { static constexpr bool value = requires(C c) { c.next(); c.get(); }; };
template <class R> struct SeqCur { R r; size_t i = (size_t)-1; HOT bool next() { return ++i < seq_of<R>::get(r).size(); } auto &get() { return seq_of<R>::get(r)[i]; } };
template <class K, class V, int M> struct TabCur {
  bool empty() const { return !r->live; }
  Ref<Dict<K, V>> r; size_t n, i; int L;
  TabCur(const Ref<Dict<K, V>> &x, int l) : r(x), n(x->live), i(x->first - 1), L(l) {}
  HOT bool next() {
    if (UNLIKELY(r->live != n)) fail(E_Runtime, "dictionary changed size during iteration", L);
    while (++i < r->e.size()) if (r->e[i].on) return true;
    return false;
  }
  HOT auto get() { auto &e = r->e[i]; if constexpr (M == 0) return K(e.k); else if constexpr (M == 1) return V(e.v); else return std::tuple<K, V>(e.k, e.v); }
};
struct RangeCur {
  Int a, b, c; bool on = false;
  HOT bool next() { if (on) a = add(a, c); on = true; return c.v > 0 ? cmp(a, b) < 0 : cmp(a, b) > 0; }
  Int get() { return a; }
  bool empty() const { return c.v > 0 ? cmp(a, b) >= 0 : cmp(a, b) <= 0; }
};
// Ranges are equal when they hold the same numbers.
inline Int range_len(const RangeCur &r) {
  bool up = r.c.v > 0; Int span = up ? sub(r.b, r.a) : sub(r.a, r.b); if (cmp(span, Int(0)) <= 0) return Int(0);
  return add(floordiv(sub(span, Int(1)), up ? r.c : neg(r.c), 0), Int(1));
}
inline bool range_eq(const RangeCur &a, const RangeCur &b) {
  Int n = range_len(a); if (cmp(n, range_len(b)) != 0) return false;
  return n.v == 0 || cmp(a.a, b.a) == 0 && (cmp(n, Int(1)) == 0 || cmp(a.c, b.c) == 0);
}
inline Int range_at(const RangeCur &r, Int i, int L) {
  Int n = range_len(r); if (cmp(i, Int(0)) < 0) i = add(i, n);
  if (cmp(i, Int(0)) < 0 || cmp(i, n) >= 0) fail(E_Index, "range object index out of range", L);
  return add(r.a, mul(i, r.c));
}
inline RangeCur slice(const RangeCur &r, OI a, OI b, OI c, int L) {
  Int n = range_len(r), step = c ? *c : Int(1); if (cmp(step, Int(0)) == 0) fail(E_Value, "slice step cannot be zero", L);
  bool up = cmp(step, Int(0)) > 0; Int lo = up ? Int(0) : Int(-1), hi = up ? n : sub(n, Int(1));
  auto at = [&](OI x, Int none) { if (!x) return none; Int i = cmp(*x, Int(0)) < 0 ? add(*x, n) : *x; return cmp(i, lo) < 0 ? lo : cmp(i, hi) > 0 ? hi : i; };
  Int i = at(a, up ? lo : hi), j = at(b, up ? hi : lo);
  return RangeCur{add(r.a, mul(i, r.c)), add(r.a, mul(j, r.c)), mul(r.c, step)};
}
inline uint64_t hash_(const RangeCur &r) { Int n = range_len(r); return n.v == 0 ? 5 : cmp(n, Int(1)) == 0 ? hash_(r.a) + 1 : mix(hash_(n) ^ hash_(r.a) * 3 ^ hash_(r.c) * 5); }
struct StrCur { Str s; size_t i = 0, k = 0; bool next() { i += k; if (i >= s.n) return false; k = u8len(s.p[i]); return true; } Str get() { return one(s, i, k); } };
template <class T> struct IterCur { Ref<Iter<T>> r; T v; bool next() { return r->f(&v); } T &get() { return v; } };
template <class T, size_t N> struct ArrCur { T a[N]; size_t i = (size_t)-1; HOT bool next() { return ++i < N; } T &get() { return a[i]; } };
template <class T> SeqCur<Ref<List<T>>> cur(const Ref<List<T>> &x, int) { return {x}; }
template <class T> SeqCur<Ref<Deque<T>>> cur(const Ref<Deque<T>> &x, int) { return {x}; }
template <class T> SeqCur<Vt<T>> cur(const Vt<T> &x, int) { return {x}; }
template <class T> IterCur<T> cur(const Ref<Iter<T>> &x, int) { return {x, T()}; }
template <class K, class V> TabCur<K, V, 0> cur(const Ref<Dict<K, V>> &x, int L) { return {x, L}; }
inline StrCur cur(const Str &x, int) { return {x}; }
template <class C> requires(is_cur<C>::value) C cur(C c, int) { return c; }
template <class T, class... A> ArrCur<T, sizeof...(A)> arr(A &&...a) { return {{co<T>(std::forward<A>(a))...}}; }
// Room for the items of a new list: as many as there will be if that is known, or a few.
template <class C, class V> HOT void ready(const C &c, V &v) { if constexpr (requires { seq_of<D<decltype(c.r)>>::get(c.r).size(); }) v.reserve(seq_of<D<decltype(c.r)>>::get(c.r).size()); }
template <class C> using El = D<decltype(std::declval<C &>().get())>;
template <class C> struct EnumCur { C c; Int i; bool on = false; HOT bool next() { if (on) i = add(i, Int(1)); on = true; return c.next(); } auto get() { return std::tuple<Int, El<C>>(i, c.get()); } };
template <class... C> struct ZipCur { std::tuple<C...> c; bool next() { return std::apply([](auto &...x) { return (x.next() && ...); }, c); } auto get() { return std::apply([](auto &...x) { return std::tuple<El<C>...>(x.get()...); }, c); } };
template <class... C> struct ZipStrict {
  ZipCur<C...> z; int L;
  bool next() {
    int first = -1, i = 0; bool odd = false;  // which one ended, and whether another one did not
    std::apply([&](auto &...x) { ([&] { if (odd) return; bool has = x.next(); if (i == 0) { if (!has) first = 0; } else if (first == 0 ? has : !has) { odd = true; } if (!odd) ++i; }(), ...); }, z.c);
    if (odd) fail(E_Value, mkstr("zip() argument " + std::to_string(i + 1) + (first == 0 ? " is longer" : " is shorter") + " than argument" + (i > 1 ? "s 1-" + std::to_string(i) : " 1")), L);
    return first != 0;
  }
  auto get() { return z.get(); }
};
template <class C, class F> struct MapCur { C c; F f; bool next() { return c.next(); } auto get() { return f(c.get()); } };
template <class C, class F> struct GenCur {  // comprehension with one clause
  C c; F f; using O = std::invoke_result_t<F, El<C>>; O v; bool next() { while (c.next()) { v = f(c.get()); if (v) return true; } return false; } auto &get() { return *v; }
};
template <class F> struct Push { F f; };  // comprehension with several clauses
template <class T> struct is_push : std::false_type {};
template <class F> struct is_push<Push<F>> : std::true_type {};
template <class T> struct RevCur { Vec<T> v; size_t i; bool next() { return i-- > 0; } T &get() { return v[i]; } };
template <class C> EnumCur<C> enum_(C c, Int s) { return {std::move(c), s}; }
template <class... C> ZipStrict<C...> zip_strict(ZipCur<C...> z, int L) { return {std::move(z), L}; }
template <class... C> ZipCur<C...> zip_(C... c) { return {std::tuple<C...>(std::move(c)...)}; }
template <class C, class F> MapCur<C, F> map_(F f, C c) { return {std::move(c), std::move(f)}; }
template <class O, class C, class F> GenCur<C, F> gen(C c, F f) { return {std::move(c), std::move(f), {}}; }
template <class F> Push<F> push(F f) { return {std::move(f)}; }
template <class F> Push<F> cur(Push<F> c, int) { return c; }
template <class G, class F> auto map_(F f, Push<G> c) { return push([f = std::move(f), c = std::move(c)](auto &&sink) mutable { return c.f([&](auto &&x) { return sink(f(x)); }); }); }
inline RangeCur range_(Int a, Int b, Int c, int L) { if (c.v == 0) fail(E_Value, "range() arg 3 must not be zero", L); return {a, b, c}; }
inline RangeCur rev_range(RangeCur r) {
  if (r.next()) { Int one(1), last = add(r.a, mul(floordiv(sub(sub(r.b, r.a), r.c.v > 0 ? one : Int(-1)), r.c, 0), r.c)); return {last, sub(r.a, r.c.v > 0 ? one : Int(-1)), neg(r.c)}; }
  return {Int(0), Int(0), Int(1)};
}
// Feed every item to a sink that returns false to stop.
template <class X, class F> HOT void each(X &&x, int L, F &&f) {
  if constexpr (is_push<D<X>>::value) x.f(f);
  else if constexpr (is_un<D<X>>::value) std::visit([&](auto &&y) { if constexpr (std::is_same_v<D<decltype(y)>, None>) fail(E_Type, "'NoneType' object is not iterable", L); else each(y, L, f); }, x.v);
  else { auto c = cur(std::forward<X>(x), L); while (c.next()) if (!f(c.get())) return; }
}
template <class T, class X> Ref<List<T>> list_(X &&x, int L) { auto r = mk<List<T>>(); if constexpr (std::is_same_v<D<X>, Ref<List<T>>>) r->v = x->v; else if constexpr (std::is_same_v<D<X>, Str> && std::is_same_v<T, Str>) { r->v.reserve(x.n); for (size_t i = 0, k; i < x.n; i += k) { k = u8len(x.p[i]); r->v.push_back(one(x, i, k)); } } else each(x, L, [&](auto &&y) { r->v.push_back(co<T>(y)); return true; }); return r; }
template <class T, class X> Vt<T> tuple_(X &&x, int L) { return Vt<T>{list_<T>(x, L)}; }
template <class T, class X> RevCur<T> rev_(X &&x, int L) { auto l = list_<T>(x, L); size_t n = l->v.size(); return {std::move(l->v), n}; }
template <class T, class X> Ref<Set<T>> set_(X &&x, int L) { auto r = mk<Set<T>>(); each(x, L, [&](auto &&y) { r->set(co<T>(y), Unit()); return true; }); return r; }
template <class T, class X> Ref<Deque<T>> deque_(X &&x, OI cap, int L) { auto r = mk<Deque<T>>(); r->cap = cap; each(x, L, [&](auto &&y) { r->v.push_back(co<T>(y)); if (cap && (int64_t)r->v.size() > cap->i()) r->v.pop_front(); return true; }); return r; }
template <class T, class C> Ref<Iter<T>> iter_(C c, int L) {
  auto r = mk<Iter<T>>(); auto s = std::make_shared<D<decltype(cur(std::move(c), L))>>(cur(std::move(c), L));
  if constexpr (requires { s->lines; }) r->lines = s->lines;
  r->f = [s](T *o) { if (!s->next()) return false; *o = co<T>(s->get()); return true; }; return r;
}
template <class K, class V, class X> None update_pairs(const Ref<Dict<K, V>> &d, X &&x, int L) { each(x, L, [&](auto &&y) { if constexpr (std::is_same_v<D<decltype(y)>, None>) stop("unreachable code reached", L); else d->set(co<K>(at<0>(y)), co<V>(at<1>(y))); return true; }); return {}; }
template <class K, class V, class X> Ref<Dict<K, V>> dict_(X &&x, int L) {
  auto d = mk<Dict<K, V>>();
  if constexpr (std::is_same_v<D<X>, Ref<Dict<K, V>>>) { d->e = x->e; d->tab = x->tab; d->live = x->live; d->first = x->first; d->used = x->used; }
  else if constexpr (is_table<D<X>>::value) { for (auto &e : x->e) if (e.on) d->set(co<K>(e.k), co<V>(e.v)); } else update_pairs(d, x, L);
  return d;
}

// ---------- aggregates ----------
// Floats use the compensated sum of CPython 3.12 and later.
template <class R, class X, class I> R sum_(X &&x, I init, int L) {
  if constexpr (is_ref<R>::value) {
    R acc = co<R>(init); each(x, L, [&](auto &&y) { auto n = mk<D<decltype(*acc)>>(); n->v = acc->v; n->v.insert(n->v.end(), y->v.begin(), y->v.end()); acc = n; return true; }); return acc;
  } else {
    constexpr bool dec = std::is_same_v<R, Dec> || in_un<Dec, R>::value, frac = std::is_same_v<R, Frac> || in_un<Frac, R>::value;
    using E = std::conditional_t<dec, Dec, Frac>; Int i(0); double hi = 0, lo = 0; std::optional<E> ex; bool fl = false;
    auto conv = [&](auto &&v) { if constexpr (dec) return dec_(v); else return frac_(v); };
    auto put1 = [&](auto &&v) {
      using V = D<decltype(v)>;
      if constexpr (std::is_same_v<V, double>) { if (!fl) { fl = true; hi = todbl(i); } double t = hi + v; if (std::fabs(hi) >= std::fabs(v)) lo += (hi - t) + v; else lo += (v - t) + hi; hi = t; }
      else if constexpr (is_ex<V>) { if constexpr (std::is_same_v<V, E>) ex = o_add(ex ? *ex : conv(i), v, L); }
      else if constexpr (is_num<V>) { if (fl) hi += dbl(v); else if constexpr (dec || frac) { if (ex) ex = o_add(*ex, num(v), L); else i = add(i, num(v)); } else i = add(i, num(v)); }
      else fail(E_Type, concat(T_("unsupported operand type(s) for +: '"), fl ? S_("float") : S_("int"), T_("' and '"), tpname_(v), T_("'")), L);
    };
    auto put2 = [&](auto &&v) { if constexpr (is_un<D<decltype(v)>>::value) std::visit(put1, v.v); else put1(v); };
    if constexpr (std::is_same_v<D<I>, double>) { fl = true; hi = init; } else put2(init);
    each(x, L, [&](auto &&y) { put2(y); return true; });
    if constexpr (dec || frac) { if (ex) return co<R>(*ex); if constexpr (std::is_same_v<R, E>) return conv(i); else return co<R>(i); }
    else if constexpr (std::is_same_v<R, Int>) return i;
    else { if (std::isfinite(lo)) hi += lo; if constexpr (std::is_same_v<R, double>) return fl ? hi : todbl(i); else return fl ? co<R>(hi) : co<R>(i); }
  }
}
template <class X> bool any_(X &&x, int L) { bool r = false; each(x, L, [&](auto &&y) { return !(r = truth(y)); }); return r; }
template <class X> bool all_(X &&x, int L) { bool r = true; each(x, L, [&](auto &&y) { return r = truth(y); }); return r; }
struct Id { template <class T> HOT const T &operator()(const T &x) const { return x; } };
template <bool MAX, class T, class X, class F> std::optional<T> best(X &&x, F key, int L) {
  std::optional<T> r;
  if constexpr (std::is_same_v<F, Id>) each(x, L, [&](auto &&y) { if (!r || (MAX ? lt(*r, y, L | GT_) : lt(y, *r, L))) r = co<T>(y); return true; });
  else { std::optional<D<decltype(key(std::declval<T>()))>> k; each(x, L, [&](auto &&y) { auto q = key(y); if (!r || (MAX ? lt(*k, q, L | GT_) : lt(q, *k, L))) { r = co<T>(y); k = q; } return true; }); }
  return r;
}
template <class T> T some(std::optional<T> x, const char *m, int k, int L) { if (!x) fail(k, m, L); return *std::move(x); }
template <class T, class X> std::optional<T> next_(X &&x, int L) { std::optional<T> r; if constexpr (is_ref<D<X>>::value) { T v; if (x->f(&v)) r = v; } else each(x, L, [&](auto &&y) { r = co<T>(y); return false; }); return r; }
template <class T> struct mixed_ { static constexpr bool v = is_un<T>::value; };
template <class... T> struct mixed_<std::tuple<T...>> { static constexpr bool v = (mixed_<T>::v || ...); };
// Values of several types: compare in the order CPython does on its first 64 items, so that the same pair is reported.
template <class V, class G> void try_order(const V &v, G get, bool rev, int L) {
  if constexpr (mixed_<D<decltype(get(v[0]))>>::v) {
    size_t n = v.size(), k = 1; if (n < 2) return;
    std::vector<const D<decltype(v[0])> *> p(n); for (size_t i = 0; i < n; ++i) p[i] = &v[rev ? n - 1 - i : i];
    auto less = [&](auto *a, auto *b) { return lt(get(*a), get(*b), L); };
    while (k < n && !less(p[k], p[k - 1])) ++k;
    if (k == n) return;
    if (k == 1 || !less(p[0], p[k - 1])) { for (++k; k < n; ++k) if (!less(p[k], p[k - 1]) && less(p[k - 1], p[k])) break; std::reverse(p.begin(), p.begin() + k); }
    size_t m = n, odd = 0; while (m >= 64) { odd |= m & 1; m >>= 1; }
    for (m += odd; k < m; ++k) {
      auto *x = p[k]; size_t l = 0, r = k; while (l < r) { size_t c = l + (r - l) / 2; if (less(x, p[c])) r = c; else l = c + 1; }
      p.erase(p.begin() + k); p.insert(p.begin() + l, x);
    }
  }
}
// A stable merge sort. Much less code for each type than std::stable_sort, which was a tenth of the time of a build.
template <class E, class Less> __attribute__((noinline)) void sort_run(E *v, size_t n, Less less) {
  constexpr size_t RUN = 8;
  for (size_t a = 0; a < n; a += RUN)
    for (size_t i = a + 1, e = std::min(a + RUN, n); i < e; ++i) { E x = v[i]; size_t j = i; for (; j > a && less(x, v[j - 1]); --j) v[j] = v[j - 1]; v[j] = x; }
  if (n <= RUN) return;
  Vec<E> other(n); E *from = v, *to = other.data();
  for (size_t w = RUN; w < n; w *= 2, std::swap(from, to))
    for (size_t a = 0; a < n; a += 2 * w) {
      size_t i = a, m = std::min(a + w, n), j = m, e = std::min(a + 2 * w, n), k = a;
      if (m == e || !less(from[m], from[m - 1])) { std::copy(from + a, from + e, to + a); continue; }
      while (i < m && j < e) { if (less(from[j], from[i])) to[k++] = from[j++]; else to[k++] = from[i++]; }
      std::copy(from + i, from + m, to + k); std::copy(from + j, from + e, to + k + (m - i));
    }
  if (from != v) std::copy(from, from + n, v);
}
// Sorts numbers themselves, and other values by their places. An error in a comparison leaves the list as it was.
template <class T, class F> void sort_vec(Vec<T> &v, F key, bool rev, int L) {
  if constexpr (std::is_same_v<F, Id>) {
    auto w = v;
    try_order(w, [](auto &x) -> auto & { return x; }, rev, L);
    if constexpr (std::is_same_v<T, Int> || std::is_same_v<T, double>) { sort_run(w.data(), w.size(), [=](const T &a, const T &b) { return rev ? lt(b, a, L) : lt(a, b, L); }); v = std::move(w); }
    else {
      Vec<T *> k; k.reserve(v.size()); for (auto &x : w) k.push_back(&x);
      sort_run(k.data(), k.size(), [=](T *a, T *b) { return rev ? lt(*b, *a, L) : lt(*a, *b, L); });
      Vec<T> to; to.reserve(k.size()); for (T *x : k) to.push_back(std::move(*x)); v = std::move(to);
    }
  } else {
    using K = D<decltype(key(v[0]))>; using P = std::pair<K, size_t>; Vec<P> k; k.reserve(v.size());
    for (size_t i = 0; i < v.size(); ++i) k.emplace_back(key(v[i]), i);
    try_order(k, [](auto &x) -> auto & { return x.first; }, rev, L);
    Vec<P *> p; p.reserve(k.size()); for (auto &x : k) p.push_back(&x);
    sort_run(p.data(), p.size(), [=](P *a, P *b) { return rev ? lt(b->first, a->first, L) : lt(a->first, b->first, L); });
    Vec<T> w; w.reserve(v.size()); for (P *x : p) w.push_back(v[x->second]); v = std::move(w);
  }
}
template <class T, class X, class F> Ref<List<T>> sorted_(X &&x, F key, bool rev, int L) { auto r = list_<T>(x, L); sort_vec(r->v, key, rev, L); return r; }
template <class T, class F> None m_sort(const Ref<List<T>> &x, F key, bool rev, int L) { sort_vec(x->v, key, rev, L); return {}; }

// ---------- membership ----------
inline bool in_range(Int x, RangeCur r) { return r.c.v > 0 ? cmp(r.a, x) <= 0 && cmp(x, r.b) < 0 && mod(sub(x, r.a), r.c, 0).v == 0 : cmp(x, r.a) <= 0 && cmp(x, r.b) > 0 && mod(sub(r.a, x), neg(r.c), 0).v == 0; }
// Whether b is somewhere in a.
inline bool holds(const Str &a, const Str &b) {
  if (b.n != 1) return !b.n || (b.n <= a.n && memmem(a.p, a.n, b.p, b.n));
  if (a.n > 16) return memchr(a.p, b.p[0], a.n);
  for (size_t i = 0; i < a.n; ++i) if (a.p[i] == b.p[0]) return true;
  return false;
}
template <class A, class B> bool in_(const A &a, const B &b, int L) {
  if constexpr (is_table<B>::value) {
    using K = D<decltype(b->e[0].k)>;
    if constexpr (std::is_same_v<A, K>) return b->has(a);
    else if constexpr (in_un<A, K>::value) return b->has(co<K>(a));
    else { if (!b->live) return false; bool r = false; for (auto &x : b->e) if (x.on && eq(a, x.k)) { r = true; break; } return r; }
  } else if constexpr (std::is_same_v<B, Str>) {
    if constexpr (std::is_same_v<A, Str>) return holds(b, a); else if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return in_(x, b, L); }, a.v); else fail(E_Type, concat(T_("'in <string>' requires string as left operand, not "), tpname_(a)), L);
  } else if constexpr (tup_of<B>::ok) return std::apply([&](auto &&...x) { return (eq(a, x) || ...); }, tup_of<B>::get(b));
  else if constexpr (std::is_same_v<B, RangeCur>) { if constexpr (std::is_same_v<A, double>) return a == std::floor(a) && std::fabs(a) < 1e300 && in_range(fromq(mpq_class(a)).n, b); else if constexpr (is_num<A>) return in_range(num(a), b); else if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return in_(x, b, L); }, a.v); else return false; }
  else { bool r = false; each(b, L, [&](auto &&y) { return !(r = eq(a, y)); }); return r; }
}

// ---------- list, deque, dict and set methods ----------
template <class T, class U> HOT None m_append(const Ref<List<T>> &x, U &&y, int) { if (!x->v.capacity()) x->v.reserve(4); x->v.push_back(co<T>(std::forward<U>(y))); return {}; }
template <class T, class U> HOT None m_append(const Ref<Deque<T>> &x, U &&y, int) { x->v.push_back(co<T>(std::forward<U>(y))); if (x->cap && (int64_t)x->v.size() > x->cap->i()) x->v.pop_front(); return {}; }
template <class T, class U> None m_appendleft(const Ref<Deque<T>> &x, U &&y, int) { x->v.push_front(co<T>(y)); if (x->cap && (int64_t)x->v.size() > x->cap->i()) x->v.pop_back(); return {}; }
template <class T, class X> None m_extend(const Ref<List<T>> &x, X &&y, int L) { if constexpr (std::is_same_v<D<X>, Ref<List<T>>>) { size_t n = y->v.size(); room(x->v, n); for (size_t i = 0; i < n; ++i) x->v.push_back(T(y->v[i])); } else each(y, L, [&](auto &&z) { x->v.push_back(co<T>(z)); return true; }); return {}; }
template <class T, class X> None m_extend(const Ref<Deque<T>> &x, X &&y, int L) { each(y, L, [&](auto &&z) { m_append(x, z, L); return true; }); return {}; }
template <class T, class U> None m_insert(const Ref<List<T>> &x, Int i, U &&y, int) { int64_t n = x->v.size(), k = i.i(); if (k < 0) k = std::max<int64_t>(0, k + n); if (k > n) k = n; x->v.insert(x->v.begin() + k, co<T>(y)); return {}; }
template <bool P = false, class T> HOT T m_pop(const Ref<List<T>> &x, int L) { if (CHECK(P, x->v.empty())) fail(E_Index, "pop from empty list", L); T r = std::move(x->v.back()); x->v.pop_back(); return r; }
template <bool P = false, class T> HOT T m_pop(const Ref<Deque<T>> &x, int L) { if (CHECK(P, x->v.empty())) fail(E_Index, "pop from an empty deque", L); T r = std::move(x->v.back()); x->v.pop_back(); return r; }
template <bool P = false, class T> HOT T m_popleft(const Ref<Deque<T>> &x, int L) { if (CHECK(P, x->v.empty())) fail(E_Index, "pop from an empty deque", L); T r = std::move(x->v.front()); x->v.pop_front(); return r; }
template <bool P = false, class T> T m_pop(const Ref<List<T>> &x, Int i, int L) { if (CHECK(P, x->v.empty())) fail(E_Index, "pop from empty list", L); size_t k = norm_idx<P>(i, x->v.size(), L, "pop index out of range"); T r = std::move(x->v[k]); x->v.erase(x->v.begin() + k); return r; }
template <class T, class U> None m_remove(const Ref<List<T>> &x, const U &y, int L) { for (size_t i = 0; i < x->v.size(); ++i) if (eq(x->v[i], y)) { x->v.erase(x->v.begin() + i); return {}; } fail(E_Value, "list.remove(x): x not in list", L); }
template <class T> COLD Str not_in(const T &x, const char *where);
template <class T, class U> None m_remove(const Ref<Deque<T>> &x, const U &y, int L) { for (size_t i = 0; i < x->v.size(); ++i) if (eq(x->v[i], y)) { x->v.erase(x->v.begin() + i); return {}; } fail(E_Value, not_in(y, " is not in deque"), L); }
template <bool P = false, class T> None del_(const Ref<List<T>> &x, Int i, int L) { x->v.erase(x->v.begin() + norm_idx<P>(i, x->v.size(), L, "list assignment index out of range")); return {}; }
template <bool P = false, class T> None del_(const Ref<Deque<T>> &x, Int i, int L) { x->v.erase(x->v.begin() + norm_idx<P>(i, x->v.size(), L, "deque index out of range")); return {}; }
template <bool P = false, class K, class V> None del_(const Ref<Dict<K, V>> &x, const K &k, int L) { if (!x->erase(k)) key_fail(k, L); return {}; }
template <class T, class U> Int m_index(const Ref<List<T>> &x, const U &y, int L) { for (size_t i = 0; i < x->v.size(); ++i) if (eq(x->v[i], y)) return Int(i); fail(E_Value, not_in(y, " is not in list"), L); }
template <class T, class U> Int m_count(const Ref<List<T>> &x, const U &y, int) { int64_t n = 0; for (auto &z : x->v) n += eq(z, y); return Int(n); }
template <class T> None m_reverse(const Ref<List<T>> &x, int) { std::reverse(x->v.begin(), x->v.end()); return {}; }
template <class T> None m_clear(const Ref<T> &x, int) { if constexpr (requires { x->live; }) x->clear(); else x->v.clear(); return {}; }
template <class T> Ref<List<T>> m_copy(const Ref<List<T>> &x, int) { return mk<List<T>>(Vec<T>(x->v)); }
template <class T> Ref<Deque<T>> m_copy(const Ref<Deque<T>> &x, int) { auto r = mk<Deque<T>>(); r->v = x->v; r->cap = x->cap; return r; }
template <class... T> Ref<Rec<T...>> m_copy(const Ref<Rec<T...>> &x, int) { return Ref<Rec<T...>>(new Rec<T...>(std::make_from_tuple<Rec<T...>>(x->v))); }
template <class K, class V> Ref<Dict<K, V>> m_copy(const Ref<Dict<K, V>> &x, int) { auto r = mk<Dict<K, V>>(); r->e = x->e; r->tab = x->tab; r->live = x->live; r->first = x->first; r->used = x->used; r->mode = x->mode; r->make = x->make; return r; }
template <class K, class V> TabCur<K, V, 0> m_keys(const Ref<Dict<K, V>> &x, int L) { return {x, L}; }
template <class K, class V> TabCur<K, V, 1> m_values(const Ref<Dict<K, V>> &x, int L) { return {x, L}; }
template <class K, class V> TabCur<K, V, 2> m_items(const Ref<Dict<K, V>> &x, int L) { return {x, L}; }
template <class R, class K, class V, class Q> HOT R m_get(const Ref<Dict<K, V>> &x, const K &k, const Q &d, int) { int64_t i = x->find(k); if (i >= 0) return co<R>(x->e[i].v); return co<R>(d); }
template <class K, class V, class Q> V m_setdefault(const Ref<Dict<K, V>> &x, const K &k, const Q &d, int) { uint64_t h = hash_(k); int64_t i = x->find(k, h); if (i >= 0) return x->e[i].v; return x->insert(k, h, co<V>(d)); }
template <bool P = false, class K, class V> V m_pop(const Ref<Dict<K, V>> &x, const K &k, int L) requires(!std::is_same_v<V, Unit>) { int64_t i = x->find(k); if (i < 0) key_fail(k, L); V r = std::move(x->e[i].v); x->drop(i); return r; }
template <class R, class K, class V, class Q> R m_popd(const Ref<Dict<K, V>> &x, const K &k, const Q &d, int) { int64_t i = x->find(k); if (i < 0) return co<R>(d); R r = co<R>(x->e[i].v); x->drop(i); return r; }
template <class K, class V> std::tuple<K, V> m_popitem(const Ref<Dict<K, V>> &x, int L) { if (!x->live) fail(E_Key, "'popitem(): dictionary is empty'", L); size_t i = x->e.size() - 1; while (!x->e[i].on) --i; std::tuple<K, V> r(x->e[i].k, x->e[i].v); x->drop(i); return r; }
template <class T> T m_spop(const Ref<Set<T>> &x, int L) { if (!x->live) fail(E_Key, "'pop from an empty set'", L); T r = x->e[x->first].k; x->drop(x->first); return r; }
// A set made from another one is a frozenset when that one is.
template <class S, class X> S set_like(S out, const X &x) { if constexpr (requires { x->tab; x->mode; }) if (x->mode == 4) out->mode = 4; return out; }
template <class T> void thaw(const Ref<Set<T>> &x, int L) { if (x->mode == 4) stop("changing a frozenset in place is not supported by the experiment", L); }
template <class T, class U> HOT None m_add(const Ref<Set<T>> &x, const U &y, int) { x->set(co<T>(y), Unit()); return {}; }
template <class T, class U> None m_discard(const Ref<Set<T>> &x, const U &y, int) { x->erase(co<T>(y)); return {}; }
template <class T> None m_remove(const Ref<Set<T>> &x, const T &y, int L) { if (!x->erase(y)) key_fail(y, L); return {}; }
template <class T, class X> None s_update(const Ref<Set<T>> &x, X &&y, int L) { thaw(x, L); if constexpr (std::is_same_v<D<X>, Ref<Set<T>>>) { if (x.p == y.p) return {}; } each(y, L, [&](auto &&z) { x->set(co<T>(z), Unit()); return true; }); return {}; }
template <class K, class V, class X> None d_update(const Ref<Dict<K, V>> &d, X &&x, int L) {
  if constexpr (is_table<D<X>>::value) { if ((void *)d.p != (void *)x.p) for (auto &e : x->e) if (e.on) d->set(co<K>(e.k), co<V>(e.v)); } else update_pairs(d, x, L); return {}; }
template <class T> Ref<Set<T>> s_or(const Ref<Set<T>> &a, const Ref<Set<T>> &b) { auto r = m_copy(a, 0); r->mode = 0; s_update(r, b, 0); r->mode = a->mode; return r; }
template <class T> Ref<Set<T>> s_and(const Ref<Set<T>> &a, const Ref<Set<T>> &b) { auto r = mk<Set<T>>(); r->mode = a->mode; for (auto &e : a->e) if (e.on && b->find(e.k, e.h) >= 0) r->insert(e.k, e.h, Unit()); return r; }
template <class T> Ref<Set<T>> s_sub(const Ref<Set<T>> &a, const Ref<Set<T>> &b) { auto r = mk<Set<T>>(); r->mode = a->mode; for (auto &e : a->e) if (e.on && b->find(e.k, e.h) < 0) r->insert(e.k, e.h, Unit()); return r; }
template <class T> Ref<Set<T>> s_xor(const Ref<Set<T>> &a, const Ref<Set<T>> &b) { auto r = s_sub(a, b); r->mode = 0; s_update(r, s_sub(b, a), 0); r->mode = a->mode; return r; }
template <class T> bool s_disj(const Ref<Set<T>> &a, const Ref<Set<T>> &b) { for (auto &e : a->e) if (e.on && b->find(e.k, e.h) >= 0) return false; return true; }
template <class T> None s_assign(const Ref<Set<T>> &a, const Ref<Set<T>> &b) { thaw(a, 0); a->e = b->e; a->tab = b->tab; a->live = b->live; a->first = b->first; a->used = b->used; return {}; }
template <class T> Ref<List<T>> cat(const Ref<List<T>> &a, const Ref<List<T>> &b) { auto r = mk<List<T>>(); r->v.reserve(a->v.size() + b->v.size()); r->v = a->v; r->v.insert(r->v.end(), b->v.begin(), b->v.end()); return r; }
template <class T> Vt<T> cat(const Vt<T> &a, const Vt<T> &b) { return Vt<T>{cat(a.r, b.r)}; }
template <class T> Ref<List<T>> rep(const Ref<List<T>> &a, Int n, int L) { auto r = mk<List<T>>(); if (!n.small()) fail(E_Overflow, "repeat count too large", L); int64_t k = n.i(); if (k > 0) { r->v.reserve(a->v.size() * k); while (k-- > 0) r->v.insert(r->v.end(), a->v.begin(), a->v.end()); } return r; }
inline Str rep(const Str &a, Int n, int L) {
  if (!n.small()) fail(E_Overflow, "repeat count too large", L); int64_t k = n.i(); if (k <= 0 || !a.n) return Str(); if (k == 1) return a;
  if ((uint64_t)k > (1ull << 40) / a.n) throw std::bad_alloc();
  Buf *q = newbuf(a.n * k); if (a.n == 1) memset(q->d, a.p[0], k); else for (int64_t i = 0; i < k; ++i) memcpy(q->d + i * a.n, a.p, a.n);
  q->ascii = a.ascii(); return Str(q, q->d, a.n * k);
}
// The counts of a Counter are integers unless the program puts other numbers in.
template <class K, class V> HOT V &cslot(const Ref<Dict<K, V>> &x, const K &k) { uint64_t h = hash_(k); int64_t i = x->find(k, h); return i < 0 ? x->insert(k, h, zero_<V>()) : x->e[i].v; }
template <class R, class A, class B> R c_add(const A &a, const B &b);
template <class R, class A, class B> R c_sub(const A &a, const B &b);
template <class T, class V = Int, class X> Ref<Dict<T, V>> counter_(X &&x, int L) { auto d = mk<Dict<T, V>>(); d->mode = 2; each(x, L, [&](auto &&y) { V &r = cslot(d, co<T>(y)); r = c_add<V>(r, Int(1)); return true; }); return d; }
template <int SIGN = 1, class T, class V, class X> None c_update(const Ref<Dict<T, V>> &d, X &&x, int L) {
  if constexpr (requires { x->live; x->e[0].v; } && !requires { requires std::is_same_v<D<decltype(x->e[0].v)>, Unit>; }) {
    bool first = !d->live && SIGN > 0; auto from = x->e;
    for (auto &e : from) if (e.on) { V &r = cslot(d, co<T>(e.k)); r = first ? co<V>(e.v) : SIGN > 0 ? c_add<V>(e.v, r) : c_sub<V>(r, e.v); }
  } else each(x, L, [&](auto &&y) { V &r = cslot(d, co<T>(y)); r = SIGN > 0 ? c_add<V>(r, Int(1)) : c_sub<V>(r, Int(1)); return true; });
  return {}; }
template <class T, class V> Ref<List<std::tuple<T, V>>> m_most_common(const Ref<Dict<T, V>> &d, OI n, int L) {
  auto r = list_<std::tuple<T, V>>(m_items(d, L), L); sort_vec(r->v, [](auto &x) { return std::get<1>(x); }, true, L);
  if (n && n->i() < (int64_t)r->v.size()) r->v.erase(r->v.begin() + std::max<int64_t>(0, n->i()), r->v.end()); return r; }
// heapq keeps CPython's sift order, so heap[i] agrees at every position.
template <class T> void sift_down(Vec<T> &h, size_t s, size_t pos, int L) { T x = std::move(h[pos]); while (pos > s) { size_t p = (pos - 1) >> 1; if (lt(x, h[p], L)) { h[pos] = std::move(h[p]); pos = p; } else break; } h[pos] = std::move(x); }
template <class T> void sift_up(Vec<T> &h, size_t pos, int L) { size_t n = h.size(), s = pos, c = 2 * pos + 1; T x = std::move(h[pos]); while (c < n) { size_t r = c + 1; if (r < n && !lt(h[c], h[r], L)) c = r; h[pos] = std::move(h[c]); pos = c; c = 2 * pos + 1; } h[pos] = std::move(x); sift_down(h, s, pos, L); }
template <class T, class U> None heappush(const Ref<List<T>> &h, U &&x, int L) { h->v.push_back(co<T>(x)); sift_down(h->v, 0, h->v.size() - 1, L); return {}; }
template <bool P = false, class T> T heappop(const Ref<List<T>> &h, int L) { if (h->v.empty()) fail(E_Index, "index out of range", L); T last = std::move(h->v.back()); h->v.pop_back(); if (h->v.empty()) return last; std::swap(last, h->v[0]); sift_up(h->v, 0, L); return last; }
template <class T> None heapify(const Ref<List<T>> &h, int L) { for (size_t i = h->v.size() / 2; i-- > 0;) sift_up(h->v, i, L); return {}; }
template <class T, class U> T heappushpop(const Ref<List<T>> &h, U &&y, int L) { T x = co<T>(y); if (!h->v.empty() && lt(h->v[0], x, L)) { std::swap(x, h->v[0]); sift_up(h->v, 0, L); } return x; }
template <bool P = false, class T, class U> T heapreplace(const Ref<List<T>> &h, U &&y, int L) { if (h->v.empty()) fail(E_Index, "index out of range", L); T x = co<T>(y); std::swap(x, h->v[0]); sift_up(h->v, 0, L); return x; }
template <class T, class U> Int bisect_left(const Ref<List<T>> &a, const U &x, int L) { size_t lo = 0, hi = a->v.size(); while (lo < hi) { size_t m = (lo + hi) / 2; if (lt(a->v[m], x, L)) lo = m + 1; else hi = m; } return Int(lo); }
template <class T, class U> Int bisect_right(const Ref<List<T>> &a, const U &x, int L) { size_t lo = 0, hi = a->v.size(); while (lo < hi) { size_t m = (lo + hi) / 2; if (lt(x, a->v[m], L)) hi = m; else lo = m + 1; } return Int(lo); }
template <class T, class U> None insort(const Ref<List<T>> &a, const U &x, int L) { int64_t i = bisect_right(a, x, L).i(); a->v.insert(a->v.begin() + i, co<T>(x)); return {}; }

// ---------- text ----------
inline int64_t max_digits = 4300;  // sys.set_int_max_str_digits
[[noreturn]] COLD inline void too_long(size_t n) {
  std::string m = "Exceeds the limit (" + std::to_string(max_digits) + " digits) for integer string conversion" + (n ? ": value has " + std::to_string(n) + " digits" : "") + "; use sys.set_int_max_str_digits() to increase the limit";
  fail(E_Value, mkstr(m.data(), m.size()), 0);
}
inline std::string digits_(const mpz_class &z) {
  if (max_digits && mpz_sizeinbase(z.get_mpz_t(), 10) >= (size_t)max_digits) { std::string s = z.get_str(); if (s.size() - (s[0] == '-') > (size_t)max_digits) too_long(0); return s; }
  return z.get_str();
}
inline void put_int(std::string &o, Int a) { if (a.small()) { char b[24]; auto r = std::to_chars(b, b + 24, a.i()); o.append(b, r.ptr - b); } else o += digits_(a.z()); }
inline std::string fstr(double d) {
  if (std::isnan(d)) return "nan";
  if (std::isinf(d)) return d < 0 ? "-inf" : "inf";
  char b[40]; auto r = std::to_chars(b, b + 40, d, std::chars_format::scientific); std::string s(b, r.ptr - b);
  size_t e = s.find('e'); int x = atoi(s.c_str() + e + 1);
  if (x < -4 || x >= 16) { return s; }
  auto q = std::to_chars(b, b + 40, d, std::chars_format::fixed); s.assign(b, q.ptr - b); if (s.find('.') == std::string::npos) s += ".0"; return s;
}
inline void put_quoted(std::string &o, const Str &s) {
  char q = memchr(s.p, '\'', s.n) && !memchr(s.p, '"', s.n) ? '"' : '\''; o += q; char b[12];
  for (size_t i = 0; i < s.n;) {
    unsigned char c = s.p[i];
    if (c < 0x80) { ++i; if (c == q || c == '\\') { o += '\\'; o += c; } else if (c == '\n') o += "\\n"; else if (c == '\r') o += "\\r"; else if (c == '\t') o += "\\t"; else if (c < 32 || c == 127) { snprintf(b, 12, "\\x%02x", c); o += b; } else o += c; }
    else { size_t j = i; uint32_t u = u8get(s.p, i); if (in_ranges(uni_print, u)) o.append(s.p + j, i - j); else { snprintf(b, 12, u < 256 ? "\\x%02x" : u < 65536 ? "\\u%04x" : "\\U%08x", u); o += b; } }
  }
  o += q;
}
template <class T> void put_repr(std::string &o, const T &x);
template <class T> HOT void put(std::string &o, const T &x) {
  if constexpr (wrapped<T>) return put(o, plain(x)); else
  if constexpr (std::is_same_v<T, Str>) o.append(x.p, x.n);
  else if constexpr (std::is_same_v<T, Int>) put_int(o, x);
  else if constexpr (is_time<T>) put_time(o, x, ' ');
  else if constexpr (std::is_same_v<T, Dec>) put_dec(o, x);
  else if constexpr (std::is_same_v<T, Frac>) put_frac(o, x);
  else if constexpr (std::is_same_v<T, PyErr>) { untold(x.msg); if (x.kind == E_Dead) unknown_error(x.line); o.append(x.msg.p, x.msg.n); }
  else if constexpr (is_un<T>::value) std::visit([&](auto &&y) { put(o, y); }, x.v);
  else if constexpr (requires { x->z_str(); }) put(o, x->z_str());
  else put_repr(o, x);
}
template <class C> void put_seq(std::string &o, const C &c, char a, char b) { o += a; bool f = true; for (auto &x : c) { if (!f) o += ", "; f = false; put_repr(o, x); } o += b; }
template <class K, class V> void put_tab(std::string &o, const Ref<Dict<K, V>> &d) {
  if constexpr (std::is_same_v<V, Unit>) { if (d->mode == 4) o += "frozenset("; if (!d->live) { o += d->mode == 4 ? ")" : "set()"; return; } }
  if (d->mode == 2) o += "Counter("; if (d->mode == 3) o += "OrderedDict("; if (d->mode == 3 && !d->live) { o += ')'; return; } if (d->mode == 1) stop("printing a defaultdict is not supported", 0);
  o += '{'; bool f = true; Vec<const typename Dict<K, V>::Ent *> es; for (auto &e : d->e) if (e.on) es.push_back(&e);
  if constexpr (!std::is_same_v<V, Unit> && std::is_constructible_v<V, Int>) if (d->mode == 2) std::stable_sort(es.begin(), es.end(), [](auto *a, auto *b) { return lt(b->v, a->v, 0); });
  for (auto *p : es) { auto &e = *p; if (!f) o += ", "; f = false; put_repr(o, e.k); if constexpr (!std::is_same_v<V, Unit>) { o += ": "; put_repr(o, e.v); } }
  o += '}'; if (d->mode >= 2) o += ')';
}
COLD inline void put_class(std::string &o, const Str &x) {
  std::string s = x.s();
  for (int i = 0; own_classes[i]; i += 2) if (s == own_classes[i]) { o += own_classes[i + 1]; return; }
  static const char *const known[] = {"", "NoneType bool int float str list tuple dict set frozenset type range function complex bytes object Exception BaseException ArithmeticError ZeroDivisionError LookupError KeyError IndexError ValueError TypeError AttributeError RuntimeError RecursionError StopIteration NameError UnboundLocalError OverflowError AssertionError OSError EOFError SystemExit SyntaxError NotImplementedError FileNotFoundError KeyboardInterrupt ",
    "collections.", "Counter defaultdict OrderedDict deque ", "decimal.", "Decimal InvalidOperation DivisionByZero DecimalException ", "fractions.", "Fraction ", "datetime.", "date datetime timedelta ", "json.decoder.", "JSONDecodeError "};
  for (int i = 0; i < 12; i += 2) if ((" " + std::string(known[i + 1])).find(" " + s + " ") != std::string::npos) { o += "<class '"; o += known[i]; o += s; o += "'>"; return; }
  stop("this class cannot be printed yet", 0);
}
template <class T> void put_repr(std::string &o, const T &x) {
  if constexpr (wrapped<T>) return put_repr(o, plain(x)); else
  if constexpr (std::is_same_v<T, Str>) put_quoted(o, x);
  else if constexpr (std::is_same_v<T, Int>) put_int(o, x);
  else if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) o += (bool)x ? "True" : "False";
  else if constexpr (std::is_same_v<T, None>) o += "None";
  else if constexpr (std::is_same_v<T, Cls>) put_class(o, x.name);
  else if constexpr (std::is_same_v<T, double>) o += fstr(x);
  else if constexpr (is_time<T>) repr_time(o, x);
  else if constexpr (std::is_same_v<T, Dec>) { o += "Decimal('"; put_dec(o, x); o += "')"; }
  else if constexpr (std::is_same_v<T, Frac>) { o += "Fraction("; put_int(o, x.n); o += ", "; put_int(o, x.d); o += ')'; }
  else if constexpr (is_un<T>::value) std::visit([&](auto &&y) { put_repr(o, y); }, x.v);
  else if constexpr (is_tup<T>::value) { o += '('; size_t i = 0; std::apply([&](auto &&...a) { ((o += i++ ? ", " : "", put_repr(o, a)), ...); }, x); if (i == 1) o += ','; o += ')'; }
  else if constexpr (is_vt<T>::value) { put_seq(o, x.r->v, '(', ')'); if (x.r->v.size() == 1) { o.pop_back(); o += ",)"; } }
  else if constexpr (is_table<T>::value) put_tab(o, x);
  else if constexpr (tup_of<T>::ok) { o += '['; size_t i = 0; std::apply([&](auto &&...a) { ((o += i++ ? ", " : "", put_repr(o, a)), ...); }, x->v); o += ']'; }
  else if constexpr (requires { x->cap; }) { o += "deque("; put_seq(o, x->v, '[', ']'); if (x->cap) { o += ", maxlen="; put_int(o, *x->cap); } o += ')'; }
  else if constexpr (requires { x->z_repr(); }) put(o, x->z_repr());
  else if constexpr (seq_of<T>::ok) put_seq(o, x->v, '[', ']');
  else if constexpr (std::is_same_v<T, PyErr>) { untold(x.msg); untold(x.args); Str n = tyname_(x); o.append(n.p, n.n); o += '('; if (x.many > 0) o.append(x.args.p, x.args.n); else if (x.kind == E_Overflow && x.msg.n > 3 && !memcmp(x.msg.p, "(34", 3)) o.append(x.msg.p + 1, x.msg.n - 2); else if (x.kind == E_Key || (x.kind == E_InvalidOp || x.kind == E_DivZero) && x.msg.n && x.msg.p[0] == '[') o.append(x.msg.p, x.msg.n); else if (!x.many) put_repr(o, x.msg); o += ')'; }
  else if constexpr (std::is_same_v<T, RangeCur>) { o += "range("; put_int(o, x.a); o += ", "; put_int(o, x.b); if (cmp(x.c, Int(1)) != 0) { o += ", "; put_int(o, x.c); } o += ')'; }
  else if constexpr (requires { x->rx; x->last; }) { o += "<re.Match object; span=("; put_int(o, rx_off(x, 0)); o += ", "; put_int(o, rx_off(x, 1)); o += "), match="; put_quoted(o, rx_part(x->s, x->g.data(), 0)); o += '>'; }
  else stop("this value cannot be printed", 0);
}
template <class T> Str repr_(const T &x) { std::string o; put_repr(o, x); return mkstr(o); }
// An error made with values other than one text.
template <class... A> COLD PyErr made_err(int k, int L, const A &...a) {
  PyErr e{k, Str(), line_(L), (int)sizeof...(A)};
  e.args = told_([&] { std::string o; ((o += o.empty() ? "" : ", ", put_repr(o, a)), ...); return mkstr(o); });
  if constexpr (sizeof...(A) == 1) { if (k == E_Key) e.msg = e.args; else e.msg = told_([&] { return str_(a...); }); }
  else e.msg = e.args.p == UNTOLD ? e.args : told_([&] { std::string o = "("; o.append(e.args.p, e.args.n); o += ')'; return mkstr(o); });
  return e;
}
[[noreturn]] COLD inline void fail(PyErr e) { throw e; }
[[noreturn]] COLD inline void no_attribute(int L, const char *why) { fail(E_Attr, why, L); }
COLD inline Str err_args(const PyErr &e) { std::string o; put_repr(o, e); o.erase(0, o.find('(')); if (e.many == 1 || !e.many) o.insert(o.size() - 1, ","); return mkstr(o); }
template <class T> HOT Str str_(const T &x) { if constexpr (std::is_same_v<T, Str>) return x; else { char b[24]; if constexpr (std::is_same_v<T, Int>) if (x.small()) { auto r = std::to_chars(b, b + 24, x.i()); return mkstr(b, r.ptr - b); } std::string o; put(o, x); return mkstr(o); } }
// Reuses one growing buffer; taking it by move keeps nested calls safe.
struct Scratch { static inline std::string keep; std::string o; Scratch() : o(std::move(keep)) { o.clear(); } ~Scratch() { if (o.capacity() < 1 << 20) keep = std::move(o); } };
// Texts and small numbers are copied straight into the result, by one function for all combinations of types.
struct Fv { std::string s; };  // a value shown with a format
struct Piece { const char *p; size_t n; };
__attribute__((noinline)) inline Str glue(const Piece *a, size_t k) {
  size_t n = 0; for (size_t i = 0; i < k; ++i) n += a[i].n;
  if (!n) return Str();
  Buf *b = newbuf(n); char *d = b->d;
  for (size_t i = 0; i < k; ++i) { copy(d, a[i].p, a[i].n); d += a[i].n; }
  b->ascii = all_ascii(b->d, n); return Str(b, b->d, n);
}
template <class A> struct Shown { Str s; Shown(const A &x) : s(str_(x)) {} Piece piece() const { return {s.p, s.n}; } };
template <> struct Shown<Str> { const Str &s; Shown(const Str &x) : s(x) {} Piece piece() const { return {s.p, s.n}; } };
template <> struct Shown<Lit> { Lit s; Shown(const Lit &x) : s(x) {} Piece piece() const { return {s.p, s.n}; } };
template <> struct Shown<Fv> { const Fv &s; Shown(const Fv &x) : s(x) {} Piece piece() const { return {s.s.data(), s.s.size()}; } };
template <class... A> Str concat(const A &...a) {
  auto all = [](const auto &...s) { Piece p[] = {s.piece()...}; return glue(p, sizeof...(s)); };
  if constexpr (((std::is_same_v<A, Str> || std::is_same_v<A, Lit> || std::is_same_v<A, Fv> || std::is_same_v<A, Int>) && ...)) return all(Shown<A>(a)...);
  else return std::apply(all, std::tuple<Shown<A>...>{Shown<A>(a)...});  // braces: __str__ of the values runs from left to right
}
template <class T> COLD Str not_in(const T &x, const char *where) { Str s = told_repr(x); if (s.p == UNTOLD) return s; return concat(s, mkstr(where, strlen(where))); }
inline Str cat(const Str &a, const Str &b) {
  if (!a.n) return b; if (!b.n) return a;
  Buf *q = newbuf(a.n + b.n); memcpy(q->d, a.p, a.n); memcpy(q->d + a.n, b.p, b.n); q->ascii = a.ascii() && b.ascii(); return Str(q, q->d, a.n + b.n);
}
// s += t reuses the buffer when nothing else refers to it.
inline void append_str(Str &a, const Str &t) {
  if (!t.n) return;
  bool as = a.ascii() && t.ascii();
  if (a.b && a.b->rc == 1 && a.p == a.b->d && a.n + t.n <= a.b->cap && t.b != a.b) { memcpy(a.b->d + a.n, t.p, t.n); a.n += t.n; a.b->ascii = as; return; }
  Buf *q = newbuf((a.n + t.n) * 2); memcpy(q->d, a.p, a.n); memcpy(q->d + a.n, t.p, t.n); q->ascii = as; size_t n = a.n + t.n; a = Str(q, q->d, n);
}
inline void put(std::string &o, const Lit &x) { o.append(x.p, x.n); }
#include "exact.hpp"
// Decimal and Fraction in fixed notation.
inline Int scaled(const Dec &x, long pr, int L) { return rescale(x, -pr, CTXR, L).c; }
inline Int scaled(const Frac &x, long pr, int L) { return abs_(half_even(toq(x) * p10(pr, L).z())); }
template <class T> void fmt_exact(T x, char ty, long pr, std::string &sg, std::string &body, int L) {
  constexpr bool isd = std::is_same_v<T, Dec>;
  if constexpr (isd) { if (x.neg) sg = "-"; x.neg = false; } else if (cmp(x.n, Int(0)) < 0) { sg = "-"; x = f_neg(x); }
  if (!ty && pr < 0) { if constexpr (isd) put_dec(body, x); else put_frac(body, x); return; }
  if (ty != 'f' && ty != 'F' && ty != '%') stop("this format is not supported for decimals and fractions yet", L);
  if constexpr (isd) { if (ty == '%') x.e += 2; if (pr < 0) pr = std::max<int64_t>(0, -x.e); } else { if (ty == '%') x = f_mul(x, frac_(Int(100)), L); if (pr < 0) pr = 6; }
  std::string s; put_int(s, scaled(x, pr, L)); if ((long)s.size() <= pr) s.insert(0, pr + 1 - s.size(), '0');
  body = s.substr(0, s.size() - pr); if (pr) body += "." + s.substr(s.size() - pr); if (ty == '%') body += '%';
}
// Format specs: [[fill]align][sign][#][0][width][,|_][.precision][type]
inline void put(std::string &o, const Fv &x) { o += x.s; }
// A precision without a letter: that many digits, and at least one of them after the point.
inline std::string short_(double d, long pr) {
  if (pr < 1) pr = 1; char b[512]; snprintf(b, 512, "%.*e", (int)std::min(pr - 1, 400L), d); int x = atoi(strchr(b, 'e') + 1) + 1; std::string s;
  auto trim = [](std::string t) { if (t.find('.') != std::string::npos) { while (t.back() == '0') t.pop_back(); if (t.back() == '.') t.pop_back(); } return t; };

  if (x <= -4 || x > pr - 1) { std::string t(b); size_t e = t.find('e'); return trim(t.substr(0, e)) + t.substr(e); }
  char c[900]; snprintf(c, 900, "%.*f", (int)std::max(pr - x, 0L), d); s = trim(c); return s.find('.') == std::string::npos ? s + ".0" : s;
}
template <class T> Str tyname_(const T &x);
template <class T> Fv fmt_(const T &x0, const Str &spec, int L) {
  if constexpr (wrapped<T>) return fmt_(plain(x0), spec, L); else
  if constexpr (enumish<T>) return fmt_(bare(x0), spec, L); else
  if constexpr (is_un<T>::value) return std::visit([&](auto &&y) { return fmt_(y, spec, L); }, x0.v);
  else {
    if (!spec.n) { Fv r; put(r.s, x0); return r; }
    if constexpr (std::is_same_v<T, Date> || std::is_same_v<T, Dtm>) return Fv{strftime_(x0, spec, L).s()};
    std::string sp0 = spec.s(), fill = " "; size_t i = 0; char al = 0, sign = '-', ty = 0, grp = 0; bool alt = false, given = false; long w = 0, pr = -1;
    auto isal = [](char c) { return c == '<' || c == '>' || c == '^' || c == '='; };
    size_t f = sp0.empty() ? 0 : u8len(sp0[0]);
    if (f < sp0.size() && isal(sp0[f])) { fill = sp0.substr(0, f); al = sp0[f]; i = f + 1; } else if (isal(sp0[0])) { al = sp0[0]; i = 1; }
    if (i < sp0.size() && (sp0[i] == '+' || sp0[i] == '-' || sp0[i] == ' ')) { sign = sp0[i++]; given = true; }
    bool nz = false; if (i < sp0.size() && sp0[i] == 'z') { nz = true; ++i; }
    if (i < sp0.size() && sp0[i] == '#') { alt = true; ++i; }
    bool zero = false; if (i < sp0.size() && sp0[i] == '0') { zero = true; ++i; }
    while (i < sp0.size() && isdigit(sp0[i])) w = w * 10 + sp0[i++] - '0';
    if (i < sp0.size() && (sp0[i] == ',' || sp0[i] == '_')) grp = sp0[i++];
    if (i < sp0.size() && sp0[i] == '.') { ++i; pr = 0; if (i >= sp0.size() || !isdigit(sp0[i])) fail(E_Value, "Format specifier missing precision", L); while (i < sp0.size() && isdigit(sp0[i])) pr = pr * 10 + sp0[i++] - '0'; }
    if constexpr (!is_num<T> && !is_ex<T> && !std::is_same_v<T, Str>) fail(E_Type, concat(T_("unsupported format string passed to "), tyname_(x0), T_(".__format__")), L);
    size_t tl = i < sp0.size() ? u8len(sp0[i]) : 0; std::string tn = sp0.substr(i, tl); if (tl == 1) ty = sp0[i]; else if (tl) ty = 1; i += tl;
    if (i != sp0.size()) fail(E_Value, concat(T_("Invalid format specifier '"), spec, T_("' for object of type '"), tyname_(x0), T_("'")), L);
    if (std::is_same_v<T, Str> && !ty) tn = "s";
    if (grp && !tn.empty() && !strchr("defgEG%F", tn[0]) && !(grp == '_' && strchr("boxX", tn[0]))) fail(E_Value, mkstr("Cannot specify '" + std::string(1, grp) + "' with '" + tn + "'."), L);
    char uni_x[16] = ""; if (tl > 1) { size_t j = i - tl; snprintf(uni_x, 16, "\\x%x", (unsigned)u8get(sp0.data(), j)); }
    auto unknown = [&]() { fail(E_Value, concat(T_("Unknown format code '"), tl > 1 ? mkstr(std::string(uni_x)) : mkstr(tn), T_("' for object of type '"), tyname_(x0), T_("'")), L); };
    if (nz && !(std::is_same_v<T, double> && ty && ty != 'n')) stop("the format option z is not supported by the experiment", L);
    std::string body, sg; bool number = false;
    if constexpr (is_num<T> || is_ex<T>) {
      number = true;
      if (ty && (is_ex<T> || std::is_same_v<T, double> ? !strchr("eEfFgGn%", ty) : !strchr("eEfFgG%bcdoxXn", ty))) unknown();
      constexpr bool isf = std::is_same_v<T, double>;
      if constexpr (is_ex<T>) fmt_exact(x0, ty, pr, sg, body, L);
      else if (isf || ty == 'f' || ty == 'F' || ty == 'e' || ty == 'g' || ty == 'E' || ty == 'G' || ty == '%') {
        double d = dbl(x0); if (ty == '%') d *= 100;
        if (std::signbit(d) && !std::isnan(d)) { sg = "-"; d = -d; }
        if (!ty && pr < 0) body = fstr(d);
        else if (!ty) body = std::isfinite(d) ? short_(d, pr) : fstr(d);
        else { if (alt) stop("the format option # on this number is not supported by the experiment", L); if (ty == 'n') ty = 'g'; char pat[16]; snprintf(pat, 16, "%%.%ld%c", pr < 0 ? 6 : pr, ty == '%' ? 'f' : ty); char b[512]; int k = snprintf(b, 512, pat, d); if (k >= 512) { body.resize(k + 1); snprintf(body.data(), k + 1, pat, d); body.resize(k); } else body.assign(b, k); if (ty == '%') body += '%'; }
      } else {
        if constexpr (!isf) {
          if (pr >= 0) fail(E_Value, "Precision not allowed in integer format specifier", L);
          if constexpr (!std::is_same_v<T, Int>) { if (!ty) ty = 'd'; }
          Int a = num(x0); if (a.v < 0 || (!a.small() && sgn(a.z()) < 0)) { sg = "-"; a = neg(a); }
          if (!ty || ty == 'd' || ty == 'n') put_int(body, a);
          else if (ty == 'x' || ty == 'X' || ty == 'o' || ty == 'b') { body = a.z().get_str(ty == 'b' ? 2 : ty == 'o' ? 8 : 16); if (ty == 'X') for (auto &c : body) c = toupper(c); if (alt) { sg += '0'; sg += ty; } }
          else if (ty == 'c') { u8put(body, a.i()); number = false; }
          else unknown();
        }
      }
      if (nz && body.substr(0, body.find_first_of("eE")).find_first_of("123456789") == std::string::npos && !body.empty() && isdigit(body[0])) sg.clear();
      if (sg.empty() || sg[0] != '-') { if (sign != '-') sg = sign + sg; }
      size_t ip = 0; while (ip < body.size() && isxdigit(body[ip])) ++ip; int g = ty == 'x' || ty == 'X' || ty == 'b' || ty == 'o' ? 4 : 3;
      if (grp) {
        std::string in = body.substr(0, ip), out; if (zero && !al) { while (true) { size_t dl = in.size() + (in.size() - 1) / g + sg.size() + body.size() - ip; if ((long)dl >= w) break; in = "0" + in; } }
        for (size_t k = 0; k < in.size(); ++k) { if (k && (in.size() - k) % g == 0) out += grp; out += in[k]; } body = out + body.substr(ip);
      }
    } else {
      if (ty && ty != 's') unknown();
      if (given) fail(E_Value, sign == ' ' ? "Space not allowed in string format specifier" : "Sign not allowed in string format specifier", L);
      if (alt) fail(E_Value, "Alternate form (#) not allowed in string format specifier", L);
      if (al == '=') fail(E_Value, "'=' alignment not allowed in string format specifier", L);
      put(body, x0);
      if (pr >= 0) { size_t k = 0; while (pr-- > 0 && k < body.size()) k += u8len(body[k]); body.resize(k); }
    }
    if (zero && !al) { fill = "0"; al = number ? '=' : '<'; }
    if (!al) al = number ? '>' : '<';
    long have = sg.size(); for (char c : body) have += (c & 0xc0) != 0x80;
    long pad = std::max(0L, w - have), left = al == '<' ? 0 : al == '^' ? pad / 2 : pad; std::string o;
    if (al == '=') o += sg; for (long k = 0; k < left; ++k) o += fill; if (al != '=') o += sg; o += body; for (long k = left; k < pad; ++k) o += fill;
    return Fv{o};
  }
}
inline bool is_space_at(const Str &s, size_t i, size_t &k) { unsigned char c = s.p[i]; if (c < 0x80) { k = 1; return sp(c); } size_t j = i; uint32_t u = u8get(s.p, j); k = j - i; return in_ranges(uni_space, u); }
// Collects parts of a text, and makes the list of them in one go.
struct Parts {
  const Str &s; size_t n = 0, a[32][2]; Vec<Str> v;
  explicit Parts(const Str &x) : s(x) {}
  HOT void add(size_t i, size_t k) { if (UNLIKELY(n == 32)) spill(0); a[n][0] = i; a[n++][1] = k; }
  __attribute__((noinline)) void spill(int) {
    size_t m = v.size(); if (m + n > v.capacity()) v.reserve(m ? 2 * (m + n) : n); v.resize(m + n); int64_t used = 0;
    for (size_t i = 0; i < n; ++i) if (a[i][1]) { Str &x = v[m + i]; x.b = s.b; x.p = s.p + a[i][0]; x.n = a[i][1]; ++used; }
    if (s.b) s.b->rc += used; n = 0;
  }
  Ref<List<Str>> list() { spill(0); auto r = mk<List<Str>>(); r->v.swap(v); return r; }
};
inline Ref<List<Str>> m_split(const Str &s, int) {
  size_t i = 0;
  if (s.ascii()) { Parts q(s); const char *p = s.p; size_t n = s.n; while (true) { while (i < n && sp(p[i])) ++i; if (i >= n) break; size_t j = i; while (i < n && !sp(p[i])) ++i; q.add(j, i - j); } return q.list(); }
  auto r = mk<List<Str>>();
  size_t k; while (true) { while (i < s.n && is_space_at(s, i, k)) i += k; if (i >= s.n) break; size_t j = i; while (i < s.n && !is_space_at(s, i, k)) i += k; r->v.push_back(s.sub(j, i - j)); }
  return r;
}
inline Str m_strip(const Str &s, int);
inline Ref<List<Str>> m_split(const Str &s, None, Int m, int L) { // whitespace, limited
  auto r = mk<List<Str>>(); if (m.v < 0) return m_split(s, L); size_t i = 0, k; int64_t c = 0;
  while (true) { while (i < s.n && is_space_at(s, i, k)) i += k; if (i >= s.n) break; if (c++ >= m.i()) { size_t e = s.n; r->v.push_back(s.sub(i, e - i)); break; } size_t j = i; while (i < s.n && !is_space_at(s, i, k)) i += k; r->v.push_back(s.sub(j, i - j)); }
  return r;
}
inline Ref<List<Str>> m_split(const Str &s, const Str &d, Int m, int L) {
  if (!d.n) fail(E_Value, "empty separator", L);
  Parts r(s); size_t i = 0; int64_t c = m.v < 0 ? INT64_MAX : m.i();
  while (c-- > 0) { const char *q = d.n == 1 ? (const char *)memchr(s.p + i, d.p[0], s.n - i) : (const char *)memmem(s.p + i, s.n - i, d.p, d.n); if (!q) break; r.add(i, q - s.p - i); i = q - s.p + d.n; }
  r.add(i, s.n - i); return r.list();
}
template <class T> bool is_none(const T &x);
inline Ref<List<Str>> m_split(const Str &s, const Str &d, int L) { return m_split(s, d, Int(-1), L); }
template <class S> Ref<List<Str>> split_any(const Str &s, const S &d, Int m, bool limited, int L) {
  if (is_none(d)) return limited ? m_split(s, None(), m, L) : m_split(s, L);
  return m_split(s, want<Str>(d, L), m, L);
}
inline int64_t bfind(const Str &s, const Str &d, size_t from = 0) { if (from > s.n) return -1; if (!d.n) return from; auto q = (const char *)memmem(s.p + from, s.n - from, d.p, d.n); return q ? q - s.p : -1; }
inline int64_t brfind(const Str &s, const Str &d) { for (int64_t i = (int64_t)s.n - (int64_t)d.n; i >= 0; --i) if (!memcmp(s.p + i, d.p, d.n)) return i; return -1; }
inline Ref<List<Str>> m_rsplit(const Str &s, const Str &d, Int m, int L) {
  if (!d.n) fail(E_Value, "empty separator", L); auto r = mk<List<Str>>(); Str t = s; int64_t c = m.v < 0 ? INT64_MAX : m.i();
  while (c-- > 0) { int64_t q = brfind(t, d); if (q < 0) break; r->v.push_back(t.sub(q + d.n, t.n - q - d.n)); t = t.sub(0, q); }
  r->v.push_back(t); std::reverse(r->v.begin(), r->v.end()); return r;
}
inline Int cpos(const Str &s, int64_t b) { if (b < 0) return Int(-1); return Int(s.ascii() ? b : (int64_t)slen(s.sub(0, b))); }
inline Int m_find(const Str &s, const Str &d, int) { return cpos(s, bfind(s, d)); }
inline Int m_find(const Str &s, const Str &d, Int a, int) { int64_t n = len_(s), k = a.small() ? a.i() : n + 1; if (k < 0) k = std::max<int64_t>(0, k + n); if (k > n) return Int(-1); return cpos(s, bfind(s, d, s.ascii() ? k : bytepos(s, k))); }
inline Int m_index(const Str &s, const Str &d, Int a, int L) { Int r = m_find(s, d, a, L); if (r.v < 0) fail(E_Value, "substring not found", L); return r; }
inline Int m_rfind(const Str &s, const Str &d, int) { return cpos(s, brfind(s, d)); }
inline Int m_index(const Str &s, const Str &d, int L) { int64_t k = bfind(s, d); if (k < 0) fail(E_Value, "substring not found", L); return cpos(s, k); }
inline Int m_rindex(const Str &s, const Str &d, int L) { int64_t k = brfind(s, d); if (k < 0) fail(E_Value, "substring not found", L); return cpos(s, k); }
inline Int m_count(const Str &s, const Str &d, int) { if (!d.n) return Int((int64_t)slen(s) + 1); int64_t c = 0, i = 0; while ((i = bfind(s, d, i)) >= 0) { ++c; i += d.n; } return Int(c); }
inline Str m_lstrip(const Str &s, int) { size_t i = 0, k; while (i < s.n && is_space_at(s, i, k)) i += k; return s.sub(i, s.n - i); }
inline Str m_rstrip(const Str &s, int) { size_t e = s.n; while (e) { size_t j = e - 1, k; while (j && (s.p[j] & 0xc0) == 0x80) --j; if (!is_space_at(s, j, k)) break; e = j; } return s.sub(0, e); }
inline Str m_strip(const Str &s, int L) { return m_rstrip(m_lstrip(s, L), L); }
inline bool has_cp(const Str &c, const char *p, size_t n) { for (size_t i = 0; i < c.n;) { size_t k = u8len(c.p[i]); if (k == n && !memcmp(c.p + i, p, n)) return true; i += k; } return false; }
inline Str m_lstrip(const Str &s, const Str &c, int) { size_t i = 0; while (i < s.n) { size_t k = u8len(s.p[i]); if (!has_cp(c, s.p + i, k)) break; i += k; } return s.sub(i, s.n - i); }
inline Str m_rstrip(const Str &s, const Str &c, int) { size_t e = s.n; while (e) { size_t j = e - 1; while (j && (s.p[j] & 0xc0) == 0x80) --j; if (!has_cp(c, s.p + j, e - j)) break; e = j; } return s.sub(0, e); }
inline Str m_strip(const Str &s, const Str &c, int L) { return m_rstrip(m_lstrip(s, c, L), c, L); }
inline bool m_startswith(const Str &s, const Str &d, int) { return s.n >= d.n && !memcmp(s.p, d.p, d.n); }
inline bool m_endswith(const Str &s, const Str &d, int) { return s.n >= d.n && !memcmp(s.p + s.n - d.n, d.p, d.n); }
template <class... T> bool m_startswith(const Str &s, const std::tuple<T...> &d, int L) { return std::apply([&](auto &...x) { return (m_startswith(s, x, L) || ...); }, d); }
template <class... T> bool m_endswith(const Str &s, const std::tuple<T...> &d, int L) { return std::apply([&](auto &...x) { return (m_endswith(s, x, L) || ...); }, d); }
template <class V> bool m_startswith(const Str &s, const Vt<V> &d, int L) { for (auto &x : d.r->v) if (m_startswith(s, x, L)) return true; return false; }
template <class V> bool m_endswith(const Str &s, const Vt<V> &d, int L) { for (auto &x : d.r->v) if (m_endswith(s, x, L)) return true; return false; }
inline Str m_removeprefix(const Str &s, const Str &d, int L) { return m_startswith(s, d, L) ? s.sub(d.n, s.n - d.n) : s; }
inline Str m_removesuffix(const Str &s, const Str &d, int L) { return d.n && m_endswith(s, d, L) ? s.sub(0, s.n - d.n) : s; }
template <class F> bool all_cp(const Str &s, F f) { if (!s.n) return false; for (size_t i = 0; i < s.n;) if (!f(u8get(s.p, i))) return false; return true; }
#define CLS(NAME, TEST, TAB) inline bool NAME(const Str &s, int) { return all_cp(s, [](uint32_t c) { return c < 128 ? (bool)(TEST) : in_ranges(TAB, c); }); }
CLS(m_isdigit, c >= '0' && c <= '9', uni_digit)
CLS(m_isdecimal, c >= '0' && c <= '9', uni_decimal)
CLS(m_isnumeric, c >= '0' && c <= '9', uni_numeric)
CLS(m_isalpha, isalpha(c), uni_alpha)
CLS(m_isalnum, isalnum(c), uni_alnum)
CLS(m_isspace, sp(c), uni_space)
inline bool m_isascii(const Str &s, int) { return s.ascii(); }
inline bool is_small(uint32_t c) { return c < 128 ? c >= 'a' && c <= 'z' : in_ranges(uni_small, c); }
inline bool is_capital(uint32_t c) { return c < 128 ? c >= 'A' && c <= 'Z' : in_ranges(uni_capital, c); }
inline bool is_titled(uint32_t c) { return c >= 128 && in_ranges(uni_titled, c); }
inline bool m_isupper(const Str &s, int) { bool r = false; for (size_t i = 0; i < s.n;) { uint32_t c = u8get(s.p, i); if (is_small(c) || is_titled(c)) return false; r |= is_capital(c); } return r; }
inline bool m_islower(const Str &s, int) { bool r = false; for (size_t i = 0; i < s.n;) { uint32_t c = u8get(s.p, i); if (is_capital(c) || is_titled(c)) return false; r |= is_small(c); } return r; }
template <class M, size_t N> void put_mapped(std::string &o, const M (&m)[N], uint32_t c, const char *p, size_t n) {
  size_t a = 0, b = N; while (a < b) { size_t k = (a + b) / 2; if (m[k].c == c) { o += m[k].s; return; } if (m[k].c < c) a = k + 1; else b = k; } o.append(p, n);
}
inline Str m_upper(const Str &s, int) {
  std::string o; if (s.ascii()) { o = s.s(); for (auto &c : o) c = toupper(c); return mkstr(o); }
  for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (c < 128) o += (char)toupper(c); else put_mapped(o, map_upper, c, s.p + j, i - j); } return mkstr(o);
}
inline bool final_sigma(const Str &s, size_t i, size_t e) {
  auto cased = [](uint32_t c) { return c < 128 ? isalpha(c) != 0 : in_ranges(uni_cased, c); };
  auto skip = [](uint32_t c) { return c < 128 ? c == '\'' || c == '.' || c == ':' || c == '^' || c == '`' : in_ranges(uni_ignorable, c); };
  bool before = false; while (i) { do --i; while ((s.p[i] & 0xc0) == 0x80); size_t k = i; uint32_t c = u8get(s.p, k); if (skip(c)) continue; before = cased(c); break; }
  if (!before) return false; while (e < s.n) { uint32_t c = u8get(s.p, e); if (skip(c)) continue; return !cased(c); } return true;
}
inline Str m_lower(const Str &s, int) {
  std::string o; if (s.ascii()) { o = s.s(); for (auto &c : o) c = tolower(c); return mkstr(o); }
  for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (c < 128) o += (char)tolower(c); else if (c == 0x3a3) o += final_sigma(s, j, i) ? "\xcf\x82" : "\xcf\x83"; else put_mapped(o, map_lower, c, s.p + j, i - j); } return mkstr(o);
}
inline uint32_t rx_small(uint32_t c) {
  if (c == 0x130) return 'i';
  std::string t; u8put(t, c); std::string o; put_mapped(o, map_lower, c, t.data(), t.size()); size_t i = 0; return u8get(o.data(), i);
}
// One character, from j to i, in lower, upper or title case.
inline void put_small(std::string &o, const Str &s, size_t j, size_t i, uint32_t c) { if (c < 128) o += (char)tolower(c); else if (c == 0x3a3) o += final_sigma(s, j, i) ? "\xcf\x82" : "\xcf\x83"; else put_mapped(o, map_lower, c, s.p + j, i - j); }
inline void put_title(std::string &o, const Str &s, size_t j, size_t i, uint32_t c) { if (c < 128) o += (char)toupper(c); else put_mapped(o, map_title, c, s.p + j, i - j); }
inline Str m_capitalize(const Str &s, int) { std::string o; for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (j) put_small(o, s, j, i, c); else put_title(o, s, j, i, c); } return mkstr(o); }
inline Str m_title(const Str &s, int) {
  std::string o; bool w = false;
  for (size_t i = 0; i < s.n;) { size_t j = i; uint32_t c = u8get(s.p, i); if (w) put_small(o, s, j, i, c); else put_title(o, s, j, i, c); w = is_small(c) || is_capital(c) || is_titled(c); }
  return mkstr(o);
}
inline Str m_replace(const Str &s, const Str &a, const Str &b, int) {
  std::string o; if (!a.n) { for (size_t i = 0; i < s.n;) { o.append(b.p, b.n); size_t k = u8len(s.p[i]); o.append(s.p + i, k); i += k; } o.append(b.p, b.n); return mkstr(o); }
  size_t i = 0; int64_t q = bfind(s, a); if (q < 0) return s; while (q >= 0) { o.append(s.p + i, q - i); o.append(b.p, b.n); i = q + a.n; q = bfind(s, a, i); } o.append(s.p + i, s.n - i); return mkstr(o);
}
inline std::tuple<Str, Str, Str> m_partition(const Str &s, const Str &d, int L) { if (!d.n) fail(E_Value, "empty separator", L); int64_t k = bfind(s, d); if (k < 0) return {s, Str(), Str()}; return {s.sub(0, k), d, s.sub(k + d.n, s.n - k - d.n)}; }
inline std::tuple<Str, Str, Str> m_rpartition(const Str &s, const Str &d, int L) { if (!d.n) fail(E_Value, "empty separator", L); int64_t k = brfind(s, d); if (k < 0) return {Str(), Str(), s}; return {s.sub(0, k), d, s.sub(k + d.n, s.n - k - d.n)}; }
inline Ref<List<Str>> m_splitlines(const Str &s, int) {
  auto r = mk<List<Str>>(); size_t i = 0;
  while (i < s.n) { size_t j = i, k = 0; while (i < s.n) { unsigned char c = s.p[i]; if ((c >= 10 && c <= 13) || (c >= 0x1c && c <= 0x1e)) { k = c == 13 && i + 1 < s.n && s.p[i + 1] == 10 ? 2 : 1; break; } if (c == 0xc2 && (unsigned char)s.p[i + 1] == 0x85) { k = 2; break; } if (c == 0xe2 && (unsigned char)s.p[i + 1] == 0x80 && ((unsigned char)s.p[i + 2] == 0xa8 || (unsigned char)s.p[i + 2] == 0xa9)) { k = 3; break; } ++i; } r->v.push_back(s.sub(j, i - j)); i += k; }
  return r;
}
inline Str pad(const Str &s, Int w, const Str &f, int mode, int L) { if (slen(f) != 1) fail(E_Type, "The fill character must be exactly one character long", L); int64_t n = slen(s), p = w.i() - n; if (p <= 0) return s; int64_t l = mode == 0 ? 0 : mode == 1 ? p : p / 2 + (p & w.i() & 1); std::string o; for (int64_t i = 0; i < l; ++i) o.append(f.p, f.n); o.append(s.p, s.n); for (int64_t i = l; i < p; ++i) o.append(f.p, f.n); return mkstr(o); }
inline Str m_ljust(const Str &s, Int w, const Str &f, int L) { return pad(s, w, f, 0, L); }
inline Str m_rjust(const Str &s, Int w, const Str &f, int L) { return pad(s, w, f, 1, L); }
inline Str m_center(const Str &s, Int w, const Str &f, int L) { return pad(s, w, f, 2, L); }
inline Str m_ljust(const Str &s, Int w, int L) { return pad(s, w, S_(" "), 0, L); }
inline Str m_rjust(const Str &s, Int w, int L) { return pad(s, w, S_(" "), 1, L); }
inline Str m_center(const Str &s, Int w, int L) { return pad(s, w, S_(" "), 2, L); }
inline Str m_zfill(const Str &s, Int w, int) { int64_t p = w.i() - (int64_t)slen(s); if (p <= 0) return s; std::string o; size_t k = s.n && (s.p[0] == '-' || s.p[0] == '+'); o.append(s.p, k); o.append(p, '0'); o.append(s.p + k, s.n - k); return mkstr(o); }
template <class X> Str m_join(const Str &s, X &&x, int L) {
  if constexpr (std::is_same_v<D<X>, Ref<List<Str>>>) {
    auto &v = x->v; if (v.empty()) return Str(); if (v.size() == 1) return v[0];
    size_t n = s.n * (v.size() - 1); for (auto &y : v) n += y.n; if (!n) return Str();
    Buf *b = newbuf(n); char *d = b->d; bool f = true;
    for (auto &y : v) { if (!f) { copy(d, s.p, s.n); d += s.n; } f = false; copy(d, y.p, y.n); d += y.n; }
    b->ascii = all_ascii(b->d, n); return Str(b, b->d, n);
  }
  Scratch q; std::string &o = q.o; bool f = true;
  each(x, L, [&](auto &&y) { if (!f) o.append(s.p, s.n); f = false; if constexpr (std::is_same_v<D<decltype(y)>, Str>) o.append(y.p, y.n); else { Str z = want<Str>(y, L); o.append(z.p, z.n); } return true; });
  return mkstr(o);
}
COLD inline Int int_slow(const Str &s, Int base, int L) {
  if (base.v != 0 && (cmp(base, Int(2)) < 0 || cmp(base, Int(36)) > 0)) fail(E_Value, "int() base must be >= 2 and <= 36, or 0", L);
  Str t = m_strip(s, L); std::string o; bool dig = false, ok = t.n > 0; size_t i = 0; int b = base.i();
  if (i < t.n && (t.p[i] == '-' || t.p[i] == '+')) { if (t.p[i] == '-') o = "-"; ++i; }
  if (i + 1 < t.n && t.p[i] == '0') { char c = t.p[i + 1] | 32; int w = c == 'x' ? 16 : c == 'b' ? 2 : c == 'o' ? 8 : 0; if (w && (b == w || b == 0)) { i += 2; b = w; if (i < t.n && t.p[i] == '_') ++i; } }
  if (b == 0) b = 10;
  while (i < t.n && ok) {
    if (t.p[i] == '_') { ok = dig; dig = false; ++i; continue; }
    uint32_t c = u8get(t.p, i); int v = c < 128 ? (isdigit(c) ? c - '0' : isalpha(c) ? (c | 32) - 'a' + 10 : 99) : 99;
    if (c >= 128 && in_ranges(uni_decimal, c)) for (auto &r : uni_decimal) if (c >= r[0] && c <= r[1]) v = (c - r[0]) % 10;
    if (v >= b) { ok = false; break; } o += v < 10 ? '0' + v : 'a' + v - 10; dig = true;
  }
  if (!ok || !dig) { std::string m = "invalid literal for int() with base "; put_int(m, base); m += ": "; std::string q; put_quoted(q, s); size_t k = 0; for (int i = 0; i < 200 && k < q.size(); ++i) k += u8len(q[k]); m += q.substr(0, k); fail(E_Value, mkstr(m), L); }
  if (b & (b - 1)) if (size_t n = o.size() - (o[0] == '-'); max_digits && n > (size_t)max_digits) too_long(n);
  return norm(mpz_class(o, b));
}
template <bool P = false> HOT Int int_(const Str &s, int L) {
  if (LIKELY(s.n && s.n <= 18)) { int64_t v = 0; size_t i = s.p[0] == '-' && s.n > 1; for (; i < s.n; ++i) { unsigned d = (unsigned char)s.p[i] - '0'; if (UNLIKELY(d > 9)) return int_slow(s, Int(10), L); v = v * 10 + d; } return Int(s.p[0] == '-' ? -v : v); }
  return int_slow(s, Int(10), L);
}
template <bool P = false> HOT Int int_(Int a, int) { return a; }
template <bool P = false> HOT Int int_(bool a, int) { return num(a); }
template <bool P = false> inline Int int_(double d, int L) { if (std::isnan(d)) fail(E_Value, "cannot convert float NaN to integer", L); if (std::isinf(d)) fail(E_Overflow, "cannot convert float infinity to integer", L); return norm(mpz_class(std::trunc(d))); }
inline double float_(const Str &s, int L) {
  Str t = m_strip(s, L); std::string o; bool ok = t.n > 0 && t.ascii(); for (size_t i = 0; i < t.n; ++i) { char c = t.p[i]; if (c == '_') { ok = ok && i && i + 1 < t.n && isdigit(t.p[i - 1]) && isdigit(t.p[i + 1]); continue; } o += c; if (c == 'x' || c == 'X' || c == 'p' || c == 'P' || c == '(') ok = false; }
  char *e = nullptr; double d = ok ? strtod(o.c_str(), &e) : 0; if (!ok || e != o.c_str() + o.size()) { std::string m = "could not convert string to float: "; put_quoted(m, s); fail(E_Value, mkstr(m), L); } return d;
}
template <class T> requires(is_num<T>) double float_(T a, int) { return dbl(a); }
template <class A, class B> double truediv(A a, B b, int L) {
  double y = dbl(b); if (y == 0) fail(E_ZeroDiv, std::is_same_v<A, double> || std::is_same_v<B, double> ? "float division by zero" : "division by zero", L);
  if constexpr (!std::is_same_v<A, double> && !std::is_same_v<B, double>) { Int p = num(a), q = num(b); if (!(p.small() && q.small() && std::llabs(p.i()) < (1LL << 53) && std::llabs(q.i()) < (1LL << 53))) {
    // Correctly rounded: scale to 55+ quotient bits and fold the remainder into a sticky bit.
    mpz_class n = abs(p.z()), d = abs(q.z()); if (sgn(n) == 0) return 0; long s = (long)mpz_sizeinbase(d.get_mpz_t(), 2) - (long)mpz_sizeinbase(n.get_mpz_t(), 2) + 66; if (s > 0) n <<= s; else d <<= -s;
    mpz_class z, r; mpz_tdiv_qr(z.get_mpz_t(), r.get_mpz_t(), n.get_mpz_t(), d.get_mpz_t()); long k = (long)mpz_sizeinbase(z.get_mpz_t(), 2) - 64; mpz_class lo = z & ((mpz_class(1) << k) - 1); z >>= k; unsigned long m = z.get_ui() | (sgn(r) || sgn(lo) ? 1ul : 0ul);
    double o = std::ldexp((double)m, k - s); if (std::isinf(o)) fail(E_Overflow, "integer division result too large for a float", L); return (sgn(p.z()) < 0) != (sgn(q.z()) < 0) ? -o : o; } }
  return dbl(a) / y;
}
inline double fmod_(double a, double b, int L) { if (b == 0) fail(E_ZeroDiv, "float modulo by zero", L); double r = std::fmod(a, b); if (r != 0) { if ((b < 0) != (r < 0)) r += b; } else r = std::copysign(0.0, b); return r; }
inline double ffloor(double a, double b, int L) { if (b == 0) fail(E_ZeroDiv, "float floor division by zero", L); double m = std::fmod(a, b), q = (a - m) / b; if (m != 0 && ((b < 0) != (m < 0))) q -= 1; if (q != 0) { double f = std::floor(q); if (q - f > 0.5) f += 1; return f; } return std::copysign(0.0, a / b); }
inline std::tuple<double, double> divmod_(double a, double b, int L) { if (b == 0) fail(E_ZeroDiv, "float divmod()", L); return {ffloor(a, b, L), fmod_(a, b, L)}; }
inline double fpow(double a, double b, int L) { if (a == 0 && b < 0) fail(E_ZeroDiv, "0.0 cannot be raised to a negative power", L); if (a < 0 && b != std::floor(b)) stop("complex results are not supported", L); double r = std::pow(a, b); if (std::isinf(r) && !std::isinf(a) && !std::isinf(b)) fail(E_Overflow, "(34, 'Numerical result out of range')", L); return r; }
inline Int round_(double d, int L) { return int_(std::nearbyint(d), L); }
inline double round_(double d, Int n, int) { if (std::isnan(d) || std::isinf(d) || n.i() > 300) return d; if (n.v < 0) { double p = std::pow(10.0, (double)-n.i()); return std::nearbyint(d / p) * p; } char b[700]; snprintf(b, 700, "%.*f", (int)n.i(), d); return strtod(b, nullptr); }
inline Int round_(Int a, int) { return a; }
inline Int round_(Int a, Int n, int L) {
  if (!lt(n, Int(0), L)) return a;
  Int p = ipow(Int(10), neg(n), L), q = floordiv(a, p, L), r = mul(mod(a, p, L), Int(2));
  if (lt(p, r, L) || (eq(p, r) && eq(mod(q, Int(2), L), Int(1)))) q = add(q, Int(1));
  return mul(q, p); }
inline Int ord_far(const Str &s, int L) { if (slen(s) != 1) fail(E_Type, concat(T_("ord() expected a character, but string of length "), Int((int64_t)slen(s)), T_(" found")), L); size_t i = 0; return Int((int64_t)u8get(s.p, i)); }
HOT Int ord_(const Str &s, int L) { return LIKELY(s.n == 1 && !(s.p[0] & 0x80)) ? Int((int64_t)s.p[0]) : ord_far(s, L); }
inline Str chr_(Int a, int L) { if ((uint64_t)a.v < 256 && a.small()) return Str(ONES.d + a.v, 1); if (a.v < 0 || !a.small() || a.i() > 0x10ffff) fail(E_Value, "chr() arg not in range(0x110000)", L); std::string o; u8put(o, a.i()); return mkstr(o); }


// ---------- unpacking ----------
[[noreturn]] COLD inline void unpack_fail(size_t want, size_t got, int L, const char *least = "") {
  char b[99]; if (got > want) snprintf(b, 99, "too many values to unpack (expected %zu)", want); else snprintf(b, 99, "not enough values to unpack (expected %s%zu, got %zu)", least, want, got);
  fail(E_Value, mkstr(b, strlen(b)), L); }
template <class T, size_t N> struct Pack { T a[N]; };
template <size_t N, bool P, class T, class X> Pack<T, N> unpack(X &&x, int L) {
  Pack<T, N> r; size_t n = 0; each(x, L, [&](auto &&y) { if (n == N) { ++n; return false; } r.a[n++] = co<T>(y); return true; });
if (CHECK(P, n != N)) unpack_fail(N, n, L);
  return r;
}
template <class T> void need(const Ref<List<T>> &x, size_t n, int L) { if (x->v.size() < n) unpack_fail(n, x->v.size(), L, "at least "); }

// ---------- input and output ----------
extern std::string out_buf;
// Text that is written only once it is complete, since making it can fail or print something itself.
template <class T> void put_whole(std::string &o, const T &x) {
  if constexpr (is_num<T> || std::is_same_v<T, Str> || std::is_same_v<T, None>) put(o, x); else { std::string s; put(s, x); o += s; }
}
inline std::vector<std::string> captures;  // what was printed before each open redirect_stdout block
inline None capture_() { captures.push_back(std::move(out_buf)); out_buf.clear(); return {}; }
inline Str captured_() { Str s = mkstr(out_buf); out_buf = std::move(captures.back()); captures.pop_back(); return s; }
inline void flush_out() { if (!captures.empty()) return; size_t i = 0; while (i < out_buf.size()) { ssize_t k = ::write(1, out_buf.data() + i, out_buf.size() - i); if (k <= 0) break; i += k; } out_buf.clear(); }
// A generator that is left while it still has a finally block to run, which would have to happen here.
inline int64_t watching = 0;
inline void left_early() { flush_out(); fprintf(stderr, "leaving a generator inside a try block that has finally, or inside a with block, is not supported by the experiment\n"); _exit(70); }
struct Watch { bool on = true; Watch() { ++watching; } ~Watch() { --watching; if (on) left_early(); } };
template <class... A> None print_(const Str &sep, const Str &end, bool err, const A &...a) {
  std::string e; std::string &o = err ? e : out_buf; bool f = true; ((f ? void(f = false) : put(o, sep), put_whole(o, a)), ...); put(o, end);
  if (err) { flush_out(); fwrite(e.data(), 1, e.size(), stderr); } else if (out_buf.size() > 1 << 16) flush_out(); return {};
}
struct Out { const Str &sep; bool first = true;
  template <class T> void one(const T &x) { if (!first) put(out_buf, sep); first = false; put_whole(out_buf, x); }
  template <class X> void all(X &&x, int L) { each(x, L, [&](auto &&y) { one(y); return true; }); } };
inline Int write_(const Str &s) { put(out_buf, s); if (out_buf.size() > 1 << 16) flush_out(); return Int((int64_t)slen(s)); }
struct In { Str all; size_t at = 0; bool got = false; int bad = 0; };  // bad: 0 stop on invalid UTF-8, 1 replace it, 2 drop it
extern In stdin_;
inline bool valid_utf8(const char *p, size_t n) { for (size_t i = 0; i < n;) { unsigned char c = p[i]; if (c < 0x80) { ++i; continue; } size_t k = u8len(c); if (c < 0xc2 || c > 0xf4 || i + k > n) return false; for (size_t j = 1; j < k; ++j) if ((p[i + j] & 0xc0) != 0x80) return false; size_t t = i; uint32_t u = u8get(p, t); if ((k == 3 && (u < 0x800 || (u >= 0xd800 && u < 0xe000))) || (k == 4 && (u < 0x10000 || u > 0x10ffff))) return false; i += k; } return true; }
// Python replaces each longest prefix of a valid sequence by one mark.
inline std::string repair(const char *p, size_t n, bool mark) {
  std::string o;
  for (size_t i = 0; i < n;) {
    unsigned char c = p[i]; if (c < 0x80) { o += (char)c; ++i; continue; }
    size_t k = c >= 0xc2 && c <= 0xf4 ? u8len(c) : 1, j = 1; unsigned lo = c == 0xe0 ? 0xa0 : c == 0xf0 ? 0x90 : 0x80, hi = c == 0xed ? 0x9f : c == 0xf4 ? 0x8f : 0xbf;
    while (j < k && i + j < n && (unsigned char)p[i + j] >= lo && (unsigned char)p[i + j] <= hi) { ++j; lo = 0x80; hi = 0xbf; }
    if (k > 1 && j == k) o.append(p + i, k); else if (mark) o += "\xef\xbf\xbd"; i += j;
  }
  return o;
}
inline void slurp(int L) {
  if (stdin_.got) return; stdin_.got = true; std::string s; size_t n = 0; s.resize(1 << 16);
  while (true) { ssize_t k = ::read(0, s.data() + n, s.size() - n); if (k <= 0) break; n += k; if (n == s.size()) s.resize(n * 2); }
  if (!all_ascii(s.data(), n) && !valid_utf8(s.data(), n)) { if (stdin_.bad) { stdin_.all = mkstr(repair(s.data(), n, stdin_.bad == 1)); return; } } else { stdin_.all = mkstr(s.data(), n); return; }
  fail(E_Unicode, "input is not valid UTF-8", L);
}
inline Str read_(int L) { slurp(L); Str r = stdin_.all.sub(stdin_.at, stdin_.all.n - stdin_.at); stdin_.at = stdin_.all.n; return r; }
inline Str readline_(int L) { slurp(L); if (stdin_.at >= stdin_.all.n) return Str(); auto q = (const char *)memchr(stdin_.all.p + stdin_.at, '\n', stdin_.all.n - stdin_.at); size_t e = q ? q - stdin_.all.p + 1 : stdin_.all.n; Str r = stdin_.all.sub(stdin_.at, e - stdin_.at); stdin_.at = e; return r; }
inline Str input_(int L) { Str r = readline_(L); if (!r.n) fail(E_EOF, "EOF when reading a line", L); return r.p[r.n - 1] == '\n' ? r.sub(0, r.n - 1) : r; }
struct StdinCur { int L; Str s; bool next() { s = readline_(L); return s.n; } Str get() { return s; } };
template <class T> [[noreturn]] None exit_(const T &x, int L) {
  if constexpr (is_un<T>::value) { std::visit([&](auto &&y) { exit_(y, L); }, x.v); __builtin_unreachable(); }
  else if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) throw PyErr{E_Exit, x ? S_("1") : S_("0"), -1};
  else if constexpr (std::is_same_v<T, Int>) throw PyErr{E_Exit, str_(x), -1}; else if constexpr (std::is_same_v<T, None>) throw PyErr{E_Exit, S_("0"), -1, -1}; else throw PyErr{E_Exit, str_(x), L}; }
// The attribute code of a caught SystemExit.
template <class T> T exit_code_(const PyErr &e, int L) {
  if (e.kind != E_Exit) fail(E_Attr, concat(T_("'"), tyname_(e), T_("' object has no attribute 'code'")), L);
  auto give = [&](auto x) -> T { if constexpr (std::is_same_v<T, decltype(x)>) return x; else if constexpr (in_un<decltype(x), T>::value) return co<T>(x); else stop("this exit status is not supported", L); };
  if (e.many == -1) return give(None());
  if (e.line < 0) return give(Int(atol(e.msg.s().c_str())));
  return give(e.msg);
}
struct Depth { int L; Depth(int l) : L(l) { if (++d > max) { --d; fail(E_Recursion, "maximum recursion depth exceeded", l); } } ~Depth() { --d; } static inline int d = 0, max = 990; };
inline None set_limit(Int n, int L) { if (n.v < 2) fail(E_Value, "recursion limit must be greater or equal than 1", L); Depth::max = n.small() ? (int)std::clamp<int64_t>(n.i() - 10, 1, 1000000) : 1000000; return {}; }
template <class A, class... K> HOT bool isk(const A &x) {
  if constexpr (is_un<A>::value) return std::visit([](auto &&y) { return (alike<D<decltype(y)>, K> || ...); }, x.v); else return (alike<A, K> || ...); }
template <class... T> Int int_(const Un<T...> &u, int L) { return std::visit([&](auto &&y) -> Int { if constexpr (requires { int_(y, L); }) return int_(y, L); else fail(E_Type, "int() argument must be a string or a number", L); }, u.v); }
template <class T> [[noreturn]] T dead(int L) { fail(E_Dead, "an operation that always fails", L); }
// Numeric operators on values that may be int or float.
#define EXOP(N, FD, FF) inline Dec N##_d(const Dec &a, const Dec &b, int L) { return FD(a, b, L); } inline auto N##_f(const Frac &a, const Frac &b, int L) { return FF(a, b, L); }
EXOP(x_add, d_add, f_add) EXOP(x_sub, d_sub, f_sub) EXOP(x_mul, d_mul, f_mul) EXOP(x_fdiv, d_fdiv, f_fdiv) EXOP(x_mod, d_mod, f_mod) EXOP(x_div, d_div, f_div)
#define NUMOP(NAME, EX, II, DD) template <class A, class B> HOT auto NAME(const A &a, const B &b, int L) { (void)L; auto x = num(a); auto y = num(b); if constexpr ((std::is_same_v<A, Frac> && std::is_same_v<B, double>) || (std::is_same_v<A, double> && std::is_same_v<B, Frac>)) { double p = dbl(x), q = dbl(y); return DD; } else if constexpr (std::is_same_v<A, Dec> || std::is_same_v<B, Dec>) return EX##_d(dec_(x), dec_(y), L); else if constexpr (std::is_same_v<A, Frac> || std::is_same_v<B, Frac>) return EX##_f(frac_(x), frac_(y), L); else if constexpr (std::is_same_v<decltype(x), Int> && std::is_same_v<decltype(y), Int>) return II; else { double p = dbl(x), q = dbl(y); return DD; } }
NUMOP(o_add, x_add, add(x, y), p + q) NUMOP(o_sub, x_sub, sub(x, y), p - q) NUMOP(o_mul, x_mul, mul(x, y), p * q)
NUMOP(o_fdiv, x_fdiv, floordiv<>(x, y, L), ffloor(p, q, L)) NUMOP(o_mod, x_mod, mod<>(x, y, L), fmod_(p, q, L)) NUMOP(o_div, x_div, truediv(x, y, L), truediv(p, q, L)) inline Dec x_pow_d(const Dec &a, const Dec &n, int L) {
  fin(a, L); fin(n, L);
  if (n.e) stop("this power of a decimal is not supported by the experiment", L);
  Int k = sgnd(n);
  if (!k.v) { if (!a.c.v) fail(E_InvalidOp, "[<class 'decimal.InvalidOperation'>]", L); return {Int(1), 0, false}; }
  if (!k.small()) stop("this power of a decimal is not supported by the experiment", L);
  bool under = k.v < 0; int64_t m = std::abs(k.i()); bool ng = a.neg && m % 2;
  if (!a.c.v) return under ? Dec{Int(0), INF_E, ng} : Dec{Int(0), 0, ng};
  Dec b = d_abs_(a);
  if (under && cmp_dec(b, {Int(1), 0, false}) == 0) return {Int(1), 0, ng};
  // Rounded at every step, with the extra digits that Python's own library keeps.
  Keep keep(PREC + digits_(n.c) + 2 + under);
  if (under) b = d_div({Int(1), 0, false}, b, L);
  Dec r = b;
  for (int64_t bit = (int64_t(1) << (63 - __builtin_clzll(m))) >> 1; bit; bit >>= 1) { r = d_mul(r, r, L); if (m & bit) r = d_mul(r, b, L); }
  PREC = keep.p; CTXR = keep.r; r.neg = ng; return fix(r, L);
}
inline Frac x_pow_f(const Frac &a, const Frac &n, int L) {
  if (n.n.v >= 0) return {ipow(a.n, n.n, L), ipow(a.d, n.n, L)};
  if (!a.n.v) fail(E_ZeroDiv, concat(T_("Fraction("), str_(ipow(a.d, neg(n.n), L)), T_(", 0)")), L);
  Int p = ipow(a.d, neg(n.n), L), q = ipow(a.n, neg(n.n), L); return lt(q, Int(0), L) ? Frac{neg(p), neg(q)} : Frac{p, q}; }
template <class T> T ipow_any(Int a, Int b, int L) { if (b.v < 0 && a.v != 0) return T(fpow(dbl(a), dbl(b), L)); return T(ipow(a, b, L)); }
NUMOP(o_pow, x_pow, ipow(x, y, L), fpow(p, q, L))
template <class R, class A, class B, class F> R bin(const A &a, const B &b, F f) {
  if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return bin<R>(x, b, f); }, a.v); else if constexpr (is_un<B>::value) return std::visit([&](auto &&y) { return bin<R>(a, y, f); }, b.v); else return co<R>(f(a, b)); }
template <class R, class A, class F> R una(const A &a, F f) { if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return una<R>(x, f); }, a.v); else return co<R>(f(a)); }
template <class R, class A, class B> R c_add(const A &a, const B &b) { if constexpr (std::is_same_v<A, Int> && std::is_same_v<B, Int>) return co<R>(add(a, b)); else return bin<R>(a, b, [](auto &x, auto &y) { if constexpr (requires { num(x); num(y); }) return o_add(x, y, 0); else { bad_op("+", x, y, 0); return Int(0); } }); }
template <class R, class A, class B> R c_sub(const A &a, const B &b) { if constexpr (std::is_same_v<A, Int> && std::is_same_v<B, Int>) return co<R>(sub(a, b)); else return bin<R>(a, b, [](auto &x, auto &y) { if constexpr (requires { num(x); num(y); }) return o_sub(x, y, 0); else { bad_op("-", x, y, 0); return Int(0); } }); }
#define DYN(NAME, STR1, STR2) template <class R, class A, class B> R NAME(const A &a, const B &b, int L) { \
  if constexpr (is_un<A>::value) return std::visit([&](auto &&x) { return NAME<R>(x, b, L); }, a.v); else if constexpr (is_un<B>::value) return std::visit([&](auto &&y) { return NAME<R>(a, y, L); }, b.v); \
  else if constexpr (is_num<A> && is_num<B>) return co<R>(NAME##_n(num(a), num(b))); STR1 STR2 else bad_op(#NAME[4] == 'a' ? "+" : "*", a, b, L); }
HOT Int dyn_add_n(Int a, Int b) { return add(a, b); } HOT Int dyn_mul_n(Int a, Int b) { return mul(a, b); }
DYN(dyn_add, else if constexpr (std::is_same_v<A, Str> && std::is_same_v<B, Str>) return co<R>(cat(a, b));, )
DYN(dyn_mul, else if constexpr (std::is_same_v<A, Str> && is_num<B>) return co<R>(rep(a, num(b), L));, else if constexpr (is_num<A> && std::is_same_v<B, Str>) return co<R>(rep(b, num(a), L));)
inline double neg(double a) { return -a; } inline double abs_(double a) { return std::fabs(a); }
inline Dec neg(const Dec &a) { return d_neg(a, 0); } template <class T> T pos_(T a) { return a; } inline Dec pos_(Dec a) { if (a.e >= INF_E) return a; a = fix(a, 0); a.neg = a.c.v && a.neg; return a; } inline Dec abs_(const Dec &a) { return d_abs(a, 0); } inline Frac neg(const Frac &a) { return f_neg(a); } inline Frac abs_(const Frac &a) { return {abs_(a.n), a.d}; }
inline Dec num(const Dec &a) { return a; } inline Frac num(const Frac &a) { return a; }
// Where an object is, for the identity of a method taken from it.
template <class T> const void *same_ptr(const T &a) {
  if constexpr (wrapped<T>) return same_ptr(plain(a)); else if constexpr (is_un<T>::value) return std::visit([](auto &&x) { return same_ptr(x); }, a.v);
  else if constexpr (is_ref<T>::value) return a.p; else return (const void *)hash_(a); }
template <class T> struct vt_of { static constexpr bool value = is_vt<T>::value || is_tup<T>::value; };
template <class T, class U> bool same_part(const T &a, const U &b);
// Tuples are values here, so whether two are the same object is decided by their parts, whatever types the parts were given.
template <class T, class U> bool same_tuple(const T &a, const U &b) {
  if constexpr (is_tup<T>::value && is_tup<U>::value) {
    if constexpr (std::tuple_size_v<T> != std::tuple_size_v<U>) return false;
    else return [&]<size_t... I>(std::index_sequence<I...>) { return (same_part(std::get<I>(a), std::get<I>(b)) && ...); }(std::make_index_sequence<std::tuple_size_v<T>>());
  } else if constexpr (is_tup<T>::value) return same_tuple(b, a);
  else if constexpr (is_tup<U>::value) {
    if (a.r->v.size() != std::tuple_size_v<U>) return false;
    return [&]<size_t... I>(std::index_sequence<I...>) { return (same_part((typename T::E)a.r->v[I], std::get<I>(b)) && ...); }(std::make_index_sequence<std::tuple_size_v<U>>());
  } else {
    if ((const void *)a.r.p == (const void *)b.r.p) return true; if (a.r->v.size() != b.r->v.size()) return false;
    for (size_t i = 0; i < a.r->v.size(); ++i) if (!same_part((typename T::E)a.r->v[i], (typename U::E)b.r->v[i])) return false;
    return true;
  }
}
template <class T, class U> HOT bool same_obj(const T &a, const U &b) {
  if constexpr (is_un<T>::value) return std::visit([&](auto &&x) { return same_obj(x, b); }, a.v);
  else if constexpr (is_un<U>::value) return std::visit([&](auto &&y) { return same_obj(a, y); }, b.v);
  else if constexpr ((std::is_same_v<T, bool> || std::is_same_v<T, Bool>) && (std::is_same_v<U, bool> || std::is_same_v<U, Bool>)) return (bool)a == (bool)b;
  else if constexpr (wrapped<T> && wrapped<U> && std::is_same_v<T, U>) return same_obj(plain(a), plain(b));
  else if constexpr (vt_of<T>::value && vt_of<U>::value) return same_tuple(a, b);
  else if constexpr (std::is_same_v<T, U>) {
    // Whether equal text is the same object is up to the implementation; here it is when the characters are shared.
    if constexpr (is_ref<T>::value) return a.p == b.p; else if constexpr (std::is_same_v<T, Str>) return a.p == b.p && a.n == b.n; else return eq(a, b);
  } else return false; }
template <class T, class U> bool same_part(const T &a, const U &b) {
  if constexpr (is_un<T>::value) return std::visit([&](auto &&x) { return same_part(x, b); }, a.v);
  else if constexpr (is_un<U>::value) return std::visit([&](auto &&y) { return same_part(a, y); }, b.v);
  else if constexpr (std::is_same_v<T, U> && !is_ref<T>::value && !vt_of<T>::value && !wrapped<T>) return eq(a, b);  // text and numbers by value
  else return same_obj(a, b); }
template <class T> bool is_exc(const T &x, std::initializer_list<int> ks) {
  if constexpr (is_un<T>::value) return std::visit([&](auto &&y) { return is_exc(y, ks); }, x.v);
  else if constexpr (std::is_same_v<T, PyErr>) { for (int k : ks) if (err_is(x.kind, k)) return true; return false; }
  else return false; }
template <class T> HOT bool is_none(const T &x) { if constexpr (std::is_same_v<T, None>) return true; else if constexpr (is_un<T>::value) { if constexpr (in_un<None, T>::value) return std::holds_alternative<None>(x.v); else return false; } else return false; }
// Classes of the same name in different files have names that differ in a part between two marks, which is not shown.
inline std::string bare(const char *n) {
  std::string s = n;
  for (size_t a; (a = s.find("\307\200")) != std::string::npos;) { size_t b = s.find("\307\200", a + 2); if (b == std::string::npos) break; s.erase(a, b + 2 - a); }
  return s;
}
inline Str bare_(const Str &x) { return memmem(x.p, x.n, "\307\200", 2) ? mkstr(bare(x.s().c_str())) : x; }
template <class T> Str fullname_(const T &x) {
  if constexpr (std::is_same_v<T, Cls>) return S_("type"); else
  if constexpr (wrapped<T>) return fullname_(plain(x)); else
  if constexpr (is_un<T>::value) return std::visit([](auto &&y) { return fullname_(y); }, x.v);
  else {
    const char *n = "";
    if constexpr (std::is_same_v<T, None>) n = "NoneType"; else if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) n = "bool"; else if constexpr (std::is_same_v<T, Int>) n = "int"; else if constexpr (std::is_same_v<T, double>) n = "float"; else if constexpr (std::is_same_v<T, Str>) n = "str";
    else if constexpr (std::is_same_v<T, PyErr>) { untold(x.msg); if (x.kind == E_Dead) unknown_error(x.line); n = err_name[x.kind]; if (auto d = strrchr(n, '.')) n = d + 1; } else if constexpr (std::is_same_v<T, Dec>) n = "Decimal"; else if constexpr (std::is_same_v<T, Frac>) n = "Fraction"; else if constexpr (std::is_same_v<T, Date>) n = "date"; else if constexpr (std::is_same_v<T, Dtm>) n = "datetime"; else if constexpr (std::is_same_v<T, Delta>) n = "timedelta";
    else if constexpr (is_tup<T>::value || is_vt<T>::value) n = "tuple"; else if constexpr (requires { x->cls; }) n = x->cls;
    else if constexpr (requires { x->mode; x->live; }) { if constexpr (requires { requires std::is_same_v<D<decltype(x->e[0].v)>, Unit>; }) n = x->mode == 4 ? "frozenset" : "set"; else n = x->mode == 1 ? "defaultdict" : x->mode == 2 ? "Counter" : x->mode == 3 ? "OrderedDict" : "dict"; }
    else if constexpr (requires { x->cap; }) n = "deque"; else n = "list";
    return mkstr(n, strlen(n));
  }
}
template <class T> Str tyname_(const T &x) { return bare_(fullname_(x)); }
// The name in error messages, where types written in C carry their module.
template <class T> Str tpname_(const T &x) {
  if constexpr (is_un<T>::value) return std::visit([](auto &&y) { return tpname_(y); }, x.v);
  else {
    Str n = tyname_(x); std::string s = n.s();
    const char *m = std::is_same_v<T, Date> || std::is_same_v<T, Dtm> || std::is_same_v<T, Delta> ? "datetime." : std::is_same_v<T, Dec> ? "decimal." : s == "deque" || s == "defaultdict" || s == "OrderedDict" ? "collections." : "";
    return *m ? mkstr(m + s) : n;
  }
}
template <class Y> [[noreturn]] COLD void wrong_(int kind, const char *m, const Y &y, int L) {
  if constexpr (requires { requires D<decltype(*y)>::was_tuple; }) if (kind == E_Type) stop("this use of a named tuple in a variable that also holds other types is not supported by the experiment", L);

  constexpr bool list = is_list<Y>::value || tup_of<Y>::ok && !is_tup<Y>::value, tuple = is_tup<Y>::value || is_vt<Y>::value;
  if (strstr(m, "not subscriptable")) {  // the index does not fit this type
    if constexpr (std::is_same_v<Y, Str>) fail(E_Type, "string indices must be integers, not 'str'", L);
    else if constexpr (list || tuple) fail(E_Type, concat(tpname_(y), T_(" indices must be integers or slices, not str")), L);
    else if constexpr (is_table<Y>::value) if constexpr (is_dict<Y>) stop("a key of another type than the keys of this dictionary is not supported here by the experiment", L);
  }
  if constexpr (tuple) {
    if (strstr(m, "first arg must be str")) stop("a tuple of prefixes is not supported here by the experiment", L);
    if (*m == '%' || strstr(m, "must be real number")) { if constexpr (is_tup<Y>::value) if constexpr (std::tuple_size_v<Y> > 1) fail(E_Type, "not all arguments converted during string formatting", L); stop("% formatting with a tuple is not supported here by the experiment", L); }
  }
  if constexpr (std::is_same_v<Y, None>) if (strstr(m, " argument 1") || strstr(m, " argument 2")) { std::string s = m; s.replace(s.find('@'), 1, "None"); fail(kind, mkstr(s), L); }
  std::string s; for (const char *p = m; *p; ++p) if (*p == '@') s += tpname_(y).s(); else s += *p;
  if (kind < 0) stop(mkstr(s), L); else fail(kind, mkstr(s), L);
}
template <class A, class B> [[noreturn]] void no_order(const A &a, const B &b, int L) {
  int op = L < 0 ? 0 : L >> 28; Str x = tpname_(a), y = tpname_(b); if (op & 1) std::swap(x, y);
  fail(E_Type, concat(T_("'"), op == 0 ? S_("<") : op == 1 ? S_(">") : op == 2 ? S_("<=") : S_(">="), T_("' not supported between instances of '"), x, T_("' and '"), y, T_("'")), L);
}
template <class... K, class A> HOT bool isof(const A &x) { return isk<A, K...>(x); }
#include "rx.hpp"
#include "lib.hpp"

// Run f on a large stack, so that sys.setrecursionlimit works. Pages are only used once touched.
inline void on_big_stack(void (*f)()) {
#ifndef PARANOID
  size_t n = 1ull << 34; void *p = MAP_FAILED;
  while (n > 1 << 24 && (p = mmap(nullptr, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0)) == MAP_FAILED) n /= 2;
  if (p != MAP_FAILED) { static ucontext_t back, go; getcontext(&go); go.uc_stack.ss_sp = p; go.uc_stack.ss_size = n; go.uc_link = &back; makecontext(&go, f, 0); swapcontext(&back, &go); return; }
#endif
  f();
}
template <class T> decltype(auto) as_un(const T &x) { if constexpr (wrapped<T>) return as_un(plain(x)); else if constexpr (is_un<T>::value) return (x.v); else return std::variant<T>(x); }
// bytes are lists of numbers from 0 to 255 (octets.py). These do whole texts at once; e is utf-8, ascii or latin-1.
inline bool octets_fit(const Str &s, const Str &e) {
  if (e.n == 5 && e.p[0] == 'u' || s.ascii()) return true; if (e.p[0] != 'l') return false;
  for (size_t i = 0; i < s.n; ++i) if ((unsigned char)s.p[i] >= 0xc4) return false;
  return true;
}
inline Ref<List<Int>> octets_of_text(const Str &s, const Str &e) {
  auto r = mk<List<Int>>(); bool plain = e.p[0] != 'l' || s.ascii(); r->v.resize(s.n); Int *to = r->v.data(); size_t k = 0;
  for (size_t i = 0; i < s.n; ++i) { unsigned char c = s.p[i]; if (!plain && c >= 0x80) c = (c & 3) << 6 | ((unsigned char)s.p[++i] & 63); to[k++].v = (int64_t)c * 2; }
  r->v.resize(k); return r;
}
// None if some part does not fit the encoding.
template <class R> R octets_as_text(const Ref<List<Int>> &xs, const Str &e) {
  const Int *v = xs->v.data(); size_t n = xs->v.size(), high = 0; if (!n) return R(Str());
  uint64_t all = 0; for (size_t i = 0; i < n; ++i) { all |= v[i].v; high += v[i].v >= 256; }
  if (all > 511 || all & 1 || high && e.p[0] == 'a') return R(None());
  bool wide = high && e.p[0] == 'l'; Buf *b = newbuf(n + (wide ? high : 0)); char *q = b->d; Str s(b, b->d, n + (wide ? high : 0));
  if (wide) for (size_t i = 0; i < n; ++i) { unsigned c = v[i].v >> 1; if (c < 128) *q++ = (char)c; else { *q++ = (char)(0xc0 | c >> 6); *q++ = (char)(0x80 | (c & 63)); } }
  else for (size_t i = 0; i < n; ++i) q[i] = (char)(v[i].v >> 1);
  b->ascii = !high; if (high && !wide && !valid_utf8(b->d, n)) return R(None());
  return R(std::move(s));
}
inline Int octets_find(const Ref<List<Int>> &xs, const Ref<List<Int>> &part, Int from, Int to) {
  const Int *a = xs->v.data(), *b = part->v.data(); int64_t k = part->v.size(), last = std::min(to.i(), (int64_t)xs->v.size()) - k;
  if (!k) return Int(from.i() <= last ? from.i() : (int64_t)-1);
  for (int64_t i = from.i(); i <= last; ++i) if (a[i].v == b[0].v) { int64_t j = 1; while (j < k && a[i + j].v == b[j].v) ++j; if (j == k) return Int(i); }
  return Int((int64_t)-1);
}
