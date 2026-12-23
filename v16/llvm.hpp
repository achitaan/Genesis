#pragma once
#include "verify.hpp"
// Functions uniformly pass i64. Immutable strings, lists and records use
// opaque runtime handles. Scalars stay in SSA after mem2reg.
struct IR {
  Verify &v;
  explicit IR(Verify &v) : v(v) {}
  struct Value {
    string t, x;
  };
  using Scope = map<string, Value>;
  string globals, code, allocas;
  map<string, string> literals;
  string initLiterals;
  set<const Node *> ephemeral;
  int seq = 0;
  map<string, size_t> external;
  string label() { return "b" + to_string(++seq); }
  string reg() { return "%r" + to_string(++seq); }
  void emit(string s) { code += "  " + s + "\n"; }
  void mark(string l) { code += l + ":\n"; }
  string assign(string s) {
    auto r = reg();
    emit(r + " = " + s);
    return r;
  }
  string slot() {
    auto r = reg();
    allocas += "  " + r + " = alloca i64\n";
    return r;
  }
  void store(string p, string x) { emit("store i64 " + x + ", ptr " + p); }
  string load(string p) { return assign("load i64, ptr " + p); }
  string boolean(string x) { return assign("icmp ne i64 " + x + ", 0"); }
  string cmp(string op, string x, string y) {
    auto bit = assign("icmp " + op + " i64 " + x + ", " + y);
    return assign("zext i1 " + bit + " to i64");
  }
  void branch(string cond, string y, string n) {
    auto b = boolean(cond);
    emit("br i1 " + b + ", label %" + y + ", label %" + n);
  }
  void jump(string l) { emit("br label %" + l); }
  string call(string k, vector<string> args, bool runtime = true) {
    if (runtime) {
      need(!external.count(k) || external.at(k) == args.size(),
           "runtime signature " + k);
      external[k] = args.size();
    }
    string c = "call i64 @" + string(runtime ? "rt_" : "fn_") + k + "(";
    for (size_t i = 0; i < args.size(); ++i)
      c += (i ? ", i64 " : "i64 ") + args[i];
    return assign(c + ")");
  }
  string literal(string s) {
    if (literals.count(s))
      return literals.at(s);
    string bytes;
    char hex[5];
    int len = 0;
    for (size_t i = 1; i + 1 < s.size(); i++) {
      unsigned char c = s[i];
      if (c == '\\') {
        c = s[++i];
        if (c == 'n')
          c = '\n';
        if (c == 't')
          c = '\t';
        if (c == 'r')
          c = '\r';
      }
      snprintf(hex, sizeof hex, "\\%02X", c);
      bytes += hex;
      ++len;
    }
    auto id = "@str" + to_string(++seq);
    globals += id + " = private constant [" + to_string(len + 1) +
               " x i8] c\"" + bytes + "\\00\"\n";
    // Construct each C++ view in stable aligned storage once at entry.
    auto descriptor = id + "_view";
    globals +=
        descriptor + " = private global [16 x i8] zeroinitializer, align 8\n";
    external["initText"] = 3;
    auto ptr = "ptrtoint (ptr " + descriptor + " to i64)";
    initLiterals += "  call i64 @rt_initText(i64 " + ptr +
                    ", i64 ptrtoint (ptr " + id + " to i64), i64 " +
                    to_string(len) + ")\n";
    return literals[s] = ptr;
  }
  string indexof(string t, string k) {
    int i = 0;
    for (auto &[f, _] : v.records.at(t)) {
      if (k == f)
        return to_string(i);
      i++;
    }
    fail("invalid field");
  }
  #include "join.hpp"
  Value expr(Scope &e, const Node &n) {
    auto &op = n.op;
    auto &a = n.a;
    if (auto it = probes.find(&n); it != probes.end()) {
      auto &[table, field] = it->second;
      if (rowHandles.count(&n))
        return {field ? "S" : "I",
                call("rowValue", {rowHandles.at(&n), to_string(field)})};
      auto key = expr(e, a[1]);
      return {field ? "S" : "I", call("probe", {load(e.at(table).x), key.x,
                                               to_string(field)})};
    }
    auto arg = [&](size_t i) { return expr(e, a.at(i)); };
    // Collapse a left-associated text chain. Evaluate each operand exactly
    // once, in source order, and never flatten numeric subexpressions.
    if (op == "+" && a[0].op == "+") {
      vector<const Node *> parts;
      const Node *first = &n;
      while (first->op == "+") {
        parts.push_back(&first->a[1]);
        first = &first->a[0];
      }
      if (first->op.starts_with("#\"") ||
          (first->op.starts_with("$") && e.count(first->op.substr(1)) &&
           e.at(first->op.substr(1)).t == "S")) {
        parts.push_back(first);
        auto ptr = reg(), count = to_string(parts.size());
        allocas += "  " + ptr + " = alloca i64, i64 " + count + "\n";
        size_t i = 0;
        for (auto it = parts.rbegin(); it != parts.rend(); ++it) {
          auto value = expr(e, **it);
          need(value.t == "S", "expected text concatenation");
          store(assign("getelementptr i64, ptr " + ptr + ", i64 " +
                       to_string(i++)),
                value.x);
        }
        return {"S", call("joinMany",
                          {assign("ptrtoint ptr " + ptr + " to i64"), count})};
      }
    }
    if (op[0] == '#') {
      auto s = op.substr(1);
      if (s[0] == '"')
        return {"S", literal(s)};
      return {"I", to_string(stoll(s))};
    }
    if (op[0] == '$') {
      if (op == "$true" || op == "$false")
        return {"B", op == "$true" ? "1" : "0"};
      auto var = e.at(op.substr(1));
      return {var.t, load(var.x)};
    }
    if (op == ">" && a[1].op == "#0" && a[0].op == "@len" &&
        !v.fns.count("len") && a[0].a[0].op == "@trim" && !v.fns.count("trim"))
      return {"B", call("nonblank", {expr(e, a[0].a[0].a[0]).x})};
    if (op == "!=" && a[1].op == "#\"\"" && a[0].op == "@trim" &&
        !v.fns.count("trim"))
      return {"B", call("nonblank", {expr(e, a[0].a[0]).x})};
    if (op == "list" || op == "record") {
      bool record = op == "record";
      string t = record ? a[0].op : "L";
      auto p = call("tuple", {to_string(a.size() - record)});
      for (size_t j = record; j < a.size(); j++) {
        auto i = record ? indexof(t, a[j].op) : to_string(j);
        auto x = record ? expr(e, a[j].a.at(0)) : arg(j);
        call("init", {p, i, x.x});
      }
      return {t, p};
    }
    if (op == "field") {
      auto z = arg(0);
      auto i = indexof(z.t, a[1].op);
      return {v.records.at(z.t).at(stoi(i)).second, call("at", {z.x, i})};
    }
    if (op == "index") {
      auto l = arg(0), i = arg(1);
      if (l.t == "T")
        return {"S", call(ephemeral.count(&n) ? "field" : "item", {l.x, i.x})};
      return {"I", call("at", {l.x, i.x})};
    }
    if (op[0] == '@' || op[0] == '~') {
      auto k = op.substr(1);
      if (k == "unwrapOr" && !v.fns.count(k)) {
        auto s = expr(e, a[0].a[0]);
        auto d = arg(1);
        return {"I", call("decimal", {s.x, d.x})};
      }
      if (k == "pack" && !v.fns.count(k) && a[0].op == "list" &&
          a[0].a.size() <= 32) {
        auto p = reg(), count = to_string(a[0].a.size());
        allocas += "  " + p + " = alloca i64, i64 " + count + "\n";
        int index = 0;
        for (auto &element : a[0].a) {
          auto value = expr(e, element);
          store(assign("getelementptr i64, ptr " + p + ", i64 " +
                       to_string(index++)),
                value.x);
        }
        return {"S", call("packFields",
                          {assign("ptrtoint ptr " + p + " to i64"), count})};
      }
      if (k == "nat" && !v.fns.count(k) && a.size() == 1)
        return {"I", call("nat", {arg(0).x, "1000000000000000"})};
      if (k == "nat" && !v.fns.count(k) &&
          (a[0].op == "index" ||
           (a[0].op == "@item" && !v.fns.count("item")))) {
        auto fields = expr(e, a[0].a[0]), index = expr(e, a[0].a[1]),
             limit = arg(1);
        return {"I", call("natField", {fields.x, index.x, limit.x})};
      }
      if (k == "nat" && !v.fns.count(k) && a[0].op == "@trim" &&
          !v.fns.count("trim")) {
        auto &cell = a[0].a[0];
        if (cell.op == "@item" && !v.fns.count("item")) {
          auto fields = expr(e, cell.a[0]), index = expr(e, cell.a[1]),
               limit = arg(1);
          return {"I", call("numberField", {fields.x, index.x, limit.x})};
        }
        auto text = expr(e, cell);
        auto limit = arg(1);
        return {"I", call("trimmedNat", {text.x, limit.x})};
      }
      // Avoid allocating a second copy just to add a literal line ending.
      if (writes.contains(&n) && a[2].op == "+" &&
          a[2].a[1].op == "#\"\\n\"") {
        auto line = expr(e, a[2].a[0]);
        return {"U", call("outputLine", {line.x})};
      }
      vector<string> args;
      string ts;
      for (auto &ch : a) {
        auto z = expr(e, ch);
        args.push_back(z.x);
        ts += z.t;
      }
      if (v.fns.count(k))
        return {v.fns.at(k).ret, call(k, args, false)};
      if (k == "text" && ts == "S") return {"S",args[0]};
      if (k == "text" && ts == "I") return {"S",call("str",args)};
      if (k == "flag") return {"I",args[0]};
      if (writes.contains(&n))
        return {"U", call("output", {args[2]})};
      if (&n == finalBuilder)
        return {"S", call("takeBuilt", args)};
      if (k == "put" && streamingRow)
        return {"U", call("putCopy", args)};
      if (k == "min" || k == "max") {
        auto b = assign(string("icmp ") + (k == "min" ? "slt" : "sgt") +
                        " i64 " + args[0] + ", " + args[1]);
        return {"I", assign("select i1 " + b + ", i64 " + args[0] + ", i64 " +
                            args[1])};
      }
      if (k == "satAdd") {
        // Both operands are within +/- (2^53 - 1), so i64 addition is exact.
        auto sum = assign("add i64 " + args[0] + ", " + args[1]);
        auto hi = assign("icmp sgt i64 " + sum + ", 9007199254740991");
        auto clamped =
            assign("select i1 " + hi + ", i64 9007199254740991, i64 " + sum);
        auto lo = assign("icmp slt i64 " + sum + ", -9007199254740991");
        return {"I", assign("select i1 " + lo +
                            ", i64 -9007199254740991, i64 " + clamped)};
      }
      if (k == "trim" && ephemeral.contains(&n)) {
        auto storage = reg();
        allocas += "  " + storage + " = alloca [16 x i8], align 8\n";
        auto ptr = assign("ptrtoint ptr " + storage + " to i64");
        return {"S", call("trimLocal", {ptr, args[0]})};
      }
      if (k == "item" && ephemeral.contains(&n))
        return {"S", call("field", args)};
      if (k == "and32" || k == "mul32" || k == "xor32") {
        auto instr = k.substr(0, k.size() - 2);
        auto value = assign(instr + " i64 " + args[0] + ", " + args[1]);
        return {"I", assign("and i64 " + value + ", 4294967295")};
      }
      if (k == "order_key")
        return {"U", call(ts == "DII" ? "order_int" : "order_text", args)};
      if (k == "print")
        return {"U", call("print" + ts, args)};
      if (k == "assertEq") {
        auto x = ts == "SS" ? call("equal", args) : cmp("eq", args[0], args[1]);
        return {"U", call("assert", {x})};
      }
      if (k == "len")
        k += ts;
      static map<string, string> types = {{"assert", "U"},
                                          {"numbers", "L"},
                                          {"pack", "S"},
                                          {"sortInts", "L"},
                                          {"fill", "L"},
                                          {"push", "L"},
                                          {"reverse", "L"},
                                          {"concat", "L"},
                                          {"prefix", "L"},
                                          {"diff", "L"},
                                          {"runs", "L"},
                                          {"str", "S"},
                                          {"readBytesOrEmpty", "L"},
                                          {"readTextOr", "S"},
                                          {"tryWriteText", "B"}};
      string type = types.count(k) ? types.at(k) : "I";
      if (v.extraTypes.count(k))
        type = v.extraTypes.at(k);
      return {type, call(k, args)};
    }
    auto x = arg(0);
    if (op == "u-")
      return {"I", assign("sub i64 0, " + x.x)};
    if (op == "u!")
      return {"B", cmp("eq", x.x, "0")};
    if (op == "&&" || op == "||" || op == "=>") {
      auto p = slot(), rhs = label(), end = label();
      store(p, op == "&&" ? "0" : "1");
      if (op == "||")
        branch(x.x, end, rhs);
      else
        branch(x.x, rhs, end);
      mark(rhs);
      store(p, arg(1).x);
      jump(end);
      mark(end);
      return {"B", load(p)};
    }
    // Build a prefixed query response in one owned allocation.
    if (op == "+" && x.t == "S" && a[1].op == "@query" &&
        !v.fns.count("query")) {
      vector<string> args{x.x};
      for (auto &ch : a[1].a)
        args.push_back(expr(e, ch).x);
      return {"S", call("prefixedQuery", args)};
    }
    auto y = arg(1);
    if (x.t == "S") {
      if (op == "+" && ephemeral.count(&n)) {
        auto ptr = reg();
        allocas += "  " + ptr + " = alloca [48 x i8], align 8\n";
        return {"S", call("joinLocal", {assign("ptrtoint ptr "+ptr+" to i64"),x.x,y.x})};
      }
      if (op == "+")
        return {"S", call("join", {x.x, y.x})};
      auto eq = call("equal", {x.x, y.x});
      return {"B", op == "==" ? eq : cmp("eq", eq, "0")};
    }
    static map<string, string> ops = {
        {"+", "add"}, {"-", "sub"}, {"*", "mul"}, {"/", "sdiv"}, {"%", "srem"}};
    if (ops.count(op))
      return {"I", assign(ops.at(op) + " i64 " + x.x + ", " + y.x)};
    static map<string, string> comparisons = {{">", "sgt"},  {"<", "slt"},
                                              {">=", "sge"}, {"<=", "sle"},
                                              {"==", "eq"},  {"!=", "ne"}};
    return {"B", cmp(comparisons.at(op), x.x, y.x)};
  }
  // Streaming is valid only for loops whose effects can be rolled back.
  // Use an allowlist so new node kinds default to the ordinary list path.
  bool scalarBody(const Scope &e, const Node &n) {
    auto &op = n.op;
    if (op.starts_with("$")) {
      auto it = e.find(op.substr(1));
      return it == e.end() || it->second.t == "I" || it->second.t == "B";
    }
    if (op.starts_with("#"))
      return op.size() > 1 && op[1] != '"';
    static const set<string> allowed = {
        "block", "if", "=",  ":=", "+=",   "-=",   "+",   "-",  "*",
        "/",     "%",  "u-", "u!", "&&",   "||",   "=>",  "==", "!=",
        ">",     ">=", "<",  "<=", "@min", "@max", "@abs"};
    if (!allowed.count(op) || (op[0] == '@' && v.fns.count(op.substr(1))))
      return false;
    for (auto &child : n.a)
      if (!scalarBody(e, child))
        return false;
    return true;
  }
  void scanLoop(Scope e, const Node &n) {
    if (&n == stdinLoop)
      lazyInput = true;
    auto &a = n.a;
    auto text = expr(e, a[2].a[0]);
    auto data =
        assign("inttoptr i64 " + call("scanBegin", {text.x}) + " to ptr");
    vector<pair<string, string>> original;
    for (auto &[k, var] : e)
      if (var.t == "I" || var.t == "B")
        original.emplace_back(var.x, load(var.x));
    auto i = slot(), x = slot(), next = label(), test = label(), body = label(),
         finish = label(), rollback = label(), end = label();
    store(i, "0");
    e[a[0].op] = {"I", i};
    e[a[1].op] = {"I", x};
    jump(next);
    mark(next);
    auto base = load(i);
    auto count = call("scanNext", {});
    branch(cmp("sgt", count, "0"), test, finish);
    mark(test);
    auto j = load(i);
    auto offset = assign("sub i64 " + j + ", " + base);
    branch(cmp("slt", offset, count), body, next);
    mark(body);
    store(x,
          load(assign("getelementptr i64, ptr " + data + ", i64 " + offset)));
    need(!block(e, a[4], false), "invalid scan body");
    store(i, assign("add i64 " + j + ", 1"));
    jump(test);
    mark(finish);
    branch(cmp("slt", count, "0"), rollback, end);
    mark(rollback);
    for (auto &[p, value] : original)
      store(p, value);
    jump(end);
    mark(end);
  }
  // A string descriptor (unlike its byte range) may be stack-owned.
  // Propagate possible aliases through trim and local bindings. A store,
  // return, unknown call, record construction or shadowed intrinsic forces
  // the stable path. Even table inserts copy the descriptor by value.
  bool consumed(const Node &n, const string &name, bool sink = false) {
    if (n.op == name)
      return sink;
    bool safe = n.op == "==" || n.op == "!=" || n.op == "+";
    if (n.op.starts_with("@") && !v.fns.count(n.op.substr(1))) {
      static const set<string> byValue = {
          "@nat",    "@split", "@len",     "@digits",     "@collect",  "@put",
          "@bump", "@tally", "@lookup", "@has", "@order_key", "@bounded", "@startsWith", "@contains", "@quote",
          "@words",  "@lex",   "@print",   "@slice",      "@column"};
      safe = byValue.count(n.op) || (sink && n.op == "@trim");
    }
    for (auto &child : n.a)
      if (!consumed(child, name, safe))
        return false;
    return true;
  }
  void shortFields(const Node &n, bool sink) {
    if ((n.op == "@item" || n.op == "index" || n.op == "@trim") && sink &&
        !v.fns.count(n.op.substr(1)))
      ephemeral.insert(&n);
    bool safe = n.op == "==" || n.op == "!=" || n.op == "+";
    if (n.op.starts_with("@") && !v.fns.count(n.op.substr(1))) {
      static const set<string> byValue = {
          "@nat",        "@len",      "@digits", "@bounded",
          "@startsWith", "@contains", "@quote",  "@print"};
      safe = byValue.count(n.op) || (sink && n.op == "@trim");
    }
    for (auto &child : n.a)
      shortFields(child, safe);
  }
  // Helpers may take scalars or immutable text and sequences. Text results
  // are consumed within the row. Reject recursive cycles and mutable handles.
  map<string, bool> isolation;
  bool streamingRow = false;
  // A nested lines() reader takes its own arena mark after the outer one.
  bool isolated(const Fn &f) {
    if (isolation.count(f.name))
      return isolation.at(f.name);
    isolation[f.name] = false;
    auto scalar = [](const string &t) { return t == "I" || t == "B"; };
    for (auto &[key, t] : f.params)
      if (!scalar(t) && t != "S" && t != "T")
        return false;
    if (!scalar(f.ret) && f.ret != "S") {
      if (!v.records.count(f.ret))
        return false;
      for (auto &[key, t] : v.records.at(f.ret))
        if (!scalar(t))
          return false;
    }
    function<bool(const Node &)> leaf = [&](const Node &n) {
      if (n.op.starts_with("~"))
        return false;
      if (n.op.starts_with("@")) {
        static const set<string> allowed = {
            "@lines",      "@len",        "@abs",      "@min",    "@max",
            "@trim",       "@startsWith", "@contains", "@satAdd", "@satMul",
            "@split",      "@item",       "@nat",      "@digits", "@bounded",
            "@ceilMulDiv", "@pack",       "@words", "@mul", "@mulDiv", "@mulDivUp"};
        auto fn = v.fns.find(n.op.substr(1));
        if (fn == v.fns.end() ? !allowed.count(n.op) : !isolated(fn->second))
          return false;
      }
      for (auto &child : n.a)
        if (!leaf(child))
          return false;
      return true;
    };
    return isolation[f.name] = leaf(f.body);
  }
  // No alias into a row or its temporary arena may outlive the iteration.
  // Only scalar writes and calls which copy their arguments are safe.
  bool rowBody(const Scope &e, const Node &n) {
    auto &op = n.op;
    if (op == "=" || op == "+=" || op == "-=") {
      if (!n.a[0].op.starts_with("$"))
        return false;
      auto it = e.find(n.a[0].op.substr(1));
      if (it != e.end() && it->second.t != "I" && it->second.t != "B")
        return false;
    } else if (op.starts_with("@")) {
      static const set<string> safe = {
          "@nat",      "@len",     "@trim",  "@item",  "@split",
          "@satAdd",   "@satMul",  "@min",   "@max",   "@abs",
          "@digits",   "@str",     "@bump",  "@tally", "@ceilMulDiv",
          "@collect",  "@append",  "@has",   "@slice", "@startsWith",
          "@text", "@setCount", "@advance", "@flag", "@edge", "@oneOf", "@contains", "@bounded", "@words", "@pack",  "@lookup",
          "@put", "@mul", "@mulDiv", "@mulDivUp", "@order_key", "@order_item"};
      auto fn = v.fns.find(op.substr(1));
      if (fn == v.fns.end() ? !safe.count(op) : !isolated(fn->second))
        return false;
    } else if (op.starts_with("~") || op == "return" || op == "each" ||
               op == "for" || op == "while" || op == "record")
      return false;
    for (auto &a : n.a)
      if (!rowBody(e, a))
        return false;
    return true;
  }
  int refs(const Node &n, const string &name) {
    int total = n.op == name;
    for (auto &a : n.a)
      total += refs(a, name);
    return total;
  }
  // A fresh, append-only table with exactly one literal key can be sent
  // directly to stdout in a pure, single-entry filter. Reject aliases,
  // early returns, overloads and calls to solve from the program.
  set<const Node *> writes;
  void directOutput(const Fn &f) {
    if (!finalBuilder || f.io || v.fns.count("main") || v.fns.count("http") ||
        v.fns.count("append") || v.fns.count("built") || v.fns.count("table"))
      return;
    for (auto &[name, fn] : v.fns)
      if (refs(fn.body, "@solve") || refs(fn.body, "~solve"))
        return;
    auto &args = finalBuilder->a;
    auto name = args[0].op;
    if (!name.starts_with("$") || !args[1].op.starts_with("#\"") ||
        refs(f.body, "return"))
      return;
    bool fresh = false;
    for (auto &st : f.body.a)
      if (st.op == ":=" && st.a[0].op == name && st.a[1].op == "@table")
        fresh = true;
    if (!fresh)
      return;
    set<const Node *> candidates;
    function<void(const Node &)> visit = [&](const Node &n) {
      if (n.op == "@append" && n.a[0].op == name && n.a[1].op == args[1].op)
        candidates.insert(&n);
      for (auto &ch : n.a)
        visit(ch);
    };
    visit(f.body);
    if (size_t(refs(f.body, name)) == 2 + candidates.size())
      writes = move(candidates);
  }
  const Node *finalBuilder = nullptr;
  const Node *stdinLoop = nullptr;
  bool lazyInput = false;
  void streamFields(Scope e, const Node &n) {
    auto &a = n.a;
    bool file = a[2].op == "@lines";
    bool readStdin = &n == stdinLoop && rowBody(e, a[4]);
    if (readStdin)
      lazyInput = true;
    auto text = expr(e, a[2].a[0]),
         sep = file ? Value{"S", "0"} : expr(e, a[2].a[1]);
    auto storage = reg(), idx = slot(), val = slot(), head = label(),
         body = label(), done = label();
    allocas += "  " + storage + " = alloca [64 x i8], align 8\n";
    emit("call void @llvm.lifetime.start.p0(i64 64, ptr " + storage + ")");
    auto cursor =
        call(file ? "fileCursor" : "cursor",
             {assign("ptrtoint ptr " + storage + " to i64"), text.x, sep.x});
    store(idx, "0");
    jump(head);
    mark(head);
    auto i = load(idx), item = call("nextField", {cursor, i});
    branch(item, body, done);
    mark(body);
    store(val, item);
    e[a[0].op] = {"I", idx};
    e[a[1].op] = {"S", val};
    auto outerRow = streamingRow;
    streamingRow = file || readStdin;
    need(!block(e, a[4], false), "invalid split body");
    streamingRow = outerRow;
    store(idx, assign("add i64 " + i + ", 1"));
    jump(head);
    mark(done);
    emit("call void @llvm.lifetime.end.p0(i64 64, ptr " + storage + ")");
  }
  // An isolated scalar helper may read the span but cannot return it.
  // Other users must be intrinsic consumers or copy the descriptor.
  bool localReads(const Node &tree, const string &name) {
    if (tree.op == name)
      return false;
    for (size_t i = 0; i < tree.a.size(); i++) {
      if (tree.a[i].op == name && tree.op.starts_with("@")) {
        auto fn = v.fns.find(tree.op.substr(1));
        if (fn != v.fns.end() && isolated(fn->second) &&
            localReads(fn->second.body, "$" + fn->second.params.at(i).first))
          continue;
      }
      if (i == 0 && tree.a[i].op == name &&
          (tree.op == "index" || tree.op == "@item" || tree.op == "@len" ||
           tree.op == "@numberList") &&
          !v.fns.count(tree.op.substr(1)))
        continue;
      if (!localReads(tree.a[i], name))
        return false;
    }
    return true;
  }
  bool block(Scope e, const Node &b, bool tail) {
    vector<string> temporaries;
    for (auto &n : b.a) {
      auto &op = n.op;
      auto &a = n.a;
      if (skip.count(&n)) continue;
      bool last = tail && &n == &b.a.back();
      if (op == "expr" || op == "return") {
        bool fused = false;
        for (auto &j : joints) {
          if (&a[0] != j.count) continue;
          auto &args = j.count->a;
          auto field = [&](const Node &z) {
            if (z.op == "@item" || z.op == "index")
              return call("field", {expr(e,z.a[0]).x, expr(e,z.a[1]).x});
            return expr(e,z).x;
          };
          call("observe", {load(e.at(j.name).x), expr(e,args[1]).x,
                           expr(e,args[2]).x, field(j.first->a[2]),
                           field(j.second->a[2])});
          fused = true;
          break;
        }
        if (fused) continue;
        auto r = expr(e, a[0]);
        if (op == "return" || last) {
          emit("ret i64 " + r.x);
          return true;
        }
        continue;
      }
      if (op == "if") {
        auto y = label(), no = label(), end = label();
        branch(expr(e, a[0]).x, y, no);
        mark(y);
        bool r = block(e, a[1], last);
        if (!r)
          jump(end);
        mark(no);
        bool s = block(e, a[2], last);
        if (!s)
          jump(end);
        if (r && s)
          return true;
        mark(end);
        continue;
      }
      if (op == "while") {
        auto h = label(), body = label(), end = label();
        jump(h);
        mark(h);
        branch(expr(e, a[0]).x, body, end);
        mark(body);
        if (!block(e, a[3], false))
          jump(h);
        mark(end);
        continue;
      }
      if (op == "for") {
        auto lo = expr(e, a[1]), hi = expr(e, a[2]);
        auto count =
            call("max", {"0", assign("sub i64 " + hi.x + ", " + lo.x)});
        auto &st = a[3].a[0];
        auto &f = st.a[1];
        string delta;
        if (f.op == "$" + a[0].op) {
          auto one = assign("sub i64 " + count + ", 1");
          auto z = assign("mul i64 " + count + ", " + one);
          delta = assign("sdiv i64 " + z + ", 2");
        } else
          delta = assign("mul i64 " + count + ", " + expr(e, f).x);
        auto p = e.at(st.a[0].op.substr(1)).x;
        store(p, assign(string(st.op == "+=" ? "add" : "sub") + " i64 " +
                        load(p) + ", " + delta));
        continue;
      }
      if (op == "each") {
        if (a[2].op == "@lines" && !v.fns.count("lines") && rowBody(e, a[4])) {
          streamFields(e, n);
          continue;
        }
        if (a[2].op == "@split" && !v.fns.count("split") &&
            consumed(a[4], "$" + a[1].op)) {
          streamFields(e, n);
          continue;
        }
        if (a[2].op == "@numbers" && !v.fns.count("numbers") &&
            scalarBody(e, a[4])) {
          scanLoop(e, n);
          continue;
        }
        auto xs = expr(e, a[2]);
        if (xs.t == "T" && ingest(e,n,xs.x)) continue;
        // The sequence itself must precede the mark. Only scalar writes
        // and retaining sinks may cross the rollback point.
        bool reclaim = xs.t == "T" && rowBody(e, a[4]);
        string checkpoint;
        if (reclaim) {
          auto ptr = reg();
          allocas += "  " + ptr + " = alloca [64 x i8], align 8\n";
          checkpoint = assign("ptrtoint ptr " + ptr + " to i64");
          call("markRow", {checkpoint});
        }
        auto len = call("len" + xs.t, {xs.x});
        for (auto &j : joints)
          if (j.loop == &n)
            call("reserveIndex", {load(e.at(j.name).x), len});
        string data;
        if (xs.t == "L")
          data = assign("inttoptr i64 " + call("data", {xs.x}) + " to ptr");
        auto i = slot(), x = slot(), h = label(), body = label(), end = label();
        store(i, "0");
        jump(h);
        mark(h);
        auto j = load(i);
        branch(cmp("slt", j, len), body, end);
        mark(body);
        if (xs.t == "L") {
          auto ptr = assign("getelementptr i64, ptr " + data + ", i64 " + j);
          store(x, load(ptr));
        } else
          store(x, call("word", {xs.x, j}));
        auto local = e;
        local[a[0].op] = {"I", i};
        local[a[1].op] = {xs.t == "T" ? "S" : "I", x};
        auto outer = streamingRow;
        streamingRow = reclaim;
        bool returned = block(local, a[4], false);
        streamingRow = outer;
        if (!returned) {
          if (reclaim)
            call("restoreRow", {checkpoint});
          store(i, assign("add i64 " + j + ", 1"));
          jump(h);
        }
        mark(end);
        continue;
      }
      if (op == ":=") {
        vector<const Node *> uses;
        string table;
        if (composite(e, b, n, uses, table)) {
          auto left = expr(e, a[1].a[0]), right = expr(e, a[1].a[1]);
          auto row = call("findPair", {load(e.at(table).x),left.x,right.x});
          for (auto use : uses) rowHandles[use] = row;
          continue;
        }
        bool sink = true;
        for (auto it = &n + 1; it != b.a.data() + b.a.size(); ++it)
          if (!consumed(*it, a[0].op)) {
            sink = false;
            break;
          }
        shortFields(a[1], sink);
        if (a[1].op == "+" && sink)
          for (auto &j : joints)
            if (j.count->a[1].op == a[0].op && refs(b,a[0].op) == 4 &&
                any_of(b.a.begin(), b.a.end(), [&](auto &st){
                  return st.op == "expr" && &st.a[0] == j.count;
                })) ephemeral.insert(&a[1]);
      }
      if (op == ":=" && (a[1].op == "@words" || a[1].op == "@split") &&
          !v.fns.count(a[1].op.substr(1))) {
        bool local = true;
        for (auto it = &n + 1; it != b.a.data() + b.a.size(); ++it)
          if (!localReads(*it, a[0].op)) {
            local = false;
            break;
          }
        if (local) {
          auto storage = reg();
          allocas += "  " + storage + " = alloca [128 x i8], align 8\n";
          emit("call void @llvm.lifetime.start.p0(i64 128, ptr " + storage +
               ")");
          temporaries.push_back(storage);
          auto text = expr(e, a[1].a[0]);

          auto handle = assign("ptrtoint ptr " + storage + " to i64");
          auto p = slot();
          if (a[1].op == "@words")
            store(p, call("wordsLocal", {handle, text.x}));
          else {
            auto sep = expr(e, a[1].a[1]);
            store(p, call("splitLocal", {handle, text.x, sep.x}));
          }
          e[a[0].op.substr(1)] = {"T", p};
          continue;
        }
      }
      auto rhs = expr(e, a[1]);
      auto k = a[0].op.substr(1);
      if (op == ":=") {
        auto p = slot();
        store(p, rhs.x);
        e[k] = {rhs.t, p};
        continue;
      }
      if (a[0].op == "index") {
        auto p = e.at(a[0].a[0].op.substr(1)).x;
        auto i = expr(e, a[0].a[1]);
        store(p, call("set", {load(p), i.x, rhs.x}));
        continue;
      }
      auto p = e.at(k).x;
      if (op != "=")
        rhs.x = assign(string(op == "+=" ? "add" : "sub") + " i64 " + load(p) +
                       ", " + rhs.x);
      store(p, rhs.x);
    }
    for (auto &storage : temporaries)
      emit("call void @llvm.lifetime.end.p0(i64 128, ptr " + storage + ")");
    return false;
  }
  string module(bool test) {
    string defs;
    globals += "declare void @llvm.lifetime.start.p0(i64 immarg, ptr "
               "nocapture)\ndeclare void @llvm.lifetime.end.p0(i64 immarg, ptr "
               "nocapture)\n";
    for (auto &[name, f] : v.fns) {
      code = allocas = "";
      planJoins(f);

      Scope e;
      string sig;
      for (auto &[k, t] : f.params) {
        auto p = slot(), x = reg();
        if (!sig.empty())
          sig += ", ";
        sig += "i64 " + x;
        store(p, x);
        e[k] = {t, p};
      }
      if (!test && name == "solve" && f.params.size() == 1) {
        // The filter receives only immutable text. Its tables are local,
        // so the final result may take ownership of a builder's buffer.
        if (f.params[0].second == "S" && !f.body.a.empty()) {
          auto &last = f.body.a.back();
          if ((last.op == "expr" || last.op == "return") &&
              last.a[0].op == "@built")
            finalBuilder = &last.a[0];
        }
        directOutput(f);
        auto input = "$" + f.params[0].first;
        if (refs(f.body, input) == 1) {
          for (auto &n : f.body.a)
            if (n.op == "each" && n.a[2].op == "@numbers" &&
                n.a[2].a.size() == 1 && n.a[2].a[0].op == input)
              stdinLoop = &n;
            else if (n.op == "each" && n.a[2].op == "@split" &&
                     n.a[2].a.size() == 2 && n.a[2].a[0].op == input &&
                     n.a[2].a[1].op == "#\"\\n\"")
              stdinLoop = &n;
        }
      }
      if (!block(e, f.body, f.ret != "U"))
        emit("ret i64 0");
      defs += "define internal i64 @fn_" + name + "(" + sig + ") {\nentry:\n" +
              allocas + code + "}\n";
    }
    code = initLiterals;
    if (test) {
      for (auto &[k, f] : v.fns)
        if (!f.test.empty())
          call(k, {}, false);
    } else if (v.fns.count("main"))
      call("main", {}, false);
    else if (v.fns.count("http"))
      call("serve", {"ptrtoint (ptr @fn_http to i64)"});
    else if (v.fns.count("solve"))
      call("output",
           {call("solve", {lazyInput ? string("0") : call("input", {})},
                 false)});
    emit("ret i32 0");
    defs += "define i32 @gen_entry() {\nentry:\n" + code + "}\n";
    for (auto &[name, size] : external) {
      globals += "declare i64 @rt_" + name + "(";
      for (size_t i = 0; i < size; ++i)
        globals += i ? ",i64" : "i64";
      globals += ")\n";
    }
    return "target triple = \"x86_64-pc-linux-gnu\"\n" + globals + defs;
  }
};
