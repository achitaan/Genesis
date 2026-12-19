// Small synchronous loopback adapter for local applications. One bounded
// request per connection. Callback results contain status, MIME and payload.
#include <arpa/inet.h>
#include <sys/socket.h>
extern "C" {
struct sqlite3;
struct sqlite3_stmt;
int sqlite3_open(const char *, sqlite3 **);
int sqlite3_close(sqlite3 *);
int sqlite3_prepare_v2(sqlite3 *, const char *, int, sqlite3_stmt **,
                       const char **);
int sqlite3_bind_text(sqlite3_stmt *, int, const char *, int, void (*)(void *));
int sqlite3_bind_parameter_count(sqlite3_stmt *);
int sqlite3_step(sqlite3_stmt *);
int sqlite3_finalize(sqlite3_stmt *);
int sqlite3_changes(sqlite3 *);
int sqlite3_column_count(sqlite3_stmt *);
const char *sqlite3_column_name(sqlite3_stmt *, int);
const unsigned char *sqlite3_column_text(sqlite3_stmt *, int);
int sqlite3_column_bytes(sqlite3_stmt *, int);
int sqlite3_column_type(sqlite3_stmt *, int);
long long sqlite3_column_int64(sqlite3_stmt *, int);
}
struct Database {
  sqlite3 *db = nullptr;
  sqlite3_stmt *stmt = nullptr;
  ~Database() {
    if (stmt)
      sqlite3_finalize(stmt);
    if (db)
      sqlite3_close(db);
  }
  bool start(I file, I sql, I data) {
    if (str(file).find('\0') != S::npos ||
        sqlite3_open(S(str(file)).c_str(), &db))
      return false;
    if (sqlite3_prepare_v2(db, S(str(sql)).c_str(), -1, &stmt, nullptr) ||
        !stmt)
      return false;
    int n = sqlite3_bind_parameter_count(stmt);
    return n == 0 || (n == 1 && str(data).size() <= INT_MAX &&
                      !sqlite3_bind_text(stmt, 1, str(data).data(),
                                         str(data).size(), nullptr));
  }
};
extern "C" I rt_execSQL(I path, I sql, I value) {
  Database d;
  if (!d.start(path, sql, value) || sqlite3_step(d.stmt) != 101)
    return -1;
  return sqlite3_changes(d.db);
}
extern "C" I rt_query(I path, I sql, I value) {
  Database d;
  if (!d.start(path, sql, value))
    return keep(S("null"));
  S result = "[";
  int state;
  vector<S> labels;
  while ((state = sqlite3_step(d.stmt)) == 100) {
    if (labels.empty()) {
      for (int i = 0; i < sqlite3_column_count(d.stmt); ++i) {
        auto name = sqlite3_column_name(d.stmt, i);
        if (!name)
          return keep(S("null"));
        labels.push_back(jsonString(name) + ":");
      }
    }
    if (result.size() > 1)
      result += ',';
    result += '{';
    for (size_t i = 0; i < labels.size(); i++) {
      if (i)
        result += ',';
      result += labels[i];
      int type = sqlite3_column_type(d.stmt, i);
      if (type == 1) {
        char buf[32];
        auto end =
            to_chars(buf, buf + sizeof buf, sqlite3_column_int64(d.stmt, i))
                .ptr;
        result.append(buf, end);
        continue;
      }
      if (type == 5) {
        result += "null";
        continue;
      }
      auto p = sqlite3_column_text(d.stmt, i);
      if (!p)
        return keep(S("null"));
      appendJson(result,
                 View((const char *)p, sqlite3_column_bytes(d.stmt, i)));
    }
    result += '}';
  }
  if (state != 101)
    return keep(S("null"));
  result += ']';
  return keep(move(result));
}
extern "C" I rt_uuid() {
  ifstream f("/proc/sys/kernel/random/uuid");
  S s;
  getline(f, s);
  return keep(s);
}
extern "C" I rt_now() {
  time_t t = time(nullptr);
  char b[64];
  strftime(b, sizeof b, "%FT%TZ", gmtime(&t));
  return keep(S(b));
}
using Route = I (*)(I, I, I);
static void request(int fd, Route route) {
  timeval limit{5, 0};
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof limit);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof limit);
  char buf[8192];
  S raw;
  size_t end;
  while ((end = raw.find("\r\n\r\n")) == S::npos) {
    auto n = recv(fd, buf, sizeof buf, 0);
    if (n <= 0 || raw.size() > 32768)
      return;
    raw.append(buf, n);
  }
  istringstream headers(raw.substr(0, end));
  S method, path, field;
  headers >> method >> path;
  getline(headers, field);
  I size = 0;
  while (getline(headers, field)) {
    auto pos = field.find(':');
    if (pos == S::npos)
      return;
    S name = field.substr(0, pos);
    for (auto &c : name)
      c = tolower((unsigned char)c);
    if (name == "transfer-encoding")
      return;
    if (name == "content-length")
      size = decimal(field.substr(pos + 1), -1);
  }
  if (size < 0 || size > 1000000)
    return;
  auto body = raw.substr(end + 4);
  while (body.size() < size_t(size)) {
    auto n = recv(fd, buf, sizeof buf, 0);
    if (n <= 0)
      return;
    body.append(buf, n);
  }
  body.resize(size);
  auto &result = str(route(keep(method), keep(path), keep(body)));
  auto a = result.find('\n'), b = result.find('\n', a + 1);
  if (a == S::npos || b == S::npos)
    return;
  I status = decimal(result.substr(0, a), 500);
  auto mime = result.substr(a + 1, b - a - 1);
  if (mime.find('\r') != S::npos || status < 100 || status > 599)
    return;
  S reply =
      "HTTP/1.1 " + to_string(status) +
      " Response\r\nConnection: close\r\nContent-Type: " + S(mime) +
      "; charset=utf-8\r\nContent-Length: " + to_string(result.size() - b - 1) +
      "\r\n\r\n" + S(result.substr(b + 1));
  for (size_t i = 0; i < reply.size();) {
    auto n = send(fd, reply.data() + i, reply.size() - i, MSG_NOSIGNAL);
    if (n <= 0)
      return;
    i += n;
  }
}
extern "C" I rt_serve(I fn) {
  I port = argc_ ? decimal(argv_[0], 0) : 0;
  if (port < 1 || port > 65535)
    throw runtime_error("Expected PORT [DATABASE] [ASSETS]");
  int server = socket(AF_INET, SOCK_STREAM, 0), on = 1;
  setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (bind(server, (sockaddr *)&addr, sizeof addr) || listen(server, 32))
    throw runtime_error("Cannot listen on loopback");
  for (;;) {
    int fd = accept(server, nullptr, nullptr);
    if (fd < 0) {
      if (errno == EINTR)
        continue;
      break;
    }
    request(fd, reinterpret_cast<Route>(fn));
    close(fd);
    textViews.clear();
    spans.clear();
    strings.clear();
    lists.clear();
    words.clear();
    maps.clear();
  }
  close(server);
  return 0;
}
