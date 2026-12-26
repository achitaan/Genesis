// The unicodedata module: normalize, combining and category.
#include "unorm.inc"

template <class T, size_t N> const T *un_find(const T (&t)[N], uint32_t c) {
  size_t a = 0, b = N;
  while (a < b) { size_t m = (a + b) / 2; if (t[m].c < c) a = m + 1; else b = m; }
  return a < N && t[a].c == c ? t + a : nullptr;
}
inline int un_ccc(uint32_t c) { auto p = c < 0x300 ? nullptr : un_find(un_order, c); return p ? p->k : 0; }
inline uint32_t un_one(const Str &s, const char *f, int L) {
  size_t i = 0; uint32_t c = s.n ? u8get(s.p, i) : 0;
  if (!s.n || i != s.n) fail(E_Type, concat(mkstr(f, strlen(f)), T_("() argument must be a unicode character, not str")), L);
  return c;
}
inline Int un_combining(const Str &s, int L) { return Int(un_ccc(un_one(s, "combining", L))); }
inline Str un_category(const Str &s, int L) {
  uint32_t c = un_one(s, "category", L); size_t a = 0, b = std::size(un_class);
  while (b - a > 1) { size_t m = (a + b) / 2; if (un_class[m].c <= c) a = m; else b = m; }
  return mkstr(un_class[a].k, 2);
}
inline Str un_normalize(const Str &form, const Str &s, int L) {
  std::string f = form.s(); bool compat = f == "NFKC" || f == "NFKD", join = f == "NFC" || f == "NFKC";
  if (!compat && !join && f != "NFD") fail(E_Value, "invalid normalization form", L);
  bool plain = true; for (size_t i = 0; i < s.n; ++i) plain &= (unsigned char)s.p[i] < 0x80;
  if (plain) return s;
  std::vector<uint32_t> v;
  auto put = [&](const char *p, size_t n) { for (size_t i = 0; i < n;) v.push_back(u8get(p, i)); };
  for (size_t i = 0; i < s.n;) {
    uint32_t c = u8get(s.p, i);
    if (c >= 0xac00 && c < 0xac00 + 11172) { uint32_t k = c - 0xac00; v.push_back(0x1100 + k / 588); v.push_back(0x1161 + k % 588 / 28); if (k % 28) v.push_back(0x11a7 + k % 28); continue; }
    if (compat) if (auto p = un_find(un_compat, c)) { put(p->s, strlen(p->s)); continue; }
    if (auto p = un_find(un_canon, c)) put(p->s, strlen(p->s)); else v.push_back(c);
  }
  for (size_t i = 1; i < v.size(); ++i) { int k = un_ccc(v[i]); if (k) for (size_t j = i; j && un_ccc(v[j - 1]) > k; --j) std::swap(v[j - 1], v[j]); }
  if (join) {
    std::vector<uint32_t> o; size_t base = SIZE_MAX; int last = -1;  // last: the class of the previous mark that was kept
    for (uint32_t c : v) {
      int k = un_ccc(c); uint32_t made = 0;
      if (base != SIZE_MAX && last < (k ? k : last == -1 ? 0 : -1)) {
        uint32_t a = o[base];
        if (a >= 0x1100 && a < 0x1113 && c >= 0x1161 && c < 0x1176) made = 0xac00 + ((a - 0x1100) * 21 + c - 0x1161) * 28;
        else if (a >= 0xac00 && a < 0xac00 + 11172 && (a - 0xac00) % 28 == 0 && c > 0x11a7 && c < 0x11c3) made = a + c - 0x11a7;
        else { size_t x = 0, y = std::size(un_pairs); while (x < y) { size_t m = (x + y) / 2; if (un_pairs[m].a < a || (un_pairs[m].a == a && un_pairs[m].b < c)) x = m + 1; else y = m; } if (x < std::size(un_pairs) && un_pairs[x].a == a && un_pairs[x].b == c) made = un_pairs[x].c; }
      }
      if (made) { o[base] = made; continue; }
      if (!k) { base = o.size(); last = -1; } else last = k;
      o.push_back(c);
    }
    v = std::move(o);
  }
  std::string r; for (uint32_t c : v) u8put(r, c); return mkstr(r);
}
