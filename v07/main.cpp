#include "embedded.inc"
#include "runtime.hpp"
#include "verify.hpp"
#include <sys/wait.h>
#include <unistd.h>
string readFile(fs::path p) {
  ifstream in(p);
  need(bool(in), "cannot read " + p.string());
  return {istreambuf_iterator<char>(in), {}};
}
int main(int argc, char **argv) {
  Verify v;
  try {
    if (argc == 2 && string(argv[1]) == "--version") {
      cout << "Genesis 0.7.0 native preview\n";
      return 0;
    }
    need(argc >= 3, "genesis check|prove|build|test|run FILE [-o PATH]");
    string cmd = argv[1];
    need(set<string>{"check", "prove", "build", "test", "run"}.count(cmd),
         "unknown command");
    need(argc == 3 || (argc == 5 && string(argv[3]) == "-o" && cmd == "build"),
         "invalid flags");
    set<fs::path> seen, active;
    int tests = 0;
    function<void(fs::path)> load = [&](fs::path path) {
      if (fs::is_directory(path))
        path /= "main.gen";
      path = fs::canonical(path);
      need(path.extension() == ".gen" && !active.count(path), "invalid import");
      if (!seen.insert(path).second)
        return;
      active.insert(path);
      Parser p(readFile(path));
      while (!p.t.empty()) {
        v.where = path.string() + ":" + to_string(p.line);
        if (p.eat(";"))
          continue;
        if (p.eat("import")) {
          auto s = p.take();
          need(s.starts_with("\".") && s.ends_with("\""),
               "relative imports only");
          load(path.parent_path() / s.substr(1, s.size() - 2));
          continue;
        }
        if (p.eat("type")) {
          auto name = p.id();
          need(name.size() > 1 &&
                   !set<string>{"Int", "Bool", "Str", "Unit", "List"}.count(
                       name) &&
                   !recordNames.count(name),
               "invalid record name");
          p.want("{");
          set<string> names;
          vector<pair<string, string>> fields;
          while (!p.eat("}")) {
            auto field = p.id();
            p.want(":");
            auto t = p.type();
            need(names.insert(field).second && t != "U", "invalid field");
            fields.emplace_back(field, t);
            if (!p.eat(",")) {
              p.want("}");
              break;
            }
          }
          recordNames.insert(name);
          v.records.emplace("Rec_" + name, fields);
          v.order.push_back("Rec_" + name);
          continue;
        }
        auto f = p.function();
        if (!f.test.empty())
          f.name = "test_" + to_string(++tests);
        need(v.fns.emplace(f.name, f).second, "duplicate " + f.name);
      }
      active.erase(path);
    };
    load(argv[2]);
    need(!v.fns.empty(), "empty project");
    auto code = v.compile(cmd == "test");
    if (cmd == "check" || cmd == "prove") {
      cout << "PROVED " << v.fns.size() << " declarations, " << v.count
           << " obligations\n";
      return 0;
    }
    if (cmd == "test")
      need(tests, "no tests");
    else
      need(v.fns.count("main") || v.fns.count("solve"), "missing entry point");
    char dir[] = "/tmp/genesis07-XXXXXX";
    need(mkdtemp(dir), "temp directory");
    struct Cleanup {
      string dir;
      ~Cleanup() {
        error_code e;
        fs::remove_all(dir, e);
      }
    } cleanup{dir};
    string src = string(dir) + "/app.cpp", bin = string(dir) + "/app";
    ofstream(src) << runtime_text << "\n" << code;
    pid_t pid = fork();
    need(pid >= 0, "fork");
    if (!pid) {
      execlp("g++", "g++", "-std=c++20", "-O3", src.c_str(), "-o", bin.c_str(),
             nullptr);
      _exit(127);
    }
    int status;
    need(waitpid(pid, &status, 0) == pid && status == 0,
         "native backend failed");
    if (cmd == "build") {
      fs::copy_file(bin, argc == 5 ? argv[4] : "a.out");
      return 0;
    }
    pid = fork();
    need(pid >= 0, "fork");
    if (!pid) {
      execl(bin.c_str(), bin.c_str(), nullptr);
      _exit(127);
    }
    need(waitpid(pid, &status, 0) == pid && status == 0, "program failed");
    if (cmd == "test")
      cout << tests << " passed\n";
  } catch (exception &e) {
    cerr << "Genesis rejected " << v.where << ": " << e.what() << "\n";
    return 1;
  }
}
