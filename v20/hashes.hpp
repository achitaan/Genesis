// hash() as CPython 3.13 computes it. Texts have another hash in every run of Python, so any value will do for them.
#pragma once
#include <cmath>
constexpr uint64_t HASH_MOD = (1ull << 61) - 1;
template <class T> int64_t pyhash(const T &a, int L);
inline int64_t pyhash_sign(uint64_t h, bool below) { int64_t r = below ? -(int64_t)h : (int64_t)h; return r == -1 ? -2 : r; }
inline int64_t pyhash_float(double d) {
  if (std::isnan(d)) return 0x51ed27;
  if (std::isinf(d)) return d > 0 ? 314159 : -314159;
  int e; double m = std::frexp(std::fabs(d), &e); uint64_t x = 0;
  while (m != 0) {
    x = ((x << 28) & HASH_MOD) | x >> 33;
    m *= 268435456.0; e -= 28;
    uint64_t y = (uint64_t)m; m -= y; x += y;
    if (x >= HASH_MOD) x -= HASH_MOD;
  }
  e = e >= 0 ? e % 61 : 60 - (-1 - e) % 61;
  x = ((x << e) & HASH_MOD) | x >> (61 - e);
  return pyhash_sign(x, d < 0);
}
struct TupleHash {
  uint64_t acc = 2870177450012600261ull, n = 0;
  void add(int64_t h) { acc += (uint64_t)h * 14029467366897019727ull; acc = std::rotl(acc, 31) * 11400714785074694791ull; ++n; }
  int64_t end() { acc += n ^ (2870177450012600261ull ^ 3527539ull); return acc == ~0ull ? 1546275796 : (int64_t)acc; }
};
// What a __hash__ method returns is used as it is when it fits.
template <class T> int64_t pyhash_of(const T &a, int L) {
  if constexpr (std::is_same_v<T, Int>) if (a.small()) return a.i() == -1 ? -2 : a.i(); else if (mpz_class z = a.z(); z.fits_slong_p()) return z.get_si();
  return pyhash(a, L);
}
template <class T> int64_t pyhash(const T &a, int L) {
  if constexpr (std::is_same_v<T, Int>) return a.small() ? pyhash_sign((uint64_t)std::abs(a.i()) % HASH_MOD, a.v < 0) : pyhash_sign(mpz_class(abs(a.z()) % mpz_class(HASH_MOD)).get_ui(), a.z() < 0);
  else if constexpr (std::is_same_v<T, bool> || std::is_same_v<T, Bool>) return a ? 1 : 0;
  else if constexpr (std::is_same_v<T, double>) return pyhash_float(a);
  else if constexpr (std::is_same_v<T, None>) return 0xfca86420;
  else if constexpr (std::is_same_v<T, Str>) return a.n ? (int64_t)(hash_(a) | 2) : 0;
  else if constexpr (is_un<T>::value) return std::visit([&](auto &&x) { return pyhash(x, L); }, a.v);
  else if constexpr (is_tup<T>::value) { TupleHash h; std::apply([&](auto &&...x) { (h.add(pyhash(x, L)), ...); }, a); return h.end(); }
  else if constexpr (requires { a.r->v; a.r->v.size(); }) { TupleHash h; for (auto &x : a.r->v) h.add(pyhash(x, L)); return h.end(); }
  else if constexpr (requires { a->m_pyhash(L); }) return a->m_pyhash(L);
  else if constexpr (requires { a->m_value; }) return (int64_t)(hash_(a) | 2);
  else if constexpr (is_table<T>::value) {
    if constexpr (requires { requires std::is_same_v<D<decltype(a->e[0].v)>, Unit>; }) {
      if (a->mode != 4) { hash_(a); return 0; }
      uint64_t h = 0; size_t n = 0;
      for (auto &x : a->e) if (x.on) { uint64_t k = (uint64_t)pyhash(x.k, L); h ^= ((k ^ 89869747ull) ^ (k << 16)) * 3644798167ull; ++n; }
      h ^= (n + 1) * 1927868237ull; h ^= (h >> 11) ^ (h >> 25); h = h * 69069u + 907133923ull;
      return h == ~0ull ? 590923713 : (int64_t)h;
    } else { hash_(a); return 0; }
  } else if constexpr (requires { a->m_plain_id(); }) return (int64_t)(hash_(a) | 2);
  else if constexpr (requires { a->z_hash(); }) { a->z_hash(); stop("hash() of this value is not supported yet", L); }
  else if constexpr (is_list<T>::value) { hash_(a); return 0; }
  else if constexpr (requires { a->cap; }) { hash_(a); return 0; }
  else if constexpr (requires { hash_(a); a.id; }) return (int64_t)(a.id * 16 + 5872027);
  else { if constexpr (requires { hash_(a); }) hash_(a); stop("hash() of this value is not supported yet", L); }
}
