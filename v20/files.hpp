// Files and directories, for the functions in files.py. What is written is kept until the file is closed or something else is read.
#pragma once
#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
struct OpenFile { int fd = -1; std::string out; };
inline std::vector<OpenFile> files_;
[[noreturn]] COLD inline void os_fail(int n, const Str &path, int L, const Str *to = nullptr) {
  std::string why = strerror(n), m = "[Errno " + std::to_string(n) + "] " + why + ": ", a = "(" + std::to_string(n) + ", "; put_quoted(m, path); if (to) { m += " -> "; put_quoted(m, *to); }
  put_quoted(a, mkstr(why)); a += ')';
  int k = n == ENOENT ? E_NoFile : n == EEXIST ? E_Exists : n == EISDIR ? E_IsDir : n == ENOTDIR ? E_NotDir : n == EACCES || n == EPERM ? E_Perm : E_OS;
  fail(PyErr{k, mkstr(m), L, 2, mkstr(a)});
}
inline void push_out(OpenFile &f) { size_t i = 0; while (i < f.out.size()) { ssize_t k = ::write(f.fd, f.out.data() + i, f.out.size() - i); if (k <= 0) break; i += k; } f.out.clear(); }
inline None file_flush() { for (auto &f : files_) if (f.fd >= 0) push_out(f); return {}; }
struct FilesEnd { FilesEnd() { at_end = [] { file_flush(); }; } };
inline FilesEnd files_end;
inline const char *cpath(const Str &p, std::string &s, int L) { s = p.s(); if (s.find('\0') != std::string::npos) fail(E_Value, "embedded null byte", L); return s.c_str(); }
inline Int file_open(const Str &path, const Str &mode, int L) {
  file_flush(); std::string s, m = mode.s(); const char *p = cpath(path, s, L); int flags = O_CLOEXEC;
  std::string base; for (char c : m) if (c != 'b' && c != 't') base += c;
  if (base == "r") flags |= O_RDONLY; else if (base == "w") flags |= O_WRONLY | O_CREAT | O_TRUNC; else if (base == "a") flags |= O_WRONLY | O_CREAT | O_APPEND; else if (base == "x") flags |= O_WRONLY | O_CREAT | O_EXCL;
  else if (base.find_first_not_of("rwax+") == std::string::npos) stop("this mode of open() is not supported yet", L); else fail(E_Value, mkstr("invalid mode: '" + m + "'"), L);
  struct stat st; if (base != "r" && !stat(p, &st) && S_ISDIR(st.st_mode)) os_fail(EISDIR, path, L);
  int fd = ::open(p, flags, 0666); if (fd < 0) os_fail(errno, path, L);
  if (base == "r" && !fstat(fd, &st) && S_ISDIR(st.st_mode)) { ::close(fd); os_fail(EISDIR, path, L); }
  files_.push_back({fd, ""}); return Int((int64_t)files_.size() - 1);
}
inline std::string file_all(Int id) { file_flush(); std::string s; char b[65536]; ssize_t n; while ((n = ::read(files_[id.i()].fd, b, sizeof b)) > 0) s.append(b, n); return s; }
inline Ref<List<Str>> file_lines(Int id, bool keep, int L) {
  std::string s = file_all(id); if (!all_ascii(s.data(), s.size()) && !valid_utf8(s.data(), s.size())) {
    size_t i = 0; while (i < s.size()) { size_t k = (unsigned char)s[i] < 0x80 ? 1 : u8len((unsigned char)s[i]); if (i + k > s.size() || !valid_utf8(s.data() + i, k)) break; i += k; }
    stop("a file that is not UTF-8 text is not supported yet", L); }
  auto r = mk<List<Str>>(); std::string one;
  for (size_t i = 0; i < s.size(); ++i) {
    char c = s[i];
    if (!keep && c == '\r') { if (i + 1 < s.size() && s[i + 1] == '\n') ++i; c = '\n'; }
    one += c; if (c == '\n') { r->v.push_back(mkstr(one)); one.clear(); }
  }
  if (!one.empty()) r->v.push_back(mkstr(one));
  return r;
}
inline Ref<List<Int>> file_bytes(Int id, int) { std::string s = file_all(id); auto r = mk<List<Int>>(); for (unsigned char c : s) r->v.push_back(Int(c)); return r; }
inline None file_put(Int id, const Str &s, int) { auto &f = files_[id.i()]; f.out.append(s.p, s.n); if (f.out.size() > 1 << 16) push_out(f); return {}; }
inline None file_putb(Int id, const Ref<List<Int>> &xs, int) { auto &f = files_[id.i()]; for (auto &x : xs->v) f.out += (char)x.i(); if (f.out.size() > 1 << 16) push_out(f); return {}; }
inline None file_close(Int id, int) { auto &f = files_[id.i()]; push_out(f); ::close(f.fd); f.fd = -1; return {}; }
inline Int os_stat(const Str &path, Int what, int L) {
  file_flush(); std::string s = path.s(); struct stat st; if (s.find('\0') != std::string::npos || stat(s.c_str(), &st)) { if (what.i() < 3) return Int(-1); os_fail(errno, path, L); }
  return Int(what.i() == 0 ? 1 : what.i() == 1 ? S_ISREG(st.st_mode) != 0 : what.i() == 2 ? S_ISDIR(st.st_mode) != 0 : (int64_t)st.st_size);
}
inline Ref<List<Str>> os_list(const Str &path, int L) {
  file_flush(); std::string s; DIR *d = opendir(cpath(path, s, L)); if (!d) os_fail(errno, path, L);
  auto r = mk<List<Str>>(); while (auto *e = readdir(d)) { std::string n = e->d_name; if (n != "." && n != "..") r->v.push_back(mkstr(n)); }
  closedir(d); return r;
}
inline Str os_cwd() { char b[4096]; return getcwd(b, sizeof b) ? mkstr(std::string(b)) : S_("/"); }
inline Int os_pid() { return Int((int64_t)getpid()); }
inline Str os_temp(int L) { const char *t = getenv("TMPDIR"); std::string s = std::string(t && *t ? t : "/tmp") + "/tmpXXXXXX"; if (!mkdtemp(s.data())) os_fail(errno, mkstr(s), L); return mkstr(s); }
inline None os_do(const Str &what, const Str &path, const Str &to, int L) {
  file_flush(); std::string w = what.s(), a, b; const char *p = cpath(path, a, L), *q = cpath(to, b, L);
  int r = w == "remove" ? unlink(p) : w == "rmdir" ? rmdir(p) : w == "mkdir" ? mkdir(p, 0777) : rename(p, q);
  if (r) os_fail(errno, path, L, w == "rename" ? &to : nullptr);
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
    std::string f = m.substr(name + 3, m.size() - name - 4); if (f.find('\\') != std::string::npos || f.find("' -> '") != std::string::npos) stop("this file name of an error is not supported yet", L);
    return R(mkstr(f));
  }
  return R(None());
}
