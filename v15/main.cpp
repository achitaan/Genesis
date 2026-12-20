
#include "llvm.hpp"
#include "infer.hpp"
#include "object.hpp"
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
      cout << "Genesis 1.5.0 LLVM preview\n";
      return 0;
    }
    need(argc >= 3,
         "genesis check|prove|ir|build|test|run FILE [-o PATH] [-- args]");
    string cmd = argv[1];
    need(set<string>{"check", "prove", "ir", "build", "test", "run"}.count(cmd),
         "unknown command");
    need(argc == 3 || (cmd == "run" && string(argv[3]) == "--") ||
             (argc == 5 && string(argv[3]) == "-o" && cmd == "build"),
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
    prepareFunctions(v.fns, v.inferred);
    v.certify(cmd == "test");
    auto code = IR(v).module(cmd == "test");
    if (cmd == "ir") {
      cout << code;
      return 0;
    }
    if (cmd == "check" || cmd == "prove") {
      if (cmd == "prove")
        for (auto &line : v.inferred)
          cout << "inferred " << line << "\n";
      cout << "PROVED " << v.fns.size() << " declarations, " << v.count
           << " obligations\n";
      return 0;
    }
    if (cmd == "test")
      need(tests, "no tests");
    else
      need(v.fns.count("main") || v.fns.count("solve") || v.fns.count("http"),
           "missing entry point");
    char dir[] = "/tmp/genesis15-XXXXXX";
    need(mkdtemp(dir), "temp directory");
    struct Cleanup {
      string dir;
      ~Cleanup() {
        error_code e;
        fs::remove_all(dir, e);
      }
    } cleanup{dir};
    string src = string(dir) + "/app.o", bin = string(dir) + "/app";
    object(code, src);
    auto runtime = fs::canonical("/proc/self/exe").parent_path() / "runtime.o";
    pid_t pid = fork();
    need(pid >= 0, "fork");
    if (!pid) {
      vector<string> link = {
          "cc",           src,        runtime.string(), "-Wl,--gc-sections",
          "-Wl,-Bstatic", "-lstdc++", "-Wl,-Bdynamic",  "-lgcc_s",
          "-lm"};
      // Self-contained CLI builds avoid loading dynamic dependencies at
      // startup. Services and instrumented builds use the system libc.
      if (!getenv("GENESIS_DYNAMIC_LIBC") &&
          code.find("@rt_serve(") == string::npos &&
          code.find("@rt_query(") == string::npos &&
          code.find("@rt_prefixedQuery(") == string::npos &&
          code.find("@rt_execSQL(") == string::npos)
        link = {
            "cc",       src,  runtime.string(), "-static", "-Wl,--gc-sections",
            "-lstdc++", "-lm"};
      if (code.find("@rt_gzip(") != string::npos ||
          code.find("@rt_gunzip(") != string::npos)
        link.push_back("-lz");
      if (code.find("@rt_query(") != string::npos ||
          code.find("@rt_prefixedQuery(") != string::npos ||
          code.find("@rt_execSQL(") != string::npos)
        link.push_back("-l:libsqlite3.so.0");
      link.insert(link.end(), {"-o", bin});
      vector<char *> args;
      for (auto &word : link)
        args.push_back(word.data());
      args.push_back(nullptr);
      execvp(args[0], args.data());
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
      vector<char *> av{bin.data()};
      for (int i = 4; i < argc; i++)
        av.push_back(argv[i]);
      av.push_back(nullptr);
      execv(bin.c_str(), av.data());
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
