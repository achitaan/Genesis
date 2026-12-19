#pragma once
#include <algorithm>
#include <cctype>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <numeric>
#include <string>
#include <string_view>
#include <unistd.h>
#include <vector>
using std::abs;

using std::errc;
using std::from_chars;

using std::max;
using std::min;
using std::move;
using std::string;
using std::to_chars;
using std::to_string;
using std::vector;
using I = int64_t;
using B = bool;
using S = string;
using L = vector<I>;
using U = void;
constexpr I LIMIT = 9007199254740991LL;
bool space(char c) { return c == 32 || (c >= 9 && c <= 13); }
I decimal(std::string_view s, I fallback) {
  I n = 0;
  auto p = s.data(), e = p + s.size();
  while (p != e && space(*p))
    ++p;
  while (p != e && isspace((unsigned char)e[-1]))
    --e;
  if (p != e && *p == '+') {
    ++p;
    if (p != e && *p == '-')
      return fallback;
  }
  auto [end, err] = from_chars(p, e, n);
  return end == e && err == errc{} && n >= -LIMIT && n <= LIMIT ? n : fallback;
}

// A malformed token invalidates the entire sequence, even after a full batch.
constexpr I chunkSize = 1024, maxNumbers = 10000000;
I readNumbers(const char *&p, const char *e, I *dest, I capacity) {
  I count = 0;
  while (p != e && count < capacity) {
    while (p != e && space(*p))
      p++;
    if (p == e)
      break;
    bool neg = *p == '-';
    p += neg || *p == '+';
    if (p == e || unsigned(*p - '0') >= 10)
      return -1;
    unsigned n = 0;
    // On little-endian x86, test eight bytes together. Only combine
    // lanes after all eight bytes are known to be decimal digits.
    if (e - p >= 8) {
      uint64_t v;
      std::memcpy(&v, p, 8);
      if (!(((v + 0x4646464646464646ULL) | (v - 0x3030303030303030ULL)) &
            0x8080808080808080ULL)) {
        v -= 0x3030303030303030ULL;
        v = (v * 10 + (v >> 8)) & 0x00ff00ff00ff00ffULL;
        v = (v * 100 + (v >> 16)) & 0x0000ffff0000ffffULL;
        n = unsigned(v) * 10000 + unsigned(v >> 32);
        p += 8;
      }
    }
    while (p != e && unsigned(*p - '0') < 10) {
      n = n * 10 + unsigned(*p++ - '0');
      if (n > 100000000)
        return -1;
    }
    if ((p != e && !space(*p)))
      return -1;
    I mask = -I(neg);
    dest[count++] = (I(n) ^ mask) - mask;
  }
  return count;
}
L numbers(std::string_view s) {
  L r;
  r.reserve(min<size_t>(s.size() / 3 + 1, maxNumbers));
  auto p = s.data(), e = p + s.size();
  I batch[chunkSize];
  while (p != e) {
    I n = readNumbers(p, e, batch, chunkSize);
    if (n < 0 || I(r.size()) + n > maxNumbers)
      return {};
    r.insert(r.end(), batch, batch + n);
  }
  return r;
}
S pack(const L &xs) {
  S s;
  s.reserve(xs.size() * 6);
  char buf[16384];
  auto p = buf;
  for (I n : xs) {
    if (p > buf + sizeof(buf) - 32) {
      s.append(buf, p - buf);
      p = buf;
    }
    if (p != buf || !s.empty())
      *p++ = ' ';
    p = to_chars(p, p + 24, n).ptr;
  }
  s.append(buf, p - buf);
  return s;
}
L prefix(L a) {
  I n = 0;
  for (auto &x : a)
    x = n += x;
  return a;
}
L diff(L a) {
  if (a.empty())
    return a;
  for (size_t i = 1; i < a.size(); i++)
    a[i - 1] = a[i] - a[i - 1];
  a.pop_back();
  return a;
}
L runs(const L &a) {
  L r;
  for (size_t i = 0; i < a.size(); i++) {
    if (!i || a[i] != a[i - 1])
      r.push_back(1);
    else
      r.back()++;
  }
  return r;
}
L sortInts(L a) {
  if (a.size() >= 128) {
    auto bounds = minmax_element(a.begin(), a.end());
    I lo = *bounds.first, width = *bounds.second - lo + 1;
    if (width <= 262144 && size_t(width) <= a.size() * 4) {
      vector<size_t> count(width);
      for (I x : a)
        count[x - lo]++;
      auto out = a.begin();
      for (I i = 0; i < width; i++)
        out = fill_n(out, count[i], lo + i);
      return a;
    }
  }
  sort(a.begin(), a.end());
  return a;
}
L reverse(L a) {
  reverse(a.begin(), a.end());
  return a;
}
I sum(const L &a) { return accumulate(a.begin(), a.end(), I(0)); }
I argmax(const L &a) {
  return a.empty() ? -1 : max_element(a.begin(), a.end()) - a.begin();
}
I argmin(const L &a) {
  return a.empty() ? -1 : min_element(a.begin(), a.end()) - a.begin();
}
void gprint(std::string_view text) {
  fwrite(text.data(), 1, text.size(), stdout);
  putchar('\n');
}
void gprint(const L &xs) { gprint(pack(xs)); }
void gprint(I x) { gprint(to_string(x)); }
void gprint(B x) { puts(x ? "true" : "false"); }
void gassert(bool b) {
  if (!b)
    abort();
}
#include <sys/stat.h>

L push(L xs, I x) {
  xs.push_back(x);
  return xs;
}
L concat(L xs, const L &ys) {
  xs.insert(xs.end(), ys.begin(), ys.end());
  return xs;
}
S readTextOr(const S &path, const S &fallback) {
  if (path.find('\0') != S::npos)
    return fallback;
  FILE *f = fopen(path.c_str(), "rb");
  if (!f)
    return fallback;
  struct stat info{};
  S data;
  if (fstat(fileno(f), &info) == 0 && S_ISREG(info.st_mode) &&
      info.st_size > 0) {
    if (info.st_size > 10000000) {
      fclose(f);
      return fallback;
    }
    data.reserve(info.st_size);
  }
  char buf[65536];
  while (size_t n = fread(buf, 1, sizeof buf, f)) {
    if (n > 10000000 - data.size()) {
      fclose(f);
      return fallback;
    }
    data.append(buf, n);
  }
  bool ok = !ferror(f);
  fclose(f);
  if (!ok)
    return fallback;
  return data;
}
L readBytesOrEmpty(const S &path) {
  auto s = readTextOr(path, "");
  L xs;
  xs.reserve(s.size());
  for (unsigned char c : s)
    xs.push_back(c);
  return xs;
}
bool tryWriteText(const S &path, const S &text) {
  if (path.find('\0') != S::npos)
    return false;
  FILE *f = fopen(path.c_str(), "wb");
  if (!f)
    return false;
  auto n = fwrite(text.data(), 1, text.size(), f);
  return fclose(f) == 0 && n == text.size();
}
