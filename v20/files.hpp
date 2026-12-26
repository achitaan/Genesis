// Files and directories, for the functions in files.py. What is written is kept until the file is closed or something else is read.
#pragma once
#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
struct OpenFile { int fd = -1; std::string out; bool odd = false, fresh = true; };  // odd: positions in the text are not positions in the file
inline std::vector<OpenFile> files_;
inline std::vector<size_t> unsent;  // the files with something in out, some of them perhaps no more
inline void keep(OpenFile &f) { if (f.out.empty()) unsent.push_back(&f - files_.data()); }  // before something is added to out
[[noreturn]] COLD inline void os_fail(int n, const Str &path, int L, const Str *to = nullptr) {
  std::string why = strerror(n), m = "[Errno " + std::to_string(n) + "] " + why + ": ", a = "(" + std::to_string(n) + ", "; put_quoted(m, path); if (to) { m += " -> "; put_quoted(m, *to); }
  put_quoted(a, mkstr(why)); a += ')';
  int k = n == ENOENT ? E_NoFile : n == EEXIST ? E_Exists : n == EISDIR ? E_IsDir : n == ENOTDIR ? E_NotDir : n == EACCES || n == EPERM ? E_Perm : E_OS;
  fail(PyErr{k, mkstr(m), L, 2, mkstr(a)});
}
inline void push_out(OpenFile &f) { size_t i = 0; while (i < f.out.size()) { ssize_t k = ::write(f.fd, f.out.data() + i, f.out.size() - i); if (k <= 0) break; i += k; } f.out.clear(); }
inline None file_flush() { if (!unsent.empty()) { for (size_t i : unsent) if (files_[i].fd >= 0) push_out(files_[i]); unsent.clear(); } return {}; }
struct FilesEnd { FilesEnd() { at_end = [] { file_flush(); }; } };
inline FilesEnd files_end;
inline const char *cpath(const Str &p, std::string &s, int L) { s = p.s(); if (s.find('\0') != std::string::npos) fail(E_Value, "embedded null byte", L); return s.c_str(); }
inline Int file_open(const Str &path, const Str &mode, int L) {
  file_flush(); std::string s, m = mode.s(); const char *p = cpath(path, s, L); int flags = O_CLOEXEC;
  std::string base; bool plus = false; for (char c : m) if (c == '+') plus = true; else if (c != 'b' && c != 't') base += c;
  int way = plus ? O_RDWR : base == "r" ? O_RDONLY : O_WRONLY;
  if (base == "r") flags |= way; else if (base == "w") flags |= way | O_CREAT | O_TRUNC; else if (base == "a") flags |= way | O_CREAT | O_APPEND; else if (base == "x") flags |= way | O_CREAT | O_EXCL;
  else fail(E_Value, mkstr("invalid mode: '" + m + "'"), L);
  struct stat st; if ((base != "r" || plus) && !stat(p, &st) && S_ISDIR(st.st_mode)) os_fail(EISDIR, path, L);
  int fd = ::open(p, flags, 0666); if (fd < 0) os_fail(errno, path, L);
  if (base == "r" && !fstat(fd, &st) && S_ISDIR(st.st_mode)) { ::close(fd); os_fail(EISDIR, path, L); }
  if (base == "a") lseek(fd, 0, SEEK_END);
  files_.push_back({fd, ""}); return Int((int64_t)files_.size() - 1);
}
inline std::string file_all(Int id) { file_flush(); std::string s; char b[65536]; ssize_t n; while ((n = ::read(files_[id.i()].fd, b, sizeof b)) > 0) s.append(b, n); return s; }
// The encodings by one name each: u for UTF-8, s for UTF-8 with a signature, a for ASCII, l for Latin-1.
inline char coding(const Str &enc, int L) {
  std::string e; for (char c : enc.s()) e += c == '_' || c == ' ' ? '-' : (char)tolower(c);
  if (e == "utf-8" || e == "utf8" || e == "u8") return 'u'; if (e == "utf-8-sig") return 's'; if (e == "ascii" || e == "us-ascii") return 'a';
  if (e == "latin-1" || e == "latin1" || e == "iso-8859-1" || e == "iso8859-1" || e == "l1") return 'l';
  stop("files in this encoding are not supported yet", L); return 'u';
}
// The bytes of a file as text. Only a whole read tells the place of a wrong byte as Python does once the first 8192 bytes are past.
inline std::string file_decode(OpenFile &f, std::string s, char enc, const std::string &how, bool whole, int L) {
  if (enc == 's') { if (f.fresh && s.rfind("\xef\xbb\xbf", 0) == 0) { s.erase(0, 3); f.odd = true; } enc = 'u'; }
  if (all_ascii(s.data(), s.size()) || enc == 'u' && valid_utf8(s.data(), s.size())) return s;
  f.odd = true; std::string out; size_t n = s.size(), i = 0; auto at = [&](size_t k) { return (unsigned char)s[k]; };
  while (i < n) {
    unsigned b = at(i);
    if (b < 128) { out += s[i++]; continue; }
    if (enc == 'l') { out += (char)(0xc0 | b >> 6); out += (char)(0x80 | (b & 63)); ++i; continue; }
    size_t size = 1; const char *why = "ordinal not in range(128)";
    if (enc == 'u') {
      size_t need = b >= 194 && b < 224 ? 1 : b >= 224 && b < 240 ? 2 : b >= 240 && b < 245 ? 3 : 0; why = "invalid start byte";
      if (need) {
        unsigned low = b == 224 ? 160 : b == 240 ? 144 : 128, high = b == 237 ? 159 : b == 244 ? 143 : 191; size_t k = 1;
        while (k <= need && i + k < n && at(i + k) >= low && at(i + k) <= high) { low = 128; high = 191; ++k; }
        if (k > need) { out.append(s, i, k); i += k; continue; }
        size = k; why = i + k >= n ? "unexpected end of data" : "invalid continuation byte";
      }
    }
    if (how == "strict") {
      if (!whole && i >= 8192) stop("a wrong byte this far into a file that is not read as a whole is not supported yet", L);
      char h[8]; snprintf(h, sizeof h, "0x%02x", b); std::string m = std::string("'") + (enc == 'u' ? "utf-8" : "ascii") + "' codec can't decode byte";
      m += size == 1 ? " " + std::string(h) + " in position " + std::to_string(i) : "s in position " + std::to_string(i) + "-" + std::to_string(i + size - 1);
      fail(E_Unicode, mkstr(m + ": " + why), L);
    }
    if (how == "replace") out += "\xef\xbf\xbd"; else if (how == "backslashreplace") for (size_t k = 0; k < size; ++k) { char h[8]; snprintf(h, sizeof h, "\\x%02x", at(i + k)); out += h; }
    else if (how != "ignore") stop("a file that is not text in its encoding is only supported with errors= of strict, replace, ignore or backslashreplace", L);
    i += size;
  }
  return out;
}
// All that is left of a file as text. Usual files are read straight into the buffer of the result.
inline Str file_rest(Int id, const Str &enc, const Str &how, bool whole, int L) {
  auto &f = files_[id.i()]; char e = coding(enc, L); struct stat st; file_flush();
  if (e != 's' && !fstat(f.fd, &st) && S_ISREG(st.st_mode) && st.st_size > 0) {
    off_t at = lseek(f.fd, 0, SEEK_CUR); size_t room = at >= 0 && at < st.st_size ? st.st_size - at : 0, n = 0; Buf *b = newbuf(room + 1); ssize_t k;
    while (n <= room && (k = ::read(f.fd, b->d + n, room + 1 - n)) > 0) n += k;
    bool ascii = all_ascii(b->d, n); Str s(b, b->d, n); b->ascii = ascii; if (n) f.fresh = false;
    if (n <= room && (ascii || e == 'u' && valid_utf8(b->d, n))) return n ? s : Str();
    return mkstr(file_decode(f, s.s() + (n > room ? file_all(id) : ""), e, how.s(), whole, L));  // it grew while it was read, or is not plain
  }
  std::string raw = file_all(id), s = file_decode(f, raw, e, how.s(), whole, L); if (!raw.empty()) f.fresh = false; return mkstr(s);
}
// nl is t for the translation of all line ends, or the newline argument of open(), which may be empty.
inline Str file_text(Int id, const Str &nl, const Str &enc, const Str &how, int L) {
  Str s = file_rest(id, enc, how, true, L); if (nl.n != 1 || nl.p[0] != 't' || !memchr(s.p, '\r', s.n)) return s;
  files_[id.i()].odd = true; std::string o; o.reserve(s.n);
  for (size_t i = 0; i < s.n; ++i) if (s.p[i] != '\r') o += s.p[i]; else { o += '\n'; if (i + 1 < s.n && s.p[i + 1] == '\n') ++i; }
  return mkstr(o);
}
inline Ref<List<Str>> file_lines(Int id, const Str &nl, const Str &enc, const Str &how, bool whole, int L) {
  auto &f = files_[id.i()]; std::string end = nl.s(); Str all = file_rest(id, enc, how, whole, L); auto r = mk<List<Str>>();
  if (end == "\n" || end == "t" && !memchr(all.p, '\r', all.n)) {  // the lines are parts of one buffer
    for (size_t i = 0; i < all.n;) { auto q = (const char *)memchr(all.p + i, '\n', all.n - i); size_t k = q ? q - all.p + 1 - i : all.n - i; r->v.push_back(all.sub(i, k)); i += k; }
    return r;
  }
  std::string s = all.s(), one; auto cut = [&] { r->v.push_back(mkstr(one)); one.clear(); };
  for (size_t i = 0; i < s.size(); ++i) {
    char c = s[i]; bool both = c == '\r' && i + 1 < s.size() && s[i + 1] == '\n';
    if (end == "t" && c == '\r') { if (both) ++i; c = '\n'; f.odd = true; }
    one += c;
    if (end == "" && c == '\r') { if (both) { one += '\n'; ++i; } cut(); }
    else if (end == "\r\n" ? c == '\n' && i && s[i - 1] == '\r' : end == "\r" ? c == '\r' : c == '\n') cut();
  }
  if (!one.empty()) cut();
  return r;
}
inline Ref<List<Int>> file_bytes(Int id, int) { std::string s = file_all(id); auto r = mk<List<Int>>(); size_t n = s.size(); r->v.resize(n); Int *to = r->v.data(); for (size_t i = 0; i < n; ++i) to[i].v = (int64_t)(unsigned char)s[i] * 2; return r; }
inline None file_put(Int id, const Str &s, const Str &enc, const Str &how, int L) {
  auto &f = files_[id.i()]; char e = enc.n == 5 && !memcmp(enc.p, "utf-8", 5) ? 'u' : coding(enc, L);
  keep(f);
  if (e == 's') { if (f.fresh && !lseek(f.fd, 0, SEEK_CUR)) f.out += "\xef\xbb\xbf"; f.odd = true; }
  f.fresh = false;
  if (e == 'u' || e == 's' || all_ascii(s.p, s.n)) f.out.append(s.p, s.n);
  else { f.odd = true; std::string w = how.s(); for (size_t i = 0; i < (size_t)s.n;) {
    unsigned b = (unsigned char)s.p[i]; size_t k = b < 0x80 ? 1 : u8len(b);
    if (k == 1) f.out += (char)b; else if (e == 'l' && b < 0xc4) f.out += (char)((b & 3) << 6 | ((unsigned char)s.p[i + 1] & 63));
    else if (w == "replace") f.out += '?'; else if (w != "ignore") stop("writing a character that the encoding of the file does not have is not supported yet", L);
    i += k; } }
  if (f.out.size() > 1 << 16) push_out(f); return {};
}
// Moves in an open file (from 0 to 2 as in lseek) and tells the new place; left is how much was read ahead.
inline Int file_seek(Int id, Int to, Int from, Int left, int L) {
  auto &f = files_[id.i()]; push_out(f); if (f.odd && (from.i() == 1 || to.i())) stop("a position in a file whose text differs from its bytes is not supported yet", L);
  off_t p = lseek(f.fd, to.i(), (int)from.i()); if (p < 0) { std::string w = strerror(errno); fail(E_OS, mkstr("[Errno " + std::to_string(errno) + "] " + w), L); }
  if (from.i() != 1) f.fresh = p == 0;
  return Int((int64_t)p - left.i());
}
inline None file_cut(Int id, Int size, int L) { auto &f = files_[id.i()]; push_out(f); if (ftruncate(f.fd, size.i())) stop("truncate() failed", L); return {}; }
// The bytes of the standard streams.
inline Int file_std(Int fd) { for (size_t i = 0; i < files_.size(); ++i) if (files_[i].fd == (int)fd.i()) return Int((int64_t)i); OpenFile f; f.fd = (int)fd.i(); files_.push_back(f); return Int((int64_t)files_.size() - 1); }
inline None out_bytes(Int fd, const Ref<List<Int>> &xs) {
  if (fd.i() == 1) { for (auto &x : xs->v) out_buf += (char)x.i(); if (out_buf.size() > 1 << 16) flush_out(); return {}; }
  flush_out(); std::string s; for (auto &x : xs->v) s += (char)x.i(); fwrite(s.data(), 1, s.size(), stderr); return {};
}
inline bool is_tty(Int fd) { return isatty((int)fd.i()); }
inline None file_putb(Int id, const Ref<List<Int>> &xs, int) { auto &f = files_[id.i()]; keep(f); size_t at = f.out.size(), n = xs->v.size(); f.out.resize(at + n); const Int *v = xs->v.data(); for (size_t i = 0; i < n; ++i) f.out[at + i] = (char)v[i].i(); if (f.out.size() > 1 << 16) push_out(f); return {}; }
inline None file_close(Int id, int) { auto &f = files_[id.i()]; push_out(f); ::close(f.fd); f.fd = -1; return {}; }
// what: 0 exists, 1 a file, 2 a directory, 4 exists as a link or anything else, 5 a link; 3 the size and from 10 the other fields; 100 more to look at a link itself; from 1000 access().
inline Int os_stat(const Str &path, Int what, int L) {
  file_flush(); std::string s = path.s(); struct stat st; int64_t w = what.i(); bool self = w == 4 || w == 5 || w >= 100 && w < 1000, null = s.find('\0') != std::string::npos;
  if (w >= 1000) return Int((int64_t)(!null && !access(s.c_str(), (int)w - 1000)));
  if (null || (self ? lstat(s.c_str(), &st) : stat(s.c_str(), &st))) { if (w < 3 || w == 4 || w == 5) return Int(-1); if (null) fail(E_Value, "embedded null byte", L); os_fail(errno, path, L); }
  switch (w % 100) {
    case 0: case 4: return Int(1); case 1: return Int((int64_t)(S_ISREG(st.st_mode) != 0)); case 2: return Int((int64_t)(S_ISDIR(st.st_mode) != 0)); case 5: return Int((int64_t)(S_ISLNK(st.st_mode) != 0)); case 3: return Int((int64_t)st.st_size);
    case 10: return Int((int64_t)st.st_mode); case 11: return Int((int64_t)st.st_mtim.tv_sec); case 12: return Int((int64_t)st.st_mtim.tv_nsec); case 13: return Int((int64_t)st.st_dev); case 14: return Int((int64_t)st.st_ino);
    case 15: return Int((int64_t)st.st_nlink); case 16: return Int((int64_t)st.st_uid); case 17: return Int((int64_t)st.st_gid); case 18: return Int((int64_t)st.st_atim.tv_sec); case 19: return Int((int64_t)st.st_atim.tv_nsec);
    case 20: return Int((int64_t)st.st_ctim.tv_sec); default: return Int((int64_t)st.st_ctim.tv_nsec);
  }
}
inline Str os_link(const Str &path, int L) { file_flush(); std::string s; char b[4097]; ssize_t n = readlink(cpath(path, s, L), b, sizeof b - 1); if (n < 0) os_fail(errno, path, L); return mkstr(std::string(b, n)); }
// Whether two files hold the same bytes.
inline bool os_same(const Str &x, const Str &y, int L) {
  file_flush(); std::string s, t; int a = ::open(cpath(x, s, L), O_RDONLY | O_CLOEXEC); if (a < 0) os_fail(errno, x, L); int b = ::open(cpath(y, t, L), O_RDONLY | O_CLOEXEC); if (b < 0) { ::close(a); os_fail(errno, y, L); }
  auto all = [](int fd) { std::string o; char c[65536]; ssize_t n; while ((n = ::read(fd, c, sizeof c)) > 0) o.append(c, n); ::close(fd); return o; };
  return all(a) == all(b);
}
inline Ref<List<Str>> os_list(const Str &path, int L) {
  file_flush(); std::string s; DIR *d = opendir(cpath(path, s, L)); if (!d) os_fail(errno, path, L);
  auto r = mk<List<Str>>(); while (auto *e = readdir(d)) { std::string n = e->d_name; if (n != "." && n != "..") r->v.push_back(mkstr(n)); }
  closedir(d); return r;
}
inline Str os_cwd() { char b[4096]; return getcwd(b, sizeof b) ? mkstr(std::string(b)) : S_("/"); }
inline Int os_pid() { return Int((int64_t)getpid()); }
// A new directory or an empty new file, with a name that starts and ends as given.
inline Str os_temp(const Str &start, const Str &end, bool dir, int L) {
  std::string s = start.s() + "XXXXXX" + end.s(); size_t n = (size_t)end.n;
  if (dir) { s = start.s() + "XXXXXX"; if (!mkdtemp(s.data())) os_fail(errno, start, L); if (n) { std::string to = s + end.s(); if (rename(s.c_str(), to.c_str())) os_fail(errno, start, L); s = to; } return mkstr(s); }
  int fd = mkstemps(s.data(), (int)n); if (fd < 0) os_fail(errno, start, L); ::close(fd); return mkstr(s);
}
// copyfile copies the contents, copy the permissions too and copy2 also the times.
inline int copy_file(const char *p, const char *q, bool mode, bool times, bool &second) {
  struct stat st, to; int a = ::open(p, O_RDONLY | O_CLOEXEC); if (a < 0) return errno; if (fstat(a, &st) || S_ISDIR(st.st_mode)) { ::close(a); return EISDIR; }
  int b = ::open(q, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0666); if (b < 0) { int n = errno; ::close(a); second = true; return n; }
  char c[65536]; ssize_t n; int bad = 0; while (!bad && (n = ::read(a, c, sizeof c)) > 0) for (ssize_t i = 0; i < n && !bad;) { ssize_t k = ::write(b, c + i, n - i); if (k < 0) bad = errno; else i += k; }
  if (!bad && mode && !fstat(b, &to)) (void)!fchmod(b, st.st_mode & 07777);
  if (!bad && times) { struct timespec ts[2] = {st.st_atim, st.st_mtim}; futimens(b, ts); }
  ::close(a); ::close(b); second = bad; return bad;
}
inline None os_do(const Str &what, const Str &path, const Str &to, Int with, int L) {
  file_flush(); std::string w = what.s(), a, b; const char *p = cpath(path, a, L), *q = cpath(to, b, L);
  if (w == "copyfile" || w == "copy" || w == "copy2") { bool second = false; int n = copy_file(p, q, w != "copyfile", w == "copy2", second); if (n) os_fail(n, second ? to : path, L); return {}; }
  int r = w == "remove" ? unlink(p) : w == "rmdir" ? rmdir(p) : w == "mkdir" ? mkdir(p, (mode_t)with.i()) : w == "chmod" ? chmod(p, (mode_t)with.i()) : w == "truncate" ? truncate(p, with.i()) : w == "symlink" ? symlink(p, q) : w == "link" ? link(p, q) : rename(p, q);
  if (r) os_fail(errno, path, L, w == "rename" || w == "symlink" || w == "link" ? &to : nullptr);
  return {};
}
template <class R> R os_env(const Str &k) { const char *v = getenv(k.s().c_str()); return v ? R(mkstr(v, strlen(v))) : R(None()); }
// Parts of an OSError, read back from its text: [Errno 2] No such file or directory: 'x'
template <class R> R os_part(const PyErr &e, char what, int L) {
  std::string m = e.msg.s(); size_t end = m.find("] ");
  if (e.many < 2 || m.rfind("[Errno ", 0) || end == std::string::npos) return R(None());
  size_t name = m.find(": '", end);
  if constexpr (std::is_constructible_v<R, Int>) if (what == 'e') return R(Int((int64_t)std::stoi(m.substr(7))));
  if constexpr (std::is_constructible_v<R, Str>) {
    if (what == 's') return R(mkstr(m.substr(end + 2, name == std::string::npos ? name : name - end - 2)));
    if (name == std::string::npos) return R(None());
    std::string f = m.substr(name + 3, m.size() - name - 4); if (size_t two = f.find("' -> '"); two != std::string::npos) f.resize(two);
    if (f.find('\\') != std::string::npos) stop("this file name of an error is not supported yet", L);
    return R(mkstr(f));
  }
  return R(None());
}
