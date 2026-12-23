#pragma once
#include "parse.hpp"
#include "runtime.hpp"
#include <z3++.h>
using Z = z3::expr;
struct V {
  string t;
  Z z, n, m;
  map<string, V> fields;
  V(string t, Z z) : t(t), z(z), n(z.ctx().int_val(0)), m(z.ctx().int_val(0)) {}
  V(Z z, Z n, Z m) : t("L"), z(z), n(n), m(m) {}
};
using Env = map<string, V>;
struct State {
  Env vars;
  Z path;
  optional<V> ret;
  set<string> fixed;
};
struct Verify {
  z3::context ctx;
  Z zero = ctx.int_val(0), limit = ctx.int_val("9007199254740991"),
    counter = ctx.int_val("1000000000000000");
  map<string, Fn> fns;
  map<string, vector<pair<string, string>>> records;
  vector<string> order;
  vector<string> stack;
  map<string, Z> measures;
  int seq = 0, count = 0, budget = 0;
  bool io = false, spec = false;
  vector<string> inferred;
  // Candidate bounds are mathematical expressions over the incoming value
  // and the iteration count. They never become machine arithmetic.
  struct Bound {
    string key;
    Z base;
    int slope;
    bool upper;
    Z holds(const State &q, Z index) const {
      Z value = q.vars.at(key).z;
      return upper ? value <= base + index * slope
                   : value >= base - index * slope;
    }
  };
  string where;
  Z absz(Z x) { return z3::ite(x >= 0, x, -x); }
  Z maxz(Z x, Z y) { return z3::ite(x >= y, x, y); }
  Z fresh(z3::sort sort) {
    return ctx.constant(("x" + to_string(++seq)).c_str(), sort);
  }
  // Each entry defines one fresh name as an exact rounded quotient. Leaving
  // an entry out only weakens the hypotheses, so an unsat answer stays valid.
  vector<Z> definitions;
  void check(Z p, Z goal, string why) {
    count++;
    Z bad = (p && !goal).simplify();
    if (bad.is_false())
      return;
    z3::solver solver(ctx);
    solver.set("timeout", 5000u);
    solver.add(bad);
    auto r = solver.check();
    if (r != z3::unsat && !definitions.empty()) {
      // Bounds alone were not enough. Retry with the exact quotients.
      solver.reset();
      solver.set("timeout", 5000u);
      solver.add(bad);
      for (auto &definition : definitions)
        solver.add(definition);
      r = solver.check();
    }
    if (r == z3::sat) {
      string hint;
      if (why == "integer range")
        hint = "\n  This sum or product may pass 9007199254740991. Give its inputs "
               "smaller ranges, use mul(a,b) or mulDiv(a,b,d) for products, or "
               "satAdd for sums.";
      if (why == "zero divisor")
        hint = "\n  The divisor may be zero here. Test it first or divide by "
               "max(1,n).";
      if (why == "index bounds")
        hint = "\n  Compare the index with len(...) first.";
      fail("E_UNPROVED " + why + hint + "\n  Counterexample: " +
           regex_replace(solver.get_model().to_string(), regex("\\s+"), " "));
    }
    need(r == z3::unsat,
         "E_UNPROVED inconclusive " + why + " " + goal.to_string());
  }
  // The facts on this path that share names with x, directly or through other
  // facts. Leaving facts out only weakens the hypotheses. The linear form also
  // leaves out products and quotients of two unknowns, which are slow to use.
  Z relevant(Z path, Z x, bool linear) {
    auto names = [&](Z root) {
      set<unsigned> seen, out;
      vector<Z> stack{root};
      while (!stack.empty()) {
        auto n = stack.back();
        stack.pop_back();
        if (!seen.insert(n.id()).second)
          continue;
        if (n.is_quantifier())
          stack.push_back(n.body());
        if (!n.is_app())
          continue;
        if (n.is_const() && n.decl().decl_kind() == Z3_OP_UNINTERPRETED)
          out.insert(n.id());
        for (unsigned k = 0; k < n.num_args(); ++k)
          stack.push_back(n.arg(k));
      }
      return out;
    };
    auto curved = [&](Z root) {
      set<unsigned> seen;
      vector<Z> stack{root};
      while (!stack.empty()) {
        auto n = stack.back();
        stack.pop_back();
        if (!seen.insert(n.id()).second)
          continue;
        if (n.is_quantifier())
          return true;
        if (!n.is_app())
          continue;
        auto kind = n.decl().decl_kind();
        unsigned unknown = 0;
        for (unsigned k = 0; k < n.num_args(); ++k) {
          unknown += !n.arg(k).is_numeral();
          stack.push_back(n.arg(k));
        }
        if (kind == Z3_OP_MUL && unknown > 1)
          return true;
        if ((kind == Z3_OP_IDIV || kind == Z3_OP_MOD) && !n.arg(1).is_numeral())
          return true;
      }
      return false;
    };
    vector<pair<Z, set<unsigned>>> facts;
    set<unsigned> seen;
    vector<Z> stack{path};
    while (!stack.empty()) {
      auto n = stack.back();
      stack.pop_back();
      if (!seen.insert(n.id()).second)
        continue;
      if (n.is_app() && n.is_and())
        for (unsigned k = 0; k < n.num_args(); ++k)
          stack.push_back(n.arg(k));
      else if (!linear || !curved(n))
        facts.push_back({n, names(n)});
    }
    auto reached = names(x);
    vector<bool> used(facts.size());
    Z out = ctx.bool_val(true);
    for (bool grew = true; grew;) {
      grew = false;
      for (size_t k = 0; k < facts.size(); ++k) {
        auto &[fact, own] = facts[k];
        if (used[k] || none_of(own.begin(), own.end(), [&](unsigned v) {
              return reached.count(v); }))
          continue;
        used[k] = grew = true;
        reached.insert(own.begin(), own.end());
        out = out && fact;
      }
    }
    return out;
  }
  // The proved largest value of v on this path, if every query is answered in
  // time. This searches with plain solver queries because the Z3 4.8 optimizer
  // can crash when its timeout fires.
  optional<Z> largest(Z path, Z v, unsigned milliseconds) {
    z3::solver solver(ctx);
    solver.set("timeout", milliseconds);
    solver.add(path);
    if (solver.check() != z3::sat)
      return {};
    auto low = solver.get_model().eval(v, true).simplify();
    // Is there a value of at least this size? If so, low moves to it.
    auto reach = [&](Z least) {
      solver.push();
      solver.add(v >= least);
      auto r = solver.check();
      if (r == z3::sat)
        low = solver.get_model().eval(v, true).simplify();
      solver.pop();
      return r;
    };
    auto step = ctx.int_val(1);
    auto high = low;
    for (int round = 0;; ++round) {
      if (round == 128 || !low.is_numeral())
        return {};
      auto next = (low + step).simplify();
      auto r = reach(next);
      if (r == z3::unknown)
        return {};
      if (r == z3::unsat) {
        high = (next - 1).simplify();
        break;
      }
      step = (step * 4).simplify();
    }
    // Every value on the path is at most high, and low is attained.
    while ((low < high).simplify().is_true()) {
      auto middle = ((low + high + 1) / 2).simplify();
      auto r = reach(middle);
      if (r == z3::unknown || !low.is_numeral())
        return {};
      if (r == z3::unsat)
        high = (middle - 1).simplify();
    }
    return high;
  }
  // Proved numeric bounds of one integer term on this path, if any.
  optional<pair<Z, Z>> interval(State &s, Z x) {
    if (x.is_numeral())
      return pair<Z, Z>{x, x};
    // The linear facts nearly always suffice. The solver can run far past its
    // timeout on products, so those facts are only a fallback.
    auto all = relevant(s.path, x, false), linear = relevant(s.path, x, true);
    auto maxOf = [&](Z v) {
      auto m = largest(linear, v, 3000u);
      return m ? m : largest(all, v, 3000u);
    };
    auto hi = maxOf(x);
    if (!hi)
      return {};
    auto lo = maxOf(-x);
    if (!lo)
      return {};
    return pair<Z, Z>{-(*lo), *hi};
  }
  // A bilinear product takes both extrema at corners of the rectangle
  // given by the proved operand bounds.
  optional<pair<Z, Z>> corners(State &s, Z a, Z b) {
    auto x = interval(s, a), y = interval(s, b);
    if (!x || !y)
      return {};
    auto [l, h] = *x;
    auto [r, t] = *y;
    auto upper = maxz(maxz(l * r, l * t), maxz(h * r, h * t)).simplify();
    auto lower = -maxz(maxz(-l * r, -l * t), maxz(-h * r, -h * t)).simplify();
    return pair<Z, Z>{lower.simplify(), upper};
  }
  Z product(State &s, Z a, Z b) {
    a = a.simplify();
    b = b.simplify();
    Z z = a * b;
    if (a.is_numeral() || b.is_numeral())
      return z;
    if (auto range = corners(s, a, b))
      s.path = s.path && z >= range->first && z <= range->second;
    return z;
  }
  void safe(State &s, Z x) {
    check(s.path, x >= -limit && x <= limit, "integer range");
  }
  V input(State &s, string t) {
    if (t == "I") {
      auto x = fresh(ctx.int_sort());
      s.path = s.path && x >= -limit && x <= limit;
      return {t, x};
    }
    if (t == "B")
      return {t, fresh(ctx.bool_sort())};
    if (t == "S")
      return {t, fresh(ctx.string_sort())};
    if (records.count(t)) {
      V v(t, zero);
      for (auto &[name, type] : records.at(t))
        v.fields.emplace(name, input(s, type));
      return v;
    }
    if (t == "D")
      return {t, zero};
    if (t == "T") {
      V v(t, zero);
      v.n = fresh(ctx.int_sort());
      s.path = s.path && v.n >= 0 && v.n <= ctx.int_val("4294967295");
      return v;
    }
    need(t == "L", "unsupported input");
    auto n = fresh(ctx.int_sort());
    s.path = s.path && n >= 0 && n <= ctx.int_val("4294967295");
    return {fresh(ctx.array_sort(ctx.int_sort(), ctx.int_sort())), n, limit};
  }
  V typed(V v, string t) {
    need(v.t == t, "expected " + t + " got " + v.t);
    return v;
  }
  V unit() { return {"U", zero}; }
  V merge(Z c, V a, V b) {
    typed(a, b.t);
    if (records.count(a.t)) {
      V v(a.t, zero);
      for (auto &[k, value] : a.fields)
        v.fields.emplace(k, merge(c, value, b.fields.at(k)));
      return v;
    }
    if (a.t == "T") {
      V r("T", zero);
      r.n = z3::ite(c, a.n, b.n);
      return r;
    }
    if (a.t == "L")
      return {z3::ite(c, a.z, b.z), z3::ite(c, a.n, b.n), z3::ite(c, a.m, b.m)};
    return {a.t, z3::ite(c, a.z, b.z).simplify()};
  }
  V eval(State &s, const Node &x) {
    need(++budget < 30000, "proof budget exhausted");
    auto op = x.op;
    auto &a = x.a;
    auto get = [&](int i, string t) { return typed(eval(s, a.at(i)), t); };
    if (op == "@forall" && !fns.count("forall")) {
      need(spec && a.size() == 3 && a[0].op.starts_with("$"),
           "forall(index,end,predicate) is contract-only");
      string name = a[0].op.substr(1);
      need(!s.vars.count(name) && name != "true" && name != "false" &&
               name != "result",
           "invalid quantified index");
      // Do not capture fresh primitive abstractions under the binder.
      function<void(const Node &)> pure = [&](const Node &n) {
        if (n.op.starts_with("@") || n.op.starts_with("~")) {
          static const set<string> allowed = {
              "@len", "@min", "@max", "@abs", "@satAdd", "@satMul", "@forall"};
          need(allowed.count(n.op) && !fns.count(n.op.substr(1)),
               "unsupported quantified call");
        }
        for (auto &c : n.a)
          pure(c);
      };
      pure(a[2]);
      auto end = get(1, "I").z;
      check(s.path, end >= 0, "negative quantifier bound");
      auto j = fresh(ctx.int_sort());
      State body = s;
      body.vars.emplace(name, V("I", j));
      body.fixed.insert(name);
      auto domain = j >= 0 && j < end;
      body.path = body.path && domain;
      auto property = typed(eval(body, a[2]), "B").z;
      return {"B", z3::forall(j, z3::implies(domain, property))};
    }
    if (op == "record") {
      V v(a[0].op, zero);
      for (size_t i = 1; i < a.size(); i++) {
        need(v.fields.emplace(a[i].op, eval(s, a[i].a.at(0))).second,
             "duplicate record field");
      }
      auto &schema = records.at(v.t);
      need(schema.size() == v.fields.size(), "record shape");
      for (auto &[key, type] : schema) {
        need(v.fields.count(key), "missing field " + key);
        typed(v.fields.at(key), type);
      }
      return v;
    }
    if (op == "field") {
      auto r = eval(s, a[0]);
      auto k = a[1].op;
      need(r.fields.count(k), "unknown field " + k);
      auto v = r.fields.at(k);
      return v;
    }
    if (op[0] == '#') {
      auto text = op.substr(1);
      if (text[0] == '"') {
        string v;
        for (size_t i = 1; i + 1 < text.size(); i++) {
          char c = text[i];
          if (c == '\\') {
            c = text[++i];
            if (c == 'n')
              c = '\n';
            if (c == 't')
              c = '\t';
            if (c == 'r')
              c = '\r';
          }
          v += c;
        }
        return {"S", ctx.string_val(v.data(), v.size())};
      }
      need(text.find_first_not_of("0123456789") == string::npos, "bad integer");
      Z v = ctx.int_val(text.c_str());
      safe(s, v);
      return {"I", v};
    }
    if (op[0] == '$') {
      auto n = op.substr(1);
      if (n == "true" || n == "false")
        return {"B", ctx.bool_val(n == "true")};
      need(s.vars.count(n), "unknown " + n);
      return s.vars.at(n);
    }
    if (op == "list") {
      auto z = z3::const_array(ctx.int_sort(), zero);
      auto m = zero;
      int j = 0;
      for (auto &e : a) {
        V v = typed(eval(s, e), "I");
        z = z3::store(z, ctx.int_val(j++), v.z);
        m = maxz(m, absz(v.z));
      }
      return {z, ctx.int_val(j), m};
    }
    if (op == "index") {
      auto v = eval(s, a[0]), i = get(1, "I");
      if (v.t == "T") {
        need(!spec, "abstract token in specification");
        return input(s, "S");
      }
      typed(v, "L");
      check(s.path, i.z >= 0 && i.z < v.n, "index bounds");
      auto z = z3::select(v.z, i.z);
      s.path = s.path && absz(z) <= v.m;
      return {"I", z};
    }
    if (op == "u-") {
      auto v = get(0, "I");
      return {"I", -v.z};
    }
    if (op == "u!") {
      auto v = get(0, "B");
      return {"B", !v.z};
    }
    if (op[0] == '@' || op[0] == '~') {
      string k = op.substr(1);
      bool awaited = op[0] == '~';
      need(!awaited || (fns.count(k) && !spec),
           "await requires an async function");
      vector<V> vs;
      if (k == "unwrapOr" && !fns.count(k) && a.size() == 2 &&
          a[0].op == "@parseIntOpt" && !fns.count("parseIntOpt") &&
          a[0].a.size() == 1) {
        auto u = typed(eval(s, a[0].a[0]), "S"), d = get(1, "I");
        if (u.z.is_string_value()) {
          // Z3_get_string renders escapes. Decimal parsing needs the original
          // bytes.
          unsigned size = 0;
          const char *bytes = Z3_get_lstring(ctx, u.z, &size);
          need(bytes != nullptr, "cannot decode literal");
          I n = decimal(string(bytes, size), LIMIT + 1);
          return {"I", n == LIMIT + 1 ? d.z : ctx.int_val(n)};
        }
        need(!spec, "abstract parsing in specification");
        return input(s, "I");
      }
      for (auto &e : a) {
        auto v = eval(s, e);
        vs.push_back(v);
      }
      if (fns.count(k)) {
        auto &f = fns.at(k);
        need(!f.io || (io && !spec), "io effect required");
        need(awaited == f.async, "async call requires await");
        return invoke(s, f, vs, false);
      }
      string ts;
      for (auto &v : vs)
        ts += v.t;
      if (k == "text" && ts == "S") return vs[0];
      if (k == "text" && ts == "I") {
        auto z = vs[0].z;
        return {"S", z3::ite(z<0,z3::concat(ctx.string_val("-"),(-z).itos()),z.itos())};
      }
      if (k == "flag" && ts == "B")
        return {"I", z3::ite(vs[0].z,ctx.int_val(1),zero)};
      if ((k == "satAdd" || k == "satMul") && ts == "II") {
        auto z = k == "satAdd" ? vs[0].z + vs[1].z : vs[0].z * vs[1].z;
        return {"I", z3::ite(z > limit, limit, z3::ite(z < -limit, -limit, z))};
      }
      if ((k == "ceilMulDiv" || k == "mulDiv" || k == "mulDivUp") && ts == "III") {
        auto a = vs[0].z, b = vs[1].z, d = vs[2].z;
        auto most = k == "ceilMulDiv" ? limit : counter;
        // Rounding down adds nothing. Rounding up adds d-1 first.
        auto extra = k == "mulDiv" ? zero : d - 1;
        auto q = (a * b + extra) / d;
        auto exact = z3::ite(a < 0 || b < 0 || d <= 0, ctx.int_val(-1),
                             z3::ite(q > most, most, q)).simplify();
        if (spec || exact.is_numeral())
          return {"I", exact};
        // Name the result. Its bounds go into the path and its definition
        // goes to one side, so sums of several results stay linear.
        auto name = fresh(ctx.int_sort());
        definitions.push_back(name == exact);
        s.path = s.path && name >= -1 && name <= most &&
                 (a < 0 || b < 0 || d <= 0 || name >= 0);
        if (auto range = corners(s, a.simplify(), b.simplify())) {
          // With d>=1 the rounded quotient never exceeds the product.
          auto top = maxz(range->second, zero);
          auto unit = d.simplify();
          if (unit.is_numeral() && (unit > 0).simplify().is_true())
            top = (top + unit - 1) / unit;
          s.path = s.path && name <= top.simplify();
        }
        return {"I", name};
      }
      if (k == "mul" && ts == "II") {
        auto exact = vs[0].z * vs[1].z;
        auto capped = z3::ite(exact > counter, counter,
                              z3::ite(exact < -counter, -counter, exact)).simplify();
        if (spec || capped.is_numeral())
          return {"I", capped};
        auto name = fresh(ctx.int_sort());
        definitions.push_back(name == capped);
        s.path = s.path && name >= -counter && name <= counter;
        if (auto range = corners(s, vs[0].z.simplify(), vs[1].z.simplify()))
          s.path = s.path && name >= z3::min(range->first, counter).simplify() &&
                   name <= z3::max(range->second, -counter).simplify();
        return {"I", name};
      }
      if (k == "nat" && (ts == "SI" || ts == "S")) {
        need(!spec, "abstract parsing in specification");
        auto result = input(s, "I");
        s.path = s.path &&
                 (result.z == -1 || (result.z >= 0 && result.z <= (ts == "S" ? counter : vs[1].z)));
        return result;
      }
      if (k == "order_key") {
        need(ts == "DII" || ts == "DIS", "by needs integer or text keys");
        return unit();
      }
      if (k == "len" && ts == "T")
        return {"I", vs[0].n};
      if (k == "len" && ts == "S") {
        auto n = vs[0].z.length();
        return {"I", z3::ite(n > limit, limit, n)};
      }
      if (k == "bounded" && ts == "SIII") {
        auto lo = vs[1].z, hi = vs[2].z, d = vs[3].z;
        need(!spec, "abstract parsing in specification");
        auto val = input(s, "I");
        s.path = s.path && ((val.z >= lo && val.z <= hi) || val.z == d);
        return val;
      }
      static const map<string, pair<string, string>> ext = {
          {"argc", {"", "I"}},         {"arg", {"I", "S"}},
          {"lines", {"S", "T"}},       {"exists", {"S", "B"}},
          {"arguments", {"", "S"}},    {"split", {"SS", "T"}},
          {"words", {"S", "T"}},       {"lex", {"S", "T"}},
          {"item", {"TI", "S"}},       {"trim", {"S", "S"}},
          {"slice", {"SII", "S"}},     {"contains", {"SS", "B"}},
          {"edge", {"SSS", "B"}},      {"window", {"TII", "T"}},
          {"setCount", {"DSI", "U"}},   {"indexRows", {"TII", "D"}},
          {"repeatAt", {"T", "I"}},     {"missingAt", {"TT", "I"}},
          {"advance", {"DSSSS", "B"}},  {"tallies", {"DS", "S"}},
          {"numbered", {"TI", "S"}},
          {"oneOf", {"SS", "B"}},      {"text", {"D", "S"}},
          {"startsWith", {"SS", "B"}}, {"upper", {"S", "S"}},
          {"replace", {"SSS", "S"}},   {"quote", {"S", "S"}},
          {"digits", {"S", "B"}},      {"table", {"", "D"}},
          {"put", {"DSS", "U"}},       {"lookup", {"DS", "S"}},
          {"has", {"DS", "B"}},        {"keys", {"D", "T"}},
          {"sortedKeys", {"D", "T"}},  {"collect", {"DSI", "U"}},
          {"tally", {"DS", "I"}},      {"bump", {"DSI", "U"}},
          {"columnSize", {"DS", "I"}}, {"columnRank", {"DSII", "I"}},
          {"columnMax", {"DSI", "I"}}, {"columnSum", {"DS", "I"}},
          {"column", {"DS", "L"}},     {"sortedColumn", {"DS", "L"}},
          {"append", {"DSS", "U"}},    {"built", {"DS", "S"}},
          {"order_new", {"", "D"}},     {"order_by", {"TD", "T"}},
          {"order_item", {"DI", "U"}},
          {"getInt", {"LII", "I"}},    {"and32", {"II", "I"}},
          {"xor32", {"II", "I"}},      {"mul32", {"II", "I"}},
          {"hex32", {"I", "S"}},       {"gzip", {"S", "S"}},
          {"gunzip", {"S", "S"}},      {"satMul", {"II", "I"}},
          {"satAdd", {"II", "I"}},     {"query", {"SSS", "S"}},
          {"execSQL", {"SSS", "I"}},   {"uuid", {"", "S"}},
          {"now", {"", "S"}},          {"numberList", {"TII", "L"}},
          {"csv", {"L", "S"}},         {"medianText", {"S", "S"}}};
      if (ext.count(k)) {
        auto [sig, type] = ext.at(k);
        need(ts == sig && !spec, "invalid call " + k);
        static set<string> effects = {
            "arg",     "argc",  "arguments", "lines", "exists",
            "execSQL", "query", "uuid",      "now",   "medianText"};
        need(!effects.count(k) || io, "io required for " + k);
        extraTypes[k] = type;
        if (type == "U")
          return unit();
        auto value = input(s, type);
        if (k == "repeatAt" || k == "missingAt")
          s.path = s.path && value.z>=0 && value.z<=vs[0].n;
        if (k == "tally")
          s.path = s.path && value.z >= -counter && value.z <= counter;
        if (k == "order_by")
          s.path = s.path && value.n <= vs[0].n;
        if (k == "columnSize" || k == "and32" || k == "xor32" || k == "mul32")
          s.path =
              s.path && value.z >= 0 && value.z <= ctx.int_val("4294967295");
        if (k == "argc")
          s.path = s.path && value.z >= 0 && value.z <= 10000000;
        return value;
      }
      need(!vs.empty(), "unknown call " + k);
      auto u = vs[0];
      auto z = u.z;
      if (k == "print" && vs.size() == 1 && u.t.size() == 1 && u.t != "D" &&
          u.t != "T" && u.t != "U" && io && !spec)
        return unit();
      if (k == "assert" && ts == "B") {
        check(s.path, z, "assertion");
        return unit();
      }
      if (k == "assertEq" && vs.size() == 2 && u.t == vs[1].t &&
          u.t.size() == 1 && u.t != "D" && u.t != "T" && u.t != "U" &&
          u.t != "L") {
        check(s.path, z == vs[1].z, "assertEq");
        return unit();
      }
      if (ts == "II" && (k == "min" || k == "max"))
        return {"I", k == "min" ? -maxz(-z, -vs[1].z) : maxz(z, vs[1].z)};
      if (ts == "I" && k == "abs")
        return {"I", absz(z)};
      if (ts == "I" && k == "str")
        return {"S",
                z3::ite(z < 0, z3::concat(ctx.string_val("-"), (-z).itos()),
                        z.itos())};
      if (ts == "S" && k == "numbers") {
        need(!spec, "abstract list in specification");
        auto v = input(s, "L");
        v.m = ctx.int_val(100000000);
        s.path = s.path && v.n <= 10000000;
        return v;
      }
      if (k == "fill" && ts == "II") {
        check(s.path, z >= 0 && z <= 10000000, "allocation bounds");
        return {z3::const_array(ctx.int_sort(), vs[1].z), z, absz(vs[1].z)};
      }
      if (k == "push" && ts == "LI") {
        check(s.path, u.n < ctx.int_val("4294967295"), "list size");
        return {z3::store(u.z, u.n, vs[1].z), u.n + 1,
                maxz(u.m, absz(vs[1].z))};
      }
      if (k == "concat" && ts == "LL" && !spec) {
        auto n = u.n + vs[1].n;
        check(s.path, n <= ctx.int_val("4294967295"), "list size");
        return {fresh(z.get_sort()), n, maxz(u.m, vs[1].m)};
      }
      if (ts == "SS" && k == "readTextOr" && io && !spec)
        return input(s, "S");
      if (ts == "SS" && k == "tryWriteText" && io && !spec)
        return input(s, "B");
      if (ts == "S" && k == "readBytesOrEmpty" && io && !spec) {
        auto v = input(s, "L");
        v.m = ctx.int_val(255);
        s.path = s.path && v.n <= 10000000;
        return v;
      }
      if (ts == "L") {
        if (k == "len")
          return {"I", u.n};
        if (k == "pack") {
          need(!spec, "abstract pack in specification");
          return input(s, "S");
        }
        if (k == "sum") {
          need(!spec, "abstract sum in specification");
          safe(s, u.n * u.m);
          auto v = input(s, "I");
          s.path = s.path && absz(v.z) <= u.n * u.m;
          return v;
        }
        if (k == "argmax" || k == "argmin") {
          need(!spec, "abstract extreme in specification");
          auto v = input(s, "I");
          s.path =
              s.path && z3::ite(u.n == 0, v.z == -1, v.z >= 0 && v.z < u.n);
          return v;
        }
        if (set<string>{"sortInts", "reverse", "diff", "prefix", "runs"}.count(
                k)) {
          need(!spec, "abstract operation in specification");
          auto m = k == "diff"     ? 2 * u.m
                   : k == "prefix" ? u.n * u.m
                   : k == "runs"   ? u.n
                                   : u.m;
          safe(s, m);
          auto n = k == "diff" ? maxz(zero, u.n - 1) : u.n;
          if (k == "runs") {
            n = fresh(ctx.int_sort());
            s.path = s.path && n <= u.n && n >= 0;
          }
          return {fresh(z.get_sort()), n, m};
        }
      }
      fail("unsupported call " + k + "(" + ts + ")");
    }
    auto l = eval(s, a.at(0));
    if (op == "&&" || op == "||" || op == "=>") {
      typed(l, "B");
      State q = s;
      auto cond = op == "||" ? !l.z : l.z;
      q.path = q.path && cond;
      auto r = typed(eval(q, a.at(1)), "B");
      s.path = s.path && z3::implies(cond, q.path);
      if (op == "=>")
        return {"B", z3::implies(l.z, r.z)};
      return {"B", op == "&&" ? l.z && r.z : l.z || r.z};
    }
    auto r = get(1, l.t);
    auto a0 = l.z, b = r.z;
    if ((op == "==" || op == "!=") && l.t.size() == 1 && l.t != "D" &&
        l.t != "T" && l.t != "U" && l.t != "L")
      return {"B", op == "==" ? a0 == b : a0 != b};
    if (l.t == "S" && op == "+")
      return {"S", z3::concat(a0, b)};
    typed(l, "I");
    if (op == "<" || op == "<=" || op == ">" || op == ">=")
      return {"B", op == "<"    ? a0 < b
                   : op == "<=" ? a0 <= b
                   : op == ">"  ? a0 > b
                                : a0 >= b};
    Z v = zero;
    if (op == "/" || op == "%") {
      check(s.path, b != 0, "zero divisor");
      Z q = absz(a0) / absz(b);
      q = z3::ite((a0 < 0) != (b < 0), -q, q);
      v = op == "/" ? q : a0 - b * q;
      // With a nonzero divisor, both magnitudes are bounded by the dividend.
      return {"I", v.simplify()};
    } else if (op == "+")
      v = a0 + b;
    else if (op == "-")
      v = a0 - b;
    else if (op == "*")
      v = product(s, a0, b);
    else
      fail("unknown operator");
    safe(s, v);
    return {"I", v.simplify()};
  }
  Z predicate(State &s, const Node &x, string t = "B") {
    bool old = spec;
    spec = true;
    auto v = typed(eval(s, x), t);
    spec = old;
    return v.z;
  }
  // A function collects path-qualified early exits. Loop checks use no
  // accumulator, so an exit can never bypass an induction obligation.
  using Exits = vector<pair<Z, V>>;
  void block(State &s, Node b, string ret, Exits *exits = nullptr) {
    for (size_t j = 0; j < b.a.size(); j++) {
      auto x = b.a[j];
      auto &a = x.a;
      auto op = x.op;
      where = stack.back() + " line " + to_string(x.line);
      bool last = j + 1 == b.a.size();
      need(op != "continue", "continue outside a loop");
      if (op == "return" || (last && op == "expr" && ret != "U")) {
        auto v = typed(eval(s, a[0]),
                       op == "return" ? fns.at(stack.back()).ret : ret);
        need(last, "unreachable statement");
        s.ret = v;
        return;
      }
      if (op == "expr") {
        eval(s, a[0]);
        continue;
      }
      if (op == "if") {
        auto c = typed(eval(s, a[0]), "B");
        State y = s, n = s;
        y.path = y.path && c.z;
        n.path = n.path && !c.z;
        block(y, a[1], last ? ret : "U", exits);
        block(n, a[2], last ? ret : "U", exits);
        if (y.ret && n.ret) {
          need(last, "unreachable branch");
          s.ret = merge(c.z, *y.ret, *n.ret);
        } else if (y.ret || n.ret) {
          auto &live = y.ret ? n : y;
          auto done = y.ret ? y : n;
          need(exits != nullptr, "return inside loop");
          exits->emplace_back(done.path, *done.ret);
          s.path = live.path;
          for (auto &[k, v] : s.vars)
            v = live.vars.at(k);
          continue;
        }
        s.path = y.path || n.path;
        for (auto &[k, v] : s.vars)
          v = merge(c.z, y.vars.at(k), n.vars.at(k));
        continue;
      }
      if (op == "for") {
        auto lo = typed(eval(s, a[1]), "I"), hi = typed(eval(s, a[2]), "I");
        need(a[3].a.size() == 1, "expected additive reduction");
        auto st = a[3].a[0];
        need(st.op == "+=" || st.op == "-=", "unsupported reduction");
        string name = st.a[0].op.substr(1);
        need(st.a[0].op.starts_with("$") && s.vars.count(name) &&
                 name != a[0].op,
             "bad accumulator");
        need(!s.fixed.count(name), "immutable accumulator");
        auto &acc = s.vars.at(name);
        typed(acc, "I");
        auto factor = st.a[1];
        // Avoid putting an unnecessary piecewise term into nonlinear
        // arithmetic. Only eliminate the empty-range case after a proof.
        auto extent = (hi.z - lo.z).simplify();
        auto n = maxz(zero, extent);
        if (!extent.is_numeral()) {
          z3::solver order(ctx);
          order.set("timeout", 150u);
          order.add(s.path && extent < 0);
          if (order.check() == z3::unsat)
            n = extent;
        }
        check(s.path, n <= 10000000, "range limit");
        Z amount = zero;
        if (factor.op == "$" + a[0].op) {
          check(s.path, lo.z == 0, "series lower bound");
          amount = n * (n - 1) / 2;
        } else {
          need((factor.op.starts_with("$") || factor.op.starts_with("#")) &&
                   factor.op != "$" + name,
               "stride must be invariant");
          auto v = typed(eval(s, factor), "I");
          amount = product(s, n, v.z);
        }
        safe(s, amount);
        acc.z = (st.op == "+=" ? acc.z + amount : acc.z - amount).simplify();
        safe(s, acc.z);
        continue;
      }
      if (op == "each") {
        need(!spec, "iteration in contract");
        auto seq = eval(s, a[2]);
        need(seq.t == "L" || seq.t == "T", "expected a sequence");
        auto i = a[0].op, x = a[1].op;
        need(i != x && !s.vars.count(i) && !s.vars.count(x) && i != "true" &&
                 i != "false" && x != "true" && x != "false",
             "loop variable collision");
        s.vars.emplace(i, V("I", zero));
        s.fixed.insert(i);
        auto inv = [&](State &q, bool assume) {
          for (auto &clause : a[3].a) {
            auto z = predicate(q, clause);
            if (!assume)
              check(q.path, z, "iteration invariant");
            q.path = q.path && z;
          }
        };
        inv(s, false);
        set<string> changes, nonSaturating;
        function<void(const Node &)> visit = [&](const Node &st) {
          if (st.op == "=" || st.op == "+=" || st.op == "-=") {
            auto &d = st.a[0].op == "index" ? st.a[0].a[0] : st.a[0];
            if (st.op != "=" ||
                (st.a[1].op != "@satAdd" && st.a[1].op != "@satMul"))
              nonSaturating.insert(d.op.substr(1));
            if (s.vars.count(d.op.substr(1)))
              changes.insert(d.op.substr(1));
          }
          for (auto &child : st.a)
            visit(child);
        };
        visit(a[4]);
        int sourceLine = b.a[j].line;
        vector<Bound> bounds;
        // Houdini inference for unannotated scans. Initial values are
        // immutable Z3 expressions in the pre-loop environment.
        if (a[3].a.empty()) {
          set<int> caps = {0};
          function<void(const Node &)> constants = [&](const Node &n) {
            if (n.op.starts_with("#") && n.op.size() > 1 && n.op.size() < 11 &&
                n.op.find_first_not_of("0123456789", 1) == string::npos)
              caps.insert(stoi(n.op.substr(1)));
            for (auto &child : n.a)
              constants(child);
          };
          constants(a[4]);
          for (auto &key : changes) {
            auto &val = s.vars.at(key);
            if (val.t != "I" || !nonSaturating.count(key))
              continue;
            auto z = val.z.simplify();
            set<int> slopes{0,1,2,1000,100000,100000000,200000000,500000000};
            // Candidate growth rates come from increments and parser limits
            // in this loop. They must survive the same inductive step.
            if (caps.size() <= 16 && changes.size() <= 12)
              for (int cap : caps) {
                slopes.insert(cap);
                slopes.insert(-cap);
              }
            for (int slope : slopes)
              for (bool upper : {false, true})
                bounds.push_back({key, z, slope, upper});
            if (z.is_numeral() && caps.size() <= 16)
              for (int cap : caps) {
                if ((z < cap).simplify().is_true())
                  bounds.push_back({key, ctx.int_val(cap), 0, true});
                if ((z > cap).simplify().is_true())
                  bounds.push_back({key, ctx.int_val(cap), 0, false});
              }
          }
        }
        need(bounds.size() <= 1024,
             "inference budget exhausted, supply invariants");
        Z base = ctx.bool_val(true);
        for (auto &b : bounds)
          base = base && b.holds(s, zero);
        if (!bounds.empty())
          check(s.path, base, "inferred initial bounds");
        for (auto &key : changes) {
          auto &val = s.vars.at(key);
          val = input(s, val.t);
        }
        auto j = fresh(ctx.int_sort());
        for (;;) {
          State step = s;
          step.path = step.path && j >= 0 && j < seq.n;
          step.vars.at(i).z = j;
          inv(step, true);
          for (auto &b : bounds)
            step.path = step.path && b.holds(step, j);
          auto item = input(step, seq.t == "L" ? "I" : "S");
          if (seq.t == "L")
            step.path = step.path && absz(item.z) <= seq.m &&
                        item.z == z3::select(seq.z, j);
          step.vars.emplace(x, item);
          step.fixed.insert(x);
          size_t checkpoint = inferred.size();
          size_t defined = definitions.size();
          block(step, a[4], "U");
          need(!step.ret, "return inside iteration");
          step.vars.at(i).z = j + 1;
          inv(step, false);
          if (bounds.empty())
            break;
          // Eliminate non-inductive candidates. Rerun the complete body
          // after any weakening, including all safety and assertion checks.
          auto previous = bounds.size();
          z3::solver solver(ctx);
          solver.set("timeout", 2000u);
          solver.add(step.path);
          for (auto &definition : definitions)
            solver.add(definition);
          while (!bounds.empty()) {
            Z preserve = ctx.bool_val(true);
            for (auto &b : bounds)
              preserve = preserve && b.holds(step, j + 1);
            solver.push();
            solver.add(!preserve);
            count++;
            auto status = solver.check();
            if (status == z3::unsat) {
              solver.pop();
              break;
            }
            need(status == z3::sat,
                 "E_UNPROVED inconclusive inferred invariant");
            auto model = solver.get_model();
            auto size = bounds.size();
            erase_if(bounds, [&](auto &b) {
              return model.eval(b.holds(step, j + 1), true).is_false();
            });
            need(size > bounds.size(), "E_UNPROVED cannot refine bounds");
            solver.pop();
          }
          if (bounds.size() == previous)
            break;
          inferred.resize(checkpoint);
          definitions.erase(definitions.begin() + defined, definitions.end());
        }
        s.vars.at(i).z = seq.n;
        inv(s, true);
        for (auto &b : bounds) {
          s.path = s.path && b.holds(s, seq.n);
          // Only display the tightest slope for each intercept.
          if (any_of(bounds.begin(), bounds.end(), [&](auto &other) {
                return other.key == b.key && other.upper == b.upper &&
                       other.slope < b.slope && z3::eq(other.base, b.base);
              }))
            continue;
          inferred.push_back(stack.back() + " line " + to_string(sourceLine) +
                             " " + b.key + (b.upper ? " <= " : " >= ") +
                             b.base.to_string() + (b.upper == (b.slope>=0) ? " + " : " - ") +
                             to_string(abs(b.slope)) + "*" + i);
        }
        s.vars.erase(i);
        s.fixed.erase(i);
        continue;
      }
      if (op == "while") {
        need(!spec, "loop abstraction unavailable in contracts");
        auto invariants = [&](State &q, bool assume) {
          for (auto &e : a[1].a) {
            auto z = predicate(q, e);
            if (!assume)
              check(q.path, z, "invariant");
            q.path = q.path && z;
          }
        };
        invariants(s, false);
        function<void(const Node &)> havoc = [&](const Node &x) {
          if (x.op == "=" || x.op == "+=" || x.op == "-=") {
            auto dst = x.a[0];
            if (dst.op == "index")
              dst = dst.a[0];
            auto k = dst.op.substr(1);
            if (s.vars.count(k)) {
              auto &v = s.vars.at(k);
              v = input(s, v.t);
            }
          }
          for (auto &child : x.a)
            havoc(child);
        };
        havoc(a[3]);
        invariants(s, true);
        auto cond = typed(eval(s, a[0]), "B");
        State body = s;
        body.path = body.path && cond.z;
        auto rank = predicate(body, a[2], "I");
        check(body.path, rank >= 0, "negative measure");
        block(body, a[3], "U");
        need(!body.ret, "loop return");
        invariants(body, false);
        auto after = predicate(body, a[2], "I");
        check(body.path, after < rank, "nondecreasing measure");
        s.path = s.path && !cond.z;
        continue;
      }
      auto lhs = a[0];
      auto v = eval(s, a[1]);
      if (a.size() > 2 && !a[2].op.empty())
        typed(v, a[2].op);
      if (op != ":=") {
        auto name = lhs.op == "index" ? lhs.a[0].op : lhs.op;
        need(s.vars.count(name.substr(1)), "undeclared " + name.substr(1) +
             ", declare mutable locals with := or constants with let");
        need(!s.fixed.count(name.substr(1)), "immutable binding " +
             name.substr(1) + ", use := at declaration for reassignment");
      }
      if (a.size() > 3 && a[3].op == "let")
        s.fixed.insert(lhs.op.substr(1));
      need(v.t != "U", "unit binding");
      if (lhs.op == "index") {
        need(op == "=" && lhs.a[0].op.starts_with("$"), "invalid update");
        auto &u = s.vars.at(lhs.a[0].op.substr(1));
        typed(u, "L");
        typed(v, "I");
        auto idx = typed(eval(s, lhs.a[1]), "I");
        check(s.path, idx.z >= 0 && idx.z < u.n, "write bounds");
        u.z = z3::store(u.z, idx.z, v.z);
        u.m = maxz(u.m, absz(v.z));
        continue;
      }
      need(lhs.op.starts_with("$"), "bad binding");
      auto k = lhs.op.substr(1);
      need(k != "true" && k != "false" &&
               (k != "result" || fns.at(stack.back()).post.empty()),
           "reserved name");
      if (op == ":=") {
        need(!s.vars.count(k), "shadowing " + k);
        s.vars.emplace(k, v);
      } else {
        auto &u = s.vars.at(k);
        typed(v, u.t);
        if (op == "=") {
          u = v;
        } else {
          typed(u, "I");
          u.z = op == "+=" ? u.z + v.z : u.z - v.z;
          safe(s, u.z);
        }
      }
    }
  }

  V invoke(State &parent, Fn &f, vector<V> args, bool root) {
    need(stack.size() < 64 && args.size() == f.params.size(),
         "arity or depth " + f.name);
    State q{{}, parent.path, {}, {}};
    for (size_t i = 0; i < args.size(); i++) {
      auto [name, t] = f.params[i];
      need(name != "result" && name != "true" && name != "false" &&
               !q.vars.count(name),
           "invalid parameter");
      q.vars.emplace(name, typed(args[i], t));
      q.fixed.insert(name);
    }
    auto old = where;
    auto previous = io;
    io = f.io;
    bool recursive = find(stack.begin(), stack.end(), f.name) != stack.end();
    need(!recursive ||
             (!spec && stack.back() == f.name && measures.count(f.name) &&
              (f.ret == "I" || records.count(f.ret)) && !f.post.empty()),
         "recursion needs an integer or record result, postcondition and "
         "decreasing "
         "measure");
    stack.push_back(f.name);
    for (auto &e : f.pre) {
      auto z = predicate(q, e);
      if (!root)
        check(q.path, z, "precondition " + f.name);
      q.path = q.path && z;
    }
    if (root && !f.pre.empty()) {
      z3::solver sol(ctx);
      sol.set("timeout", 2000u);
      sol.add(q.path);
      need(sol.check() == z3::sat, "uninhabited precondition");
    }
    auto original = q.vars;
    if (!f.rank.op.empty()) {
      auto z = predicate(q, f.rank, "I");
      check(q.path, z >= 0, "negative recursion measure");
      if (recursive)
        check(q.path, z < measures.at(f.name), "recursive call must decrease");
      else
        measures.emplace(f.name, z);
    }
    V v = unit();
    if (recursive)
      v = input(q, f.ret);
    else {
      Exits exits;
      block(q, f.body, f.ret, &exits);
      need(q.ret || f.ret == "U", "missing result " + f.name);
      if (q.ret)
        v = typed(*q.ret, f.ret);
      for (auto &[path, returned] : exits) {
        auto r = typed(returned, f.ret);
        if (f.ret != "U")
          v = merge(path, r, v);
        q.path = q.path || path;
      }
    }
    q.vars = original;
    q.vars.emplace("result", v);
    for (auto &e : f.post) {
      auto z = predicate(q, e);
      if (!recursive)
        check(q.path, z, "postcondition " + f.name);
      q.path = q.path && z;
    }
    if (!recursive)
      measures.erase(f.name);
    parent.path = q.path;
    io = previous;
    stack.pop_back();
    where = old;

    return v;
  }
  map<string, string> extraTypes;
  void certify(bool test) {
    for (auto &[k, f] : fns) {
      where = k;
      budget = 0;
      definitions.clear();
      State s{{}, ctx.bool_val(true), {}, {}};
      vector<V> args;
      for (auto &[n, t] : f.params)
        args.push_back(input(s, t));
      invoke(s, f, args, true);
    }
    if (test)
      return;
    if (fns.count("main")) {
      auto &f = fns.at("main");
      need(f.pre.empty() && f.params.empty(), "unconditional main required");
    } else if (fns.count("http")) {
      auto &f = fns.at("http");
      need(f.pre.empty() && f.params.size() == 3 && f.ret == "S" && f.io,
           "http signature");
      for (auto &p : f.params)
        need(p.second == "S", "http params");
    } else if (fns.count("solve")) {
      auto &f = fns.at("solve");
      need(f.pre.empty() && f.params.size() == 1 && f.params[0].second == "S" &&
               f.ret == "S",
           "unconditional solve required");
    }
  }
};
