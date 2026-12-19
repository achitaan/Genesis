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
static S jsonString(const S &s) {
  S out = "\"";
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
  return out + '"';
}
static I sat(__int128 x) {
  return x > LIMIT ? LIMIT : x < -LIMIT ? -LIMIT : I(x);
}
static S codec(const S &text, bool zip) {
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
I rt_arg(I i) { return keep(S(i >= 0 && i < argc_ ? argv_[i] : "")); }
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
  error_code ec;
  return filesystem::exists(str(p), ec);
}
I rt_lenS(I s) { return min<I>(LIMIT, str(s).size()); }
I rt_lenT(I s) { return tokens(s).size(); }
// Token snapshots are immutable. The deque owns the vector and its
// element addresses until the request (or process) ends.
I rt_word(I p, I i) { return I(&tokens(p).at(i)); }
I rt_item(I p, I i) {
  auto &t = tokens(p);
  static const S empty;
  return i >= 0 && size_t(i) < t.size() ? I(&t[i]) : I(&empty);
}
I rt_trim(I p) {
  auto &s = str(p);
  if (s.empty() || (!space(s.front()) && !space(s.back())))
    return p;
  return keep(trimText(s));
}
I rt_digits(I p) {
  auto &s = str(p);
  return !s.empty() && all_of(s.begin(), s.end(),
                              [](char ch) { return unsigned(ch - '0') < 10; });
}
I rt_contains(I p, I q) { return str(p).find(str(q)) != S::npos; }
I rt_startsWith(I p, I q) { return str(p).starts_with(str(q)); }
I rt_upper(I p) {
  auto s = str(p);
  for (char &c : s)
    c = toupper((unsigned char)c);
  return keep(move(s));
}
I rt_quote(I p) { return keep(jsonString(str(p))); }
I rt_slice(I p, I i, I j) {
  auto &s = str(p);
  i = clamp<I>(i, 0, s.size());
  return keep(s.substr(i, max<I>(0, j - i)));
}
I rt_replace(I p, I a, I b) {
  auto &u = str(a);
  if (u.empty() || str(p).find(u) == S::npos)
    return p;
  auto s = str(p);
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
I rt_split(I p, I sep) {
  auto &s = str(p);
  auto &delim = str(sep);
  T t;
  if (delim.size() == 1) {
    char sep = delim[0];
    t.reserve(1 + count(s.begin(), s.end(), sep));
    size_t a = 0;
    for (;;) {
      size_t b = s.find(sep, a);
      t.emplace_back(s, a, b - a);
      if (b == S::npos)
        break;
      a = b + 1;
    }
  } else if (delim.empty()) {
    for (auto c : s)
      t.emplace_back(1, c);
  } else {
    size_t a = 0;
    while (true) {
      auto b = s.find(delim, a);
      t.push_back(s.substr(a, b - a));
      if (b == S::npos)
        break;
      a = b + delim.size();
    }
  }
  return keep(move(t));
}
I rt_words(I p) {
  istringstream ss(str(p));
  T t;
  S word;
  while (ss >> word)
    t.push_back(word);
  return keep(move(t));
}
I rt_lex(I p) {
  T t;
  S w;
  for (auto c : str(p)) {
    if (space(c) || c == '(' || c == ')') {
      if (!w.empty())
        t.push_back(w);
      w.clear();
      if (!space(c))
        t.emplace_back(1, c);
    } else
      w += c;
  }
  if (!w.empty())
    t.push_back(w);
  return keep(move(t));
}
I rt_bounded(I p, I lo, I hi, I d) {
  auto n = decimal(str(p), d);
  return n >= lo && n <= hi ? n : d;
}
I rt_table() {
  maps.emplace_back();
  return I(&maps.back());
}
I rt_has(I p, I k) { return dict(p).data.count(str(k)); }
I rt_put(I p, I k, I v) {
  auto &d = dict(p);
  if (!rt_has(p, k))
    d.keys.push_back(str(k));
  d.data[str(k)] = str(v);
  return 0;
}
I rt_lookup(I p, I k) {
  auto &d = dict(p);
  return keep(rt_has(p, k) ? d.data.at(str(k)) : "");
}
I rt_keys(I p) { return keep(dict(p).keys); }
I rt_sortedKeys(I p) {
  auto t = dict(p).keys;
  sort(t.begin(), t.end());
  return keep(move(t));
}
I rt_collect(I p, I k, I v) {
  auto &d = dict(p);
  if (!rt_has(p, k)) {
    d.keys.push_back(str(k));
    d.data[str(k)] = "";
  }
  d.values[str(k)].push_back(v);
  return 0;
}
I rt_column(I p, I k) { return keep(dict(p).values[str(k)]); }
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
           str(p).c_str(), nullptr);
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
