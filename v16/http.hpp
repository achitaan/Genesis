// Small synchronous loopback adapter for local applications. One bounded
// request per connection. Callback results contain status, MIME and payload.
#include <arpa/inet.h>
#include <sys/socket.h>
extern "C" {
struct sqlite3;
struct sqlite3_stmt;
int sqlite3_open(const char *, sqlite3 **);
int sqlite3_close(sqlite3 *);
int sqlite3_open_v2(const char *, sqlite3 **, int, const char *);
int sqlite3_reset(sqlite3_stmt *);
int sqlite3_clear_bindings(sqlite3_stmt *);
int sqlite3_get_autocommit(sqlite3 *);
int sqlite3_exec(sqlite3 *, const char *,
                 int (*)(void *, int, char **, char **), void *, char **);
int sqlite3_prepare_v3(sqlite3 *, const char *, int, unsigned, sqlite3_stmt **,
                       const char **);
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
// The single-threaded HTTP loop may retain one file connection. Never
// carry a transaction or a bound statement across a request.
struct Connection {
  sqlite3 *db = nullptr;
  S path;
  struct Plan {
    S sql;
    sqlite3_stmt *stmt = nullptr;
  };
  Plan plans[2];
  unsigned next = 0;
  sqlite3_stmt *prepare(View sql) {
    for (auto &plan : plans)
      if (plan.stmt && plan.sql == sql)
        return plan.stmt;
    auto &plan = plans[next++ % 2];
    if (plan.stmt)
      sqlite3_finalize(plan.stmt);
    plan.stmt = nullptr;
    plan.sql = sql;
    // SQLITE_PREPARE_PERSISTENT preserves lookaside space for writes.
    if (sqlite3_prepare_v3(db, plan.sql.c_str(), -1, 1, &plan.stmt, nullptr))
      return nullptr;
    return plan.stmt;
  }
  dev_t device{};
  ino_t inode{};
  void close() {
    for (auto &plan : plans)
      if (plan.stmt) {
        sqlite3_finalize(plan.stmt);
        plan.stmt = nullptr;
        plan.sql.clear();
      }
    next = 0;
    if (db)
      sqlite3_close(db);
    db = nullptr;
    path.clear();
  }
  ~Connection() { close(); }
  bool matches(View file) {
    struct stat st{};
    return db && path == file && stat(path.c_str(), &st) == 0 &&
           st.st_dev == device && st.st_ino == inode;
  }
};
static bool serving = false;
static Connection &sharedConnection() {
  static Connection conn;
  return conn;
}
struct Database {
  Connection &cache = sharedConnection();
  sqlite3 *db = nullptr;
  sqlite3_stmt *stmt = nullptr;
  ~Database() {
    if (stmt && db == cache.db) {
      // Release SQLite's borrowed parameter before the request arena dies.
      int rc = sqlite3_reset(stmt);
      if (sqlite3_clear_bindings(stmt) || rc != 0) {
        cache.close();
        db = nullptr;
      }
    } else if (stmt)
      sqlite3_finalize(stmt);
    if (db && db != cache.db)
      sqlite3_close(db);
    if (cache.db && !sqlite3_get_autocommit(cache.db))
      cache.close();
  }
  bool start(I file, I sql, I data) {
    auto filename = str(file);
    if (filename.find('\0') != S::npos)
      return false;
    if (serving && cache.matches(filename))
      db = cache.db;
    else {
      S owned(filename);
      // READWRITE | CREATE | NOMUTEX. Only one event loop owns this handle.
      if (sqlite3_open_v2(owned.c_str(), &db, 2 | 4 | 0x8000, nullptr))
        return false;
      struct stat st{};
      if (serving && stat(owned.c_str(), &st) == 0 && S_ISREG(st.st_mode)) {
        // Local HTTP stores use durable WAL commits. Fallback to the existing
        // journal on filesystems which do not support WAL.
        if (argc_ >= 2 && filename == argv_[1] &&
            getenv("GENESIS_KEEP_JOURNAL") == nullptr) {
          sqlite3_exec(db, "PRAGMA journal_mode=WAL", nullptr, nullptr,
                       nullptr);
          if (sqlite3_exec(db, "PRAGMA synchronous=FULL", nullptr, nullptr,
                           nullptr) != 0)
            return false;
        }
        cache.close();
        cache.path = filename;
        cache.device = st.st_dev;
        cache.inode = st.st_ino;
        cache.db = db;
      }
    }
    if (db == cache.db)
      stmt = cache.prepare(str(sql));
    else if (sqlite3_prepare_v2(db, S(str(sql)).c_str(), -1, &stmt, nullptr))
      return false;
    if (!stmt)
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
extern "C" I rt_prefixedQuery(I prefix, I path, I sql, I value) {
  S result(prefix ? str(prefix) : View{});
  auto failure = [&]() {
    result.resize(prefix ? str(prefix).size() : 0);
    result += "null";
    return keep(move(result));
  };
  Database d;
  if (!d.start(path, sql, value))
    return failure();
  result += '[';
  bool first = true;
  int state;
  vector<S> labels;
  while ((state = sqlite3_step(d.stmt)) == 100) {
    if (labels.empty()) {
      for (int i = 0; i < sqlite3_column_count(d.stmt); ++i) {
        auto name = sqlite3_column_name(d.stmt, i);
        if (!name)
          return failure();
        labels.push_back(jsonString(name) + ":");
      }
    }
    if (!first)
      result += ',';
    first = false;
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
        return failure();
      appendJson(result,
                 View((const char *)p, sqlite3_column_bytes(d.stmt, i)));
    }
    result += '}';
  }
  if (state != 101)
    return failure();
  result += ']';
  return keep(move(result));
}
extern "C" I rt_query(I path, I sql, I value) {
  return rt_prefixedQuery(0, path, sql, value);
}
extern "C" I rt_uuid() {
  S s = trimText(readTextOr("/proc/sys/kernel/random/uuid", ""));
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
  char buf[8192];
  // Most requests fit the first receive. Keep its bytes alive through send.
  View raw;
  S overflow;
  size_t end;
  while ((end = raw.find("\r\n\r\n")) == S::npos) {
    auto n = recv(fd, buf, sizeof buf, 0);
    if (n <= 0 || raw.size() > 32768)
      return;
    if (raw.empty()) {
      raw = View(buf, n);
      if ((end = raw.find("\r\n\r\n")) != View::npos) break;
      overflow.assign(raw);
    } else {
      overflow.append(buf, n);
    }
    raw = overflow;
  }
  auto first = raw.find(' '), second = raw.find(' ', first + 1);
  if (first >= end || second >= end)
    return;
  View method(raw.data(), first),
      path(raw.data() + first + 1, second - first - 1);
  I size = 0;
  bool seenLength = false;
  for (size_t offset = raw.find("\r\n"); offset < end;) {
    auto begin = offset + 2;
    offset = raw.find("\r\n", begin);
    if (offset > end)
      return;
    View field(raw.data() + begin, offset - begin);
    auto pos = field.find(':');
    if (pos == View::npos)
      return;
    auto name = field.substr(0, pos);
    if (name.size() == 17 && !strncasecmp(name.data(), "transfer-encoding", 17))
      return;
    if (name.size() == 14 && !strncasecmp(name.data(), "content-length", 14)) {
      if (seenLength)
        return;
      seenLength = true;
      size = decimal(field.substr(pos + 1), -1);
    }
  }
  if (size < 0 || size > 1000000)
    return;
  // The receive buffer stays immutable until the response is sent.
  View body = View(raw).substr(end+4, size);
  S assembled;
  if (body.size() < size_t(size)) {
    assembled.reserve(size);
    assembled.append(body);
    while (assembled.size() < size_t(size)) {
      char more[4096];
      auto n = recv(fd, more, min(sizeof more,size_t(size)-assembled.size()), 0);
      if (n <= 0) return;
      assembled.append(more, n);
    }
    body = assembled;
  }
  auto &result = str(route(borrow(method), borrow(path), borrow(body)));
  auto a = result.find('\n'), b = result.find('\n', a + 1);
  if (a == S::npos || b == S::npos)
    return;
  I status = decimal(result.substr(0, a), 500);
  auto mime = result.substr(a + 1, b - a - 1);
  if (mime.find('\r') != S::npos || status < 100 || status > 599)
    return;
  // Build the ordinary header on the stack. MIME may be arbitrarily long.
  char prefix[80], suffix[80];
  char *head = prefix, *tail = suffix;
  auto append = [](char *&p, View text) {
    memcpy(p, text.data(), text.size());
    p += text.size();
  };
  append(head,"HTTP/1.1 ");
  head = to_chars(head, prefix+sizeof prefix, status).ptr;
  append(head," Response\r\nConnection: close\r\nContent-Type: ");
  append(tail,"; charset=utf-8\r\nContent-Length: ");
  auto payload = result.substr(b+1);
  tail = to_chars(tail,suffix+sizeof suffix,payload.size()).ptr;
  append(tail,"\r\n\r\n");
  iovec parts[4] = {{prefix, size_t(head-prefix)},
                    {const_cast<char *>(mime.data()), mime.size()},
                    {suffix, size_t(tail-suffix)},
                    {const_cast<char *>(payload.data()), payload.size()}};
  msghdr msg{};
  msg.msg_iov = parts;
  msg.msg_iovlen = payload.empty() ? 3 : 4;
  while (msg.msg_iovlen) {
    auto sent = sendmsg(fd, &msg, MSG_NOSIGNAL);
    if (sent < 0 && errno == EINTR)
      continue;
    if (sent <= 0)
      return;
    size_t n = sent;
    while (msg.msg_iovlen && n >= msg.msg_iov->iov_len) {
      n -= msg.msg_iov->iov_len;
      ++msg.msg_iov;
      --msg.msg_iovlen;
    }
    if (n) {
      auto &part = *msg.msg_iov;
      part.iov_base = static_cast<char *>(part.iov_base) + n;
      part.iov_len -= n;
    }
  }
}
extern "C" I rt_serve(I fn) {
  I port = argc_ ? decimal(argv_[0], 0) : 0;
  if (port < 1 || port > 65535)
    throw runtime_error("Expected PORT [DATABASE] [ASSETS]");
  int server = socket(AF_INET, SOCK_STREAM, 0), on = 1;
  setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
  // Linux inherits both timeouts on accepted connections.
  timeval limit{5,0};
  if (setsockopt(server,SOL_SOCKET,SO_RCVTIMEO,&limit,sizeof limit) ||
      setsockopt(server,SOL_SOCKET,SO_SNDTIMEO,&limit,sizeof limit))
    throw runtime_error("Cannot set socket deadlines");
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(port);
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (bind(server, (sockaddr *)&addr, sizeof addr) || listen(server, 32))
    throw runtime_error("Cannot listen on loopback");
  serving = true;
  for (;;) {
    int fd = accept(server, nullptr, nullptr);
    if (fd < 0) {
      if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)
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
