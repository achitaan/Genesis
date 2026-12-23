#pragma once
#include <bits/stdc++.h>
using namespace std;
namespace fs = std::filesystem;
[[noreturn]] void fail(string why) { throw runtime_error(why); }
void need(bool ok, string msg) {
  if (!ok)
    fail(msg);
}
struct Node {
  string op;
  vector<Node> a;
  int line;
  Node(string op = "", vector<Node> a = {}, int line = 0)
      : op(op), a(a), line(line) {}
};
struct Fn {
  string name, ret = "U", test;
  bool io = false, async = false, inferDomain = false;
  vector<pair<string, string>> params;
  vector<Node> pre, post;
  Node body, rank;
};
set<string> recordNames;
struct Parser {
  string src, t;
  size_t i = 0;
  int line = 1;
  Parser(string src) : src(src) { next(); }
  void next() {
    for (;;) {
      while (i < src.size() && isspace((unsigned char)src[i]))
        line += src[i++] == '\n';
      if (src.substr(i, 2) != "//")
        break;
      while (i < src.size() && src[i] != '\n')
        i++;
    }
    if (i >= src.size()) {
      t = "";
      return;
    }
    auto b = i;
    char c = src[i++];
    if (c == '"') {
      while (i < src.size() && src[i] != '"') {
        if (src[i] == '\\') {
          i++;
          need(i < src.size() && string("nrt\"\\").find(src[i]) != string::npos,
               "bad escape");
        }
        need(src[i] >= 32, "invalid string");
        i++;
      }
      need(i < src.size(), "unfinished string");
      i++;
    } else if (isalnum((unsigned char)c) || c == '_') {
      while (i < src.size() &&
             (isalnum((unsigned char)src[i]) || src[i] == '_'))
        i++;
    } else {
      static set<string> ops = {":=", "<<", "+=", "-=", "==", "!=", "<=",
                                ">=", "&&", "||", "=>", "..", "->"};
      if (ops.count(src.substr(b, 2)))
        i++;
    }
    t = src.substr(b, i - b);
  }
  bool eat(string s) {
    if (t != s)
      return false;
    next();
    return true;
  }
  void want(string s) { need(eat(s), "expected " + s + ", found " + t); }
  string take() {
    auto r = t;
    need(!r.empty(), "unexpected EOF");
    next();
    return r;
  }
  string id() {
    auto r = take();
    need(isalpha((unsigned char)r[0]) || r[0] == '_', "expected name");
    return r;
  }
  string type() {
    if (eat("[")) {
      want("I");
      want("]");
      return "L";
    }
    auto r = id();
    if (recordNames.count(r))
      return "Rec_" + r;
    if (r == "List") {
      want("<");
      want("Int");
      want(">");
      return "L";
    }
    static map<string, string> names = {
        {"Int", "I"}, {"Bool", "B"}, {"Unit", "U"}, {"Str", "S"}};
    if (names.count(r))
      r = names.at(r);
    need(r.size() == 1 && string("IBSULTD").find(r) != string::npos,
         "unknown type");
    return r;
  }
  vector<Node> args(string close) {
    vector<Node> v;
    if (!eat(close)) {
      do {
        v.push_back(expr());
      } while (eat(","));
      want(close);
    }
    return v;
  }
  Node expr(int p = 0) {
    int l = line;
    Node n;
    if (t == "?" || t == "$") {
      auto op = take();
      auto name = id();
      want("[");
      auto key = expr();
      want("]");
      n = {op == "?" ? "@tally" : "@lookup", {Node("$" + name), key}, l};
    } else if (eat("await")) {
      auto name = id();
      want("(");
      n = {"~" + name, args(")"), l};
    } else if (eat("(")) {
      n = expr();
      want(")");
    } else if (eat("["))
      n = {"list", args("]"), l};
    else if (eat("not"))
      // Python precedence: not a==b negates the comparison.
      n = {"u!", {expr(4)}, l};
    else if (t == "-" || t == "!") {
      auto op = take();
      n = {"u" + op, {expr(7)}, l};
    } else if (t[0] == '"' || isdigit(t[0]))
      n = {"#" + take(), {}, l};
    else {
      auto s = id();
      if (eat("("))
        n = {"@" + s, args(")"), l};
      else if (recordNames.count(s) && eat("{")) {
        n = {"record", {Node("Rec_" + s)}, l};
        while (!eat("}")) {
          auto field = id();
          want(":");
          n.a.emplace_back(field, vector<Node>{expr()}, l);
          if (!eat(",")) {
            want("}");
            break;
          }
        }
      } else
        n = {"$" + s, {}, l};
    }
    static map<string, int> prec = {{"=>", 1}, {"||", 2}, {"&&", 3}, {"==", 4},
                                    {"!=", 4}, {"<", 4},  {">", 4},  {"<=", 4},
                                    {">=", 4}, {"+", 5},  {"-", 5},  {"*", 6},
                                    {"/", 6},  {"%", 6},  {"or", 2},
                                    {"and", 3}, {"in", 4}, {"not", 4}};
    static const set<string> ordered = {"<", "<=", ">", ">="};
    // The right operand of a comparison just parsed here. Parentheses reset it.
    optional<Node> middle;
    while (true) {
      if (eat("[")) {
        n = {"index", {n, expr()}, l};
        want("]");
        continue;
      }
      if (eat(".")) {
        n = {"field", {n, Node(id())}, l};
        continue;
      }
      if (!prec.count(t) || prec.at(t) < p)
        break;
      auto op = take();
      if (op == "not") need(t == "in", "expected in after not");
      if (op == "in" || (op == "not" && eat("in"))) {
        auto where = expr(5);
        // A literal lists the allowed words. A name refers to a table.
        Node hit;
        if (where.op.starts_with("#\""))
          hit = Node("@oneOf", {n, where}, l);
        else {
          need(where.op.starts_with("$"),
               "in needs a literal word list or a table name");
          hit = Node("@has", {where, n}, l);
        }
        n = op == "in" ? hit : Node("u!", {hit}, l);
        middle.reset();
        continue;
      }
      if (op == "and") op = "&&";
      if (op == "or") op = "||";
      auto right = expr(prec.at(op) + (op != "=>"));
      if (ordered.count(op) && middle) {
        // a<b<c repeats b, so b must be free of effects and cheap.
        need(middle->op.starts_with("$") || middle->op.starts_with("#") ||
                 (middle->op == "@len" && middle->a.size() == 1 &&
                  middle->a[0].op.starts_with("$")),
             "chained comparison needs a name, number or len(name) in the middle");
        n = {"&&", {n, Node(op, {*middle, right}, l)}, l};
      } else
        n = {op, {n, right}, l};
      if (ordered.count(op)) middle = right;
      else middle.reset();
    }
    return n;
  }
  Node conditional(int l) {
    auto cond = expr();
    auto yes = block();
    Node no("block");
    if (eat("elif"))
      no.a.push_back(conditional(line));
    else if (eat("else")) {
      if (eat("if"))
        no.a.push_back(conditional(line));
      else
        no = block();
    }
    return {"if", {cond, yes, no}, l};
  }
  // One name per whitespace field. name:lo..hi parses a natural number and
  // binds -1 when the field is missing, malformed or outside the range.
  struct Field { string name, lo, hi; };
  vector<Field> fields() {
    vector<Field> out;
    do {
      Field f{id(), "", ""};
      if (eat(":")) {
        auto bound = [&] {
          auto d = take();
          need(d.size() < 17 && d.find_first_not_of("0123456789") == string::npos &&
                   stoull(d) <= 9007199254740991ULL,
               "field range needs integer literals");
          return d;
        };
        f.lo = bound();
        want("..");
        f.hi = bound();
        need(stoull(f.lo) <= stoull(f.hi), "empty field range");
      }
      out.push_back(f);
    } while (eat(","));
    want("]");
    return out;
  }
  // Blank rows are skipped before the names are bound.
  static void bindFields(Node &body, const vector<Field> &names, string row, int l) {
    vector<Node> code;
    for (size_t k = 0; k < names.size(); ++k) {
      auto &f = names[k];
      Node cell("index", {Node("$" + row), Node("#" + to_string(k))}, l);
      Node name("$" + f.name);
      if (!f.hi.empty()) cell = Node("@nat", {cell, Node("#" + f.hi)}, l);
      code.push_back(Node(":=", {name, cell, Node(""), Node("var")}, l));
      if (!f.hi.empty() && stoull(f.lo) > 0)
        code.push_back(Node("if", {Node("<", {name, Node("#" + f.lo)}, l),
          Node("block", {Node("=", {name, Node("u-", {Node("#1")}, l)}, l)}, l),
          Node("block")}, l));
    }
    body.a.insert(body.a.begin(), code.begin(), code.end());
    Node present(">", {Node("@len", {Node("$" + row)}, l), Node("#0")}, l);
    body = Node("block", {Node("if", {present, body, Node("block")}, l)}, l);
  }
  static bool skips(const Node &n) {
    return n.op == "continue" || any_of(n.a.begin(), n.a.end(), skips);
  }
  static size_t weight(const Node &n) {
    size_t total = 1;
    for (auto &x : n.a) total += weight(x);
    return total;
  }
  // Move the statements after a skipping branch into the paths that do not
  // skip. Nested loops have already removed their own continue statements.
  static void lowerContinue(Node &b, size_t &room) {
    for (size_t at = 0; at < b.a.size(); ++at) {
      auto &st = b.a[at];
      if (st.op == "continue") {
        need(at + 1 == b.a.size(), "unreachable statement after continue");
        b.a.pop_back();
        return;
      }
      if (st.op != "if" || !skips(st)) continue;
      vector<Node> rest(b.a.begin() + at + 1, b.a.end());
      b.a.erase(b.a.begin() + at + 1, b.a.end());
      for (auto side : {1, 2}) {
        auto &path = b.a[at].a[side];
        if (path.a.empty() || path.a.back().op != "continue") {
          for (auto &x : rest) {
            auto size = weight(x);
            need(size <= room, "too many paths around continue");
            room -= size;
          }
          path.a.insert(path.a.end(), rest.begin(), rest.end());
        }
        lowerContinue(path, room);
      }
      return;
    }
  }
  Node loopBody() {
    auto b = block();
    size_t room = 20000;
    if (skips(b)) lowerContinue(b, room);
    return b;
  }
  Node block() {
    want("{");
    Node b("block", {}, line);
    while (!eat("}")) {
      if (eat(";"))
        continue;
      int l = line;
      Node n;
      // A question mark followed by a comma-separated name list declares
      // counter tables. A bracket always starts a counter access instead.
      bool counterList=false;
      if (t=="?") {
        auto pos=i;
        auto oldLine=line;
        next();
        id();
        counterList = t==",";
        i=pos;
        line=oldLine;
        t="?";
      }
      if (eat("#") || (counterList && eat("?"))) {
        do {
          auto name = id();
          b.a.push_back({":=",
                         {Node("$" + name), Node("@table", {}, l), Node("D"),
                          Node("let")},
                         l});
        } while (eat(","));
        continue;
      }
      if (t == "let" || t == "var") {
        auto decl = take(), name = id();
        string declared;
        if (eat(":"))
          declared = type();
        want("=");
        n = {":=", {Node("$" + name), expr(), Node(declared), Node(decl)}, l};
      } else if (eat("if")) {
        n = conditional(l);
      } else if (eat("while")) {
        auto c = expr();
        Node inv("inv");
        while (eat("invariant"))
          inv.a.push_back(expr());
        need(!inv.a.empty(), "missing invariant");
        want("decreases");
        auto r = expr();
        n = {"while", {c, inv, r, loopBody()}, l};
      } else if (eat("for")) {
        vector<Field> names;
        string v;
        if (eat("[")) names = fields();
        else v = id();
        bool implicit = t == "in";
        if (implicit || eat(",")) {
          auto value = v;
          if (!implicit) {
            if (eat("[")) names = fields();
            else value = id();
          }
          if (!names.empty()) value = ":fields" + to_string(i);
          if (implicit)
            v = ":index" + to_string(i);
          want("in");
          auto seq = expr();
          vector<Node> keys;
          if (eat("by")) do keys.push_back(expr()); while (eat(","));
          Node inv("inv");
          while (eat("invariant"))
            inv.a.push_back(expr());
          auto body = loopBody();
          bool table = seq.op == "@rows";
          need(names.empty() || table, "field names need rows(...)");
          need(!table || seq.a.size() == 1 || seq.a.size() == 2,
               "rows needs text and an optional number of lines to skip");
          auto tag = to_string(i);
          auto raw = table ? ":row" + tag : value;
          // rows is a binding form. The hidden line name cannot be spelled
          // by user code. Its index still counts blank lines.
          auto bind = [&](Node code) {
            if (!names.empty()) bindFields(code, names, value, l);
            if (table)
              code.a.insert(code.a.begin(), Node(":=", {Node("$" + value),
                Node("@words", {Node("$" + raw)}, l), Node("T"), Node("let")}, l));
            return code;
          };
          if (table) {
            auto lines = Node("@split", {seq.a[0], Node("#\"\\n\"")}, l);
            // rows(s,k) drops the first k lines.
            seq = seq.a.size() == 1 ? lines
                : Node("@window", {lines, seq.a[1], Node("#4294967295")}, l);
          }
          if (!keys.empty()) {
            // Evaluate every key first, then visit a stable permutation.
            // Rows skipped by the field form are left out.
            Node all("$:all" + tag), order("$:order" + tag);
            string at = ":at" + tag;
            Node code("block", {Node("expr", {Node("@order_item",
              {order, Node("$" + at)}, l)}, l)}, l);
            for (size_t k = 0; k < keys.size(); ++k)
              code.a.push_back(Node("expr", {Node("@order_key",
                {order, Node("#" + to_string(k)), keys[k]}, l)}, l));
            b.a.push_back(Node(":=", {all, seq, Node("T"), Node("let")}, l));
            b.a.push_back(Node(":=", {order, Node("@order_new", {}, l),
                                      Node("D"), Node("let")}, l));
            b.a.push_back({"each", {Node(at), Node(raw), all, Node("inv"),
                                    bind(code)}, l});
            seq = Node("@order_by", {all, order}, l);
          }
          b.a.push_back({"each", {Node(v), Node(raw), seq, inv, bind(body)}, l});
          continue;
        }
        want(":");
        auto a = expr();
        want("..");
        auto z = expr();
        n = {"for", {Node(v), a, z, block()}, l};
      } else if (eat("continue"))
        n = {"continue", {}, l};
      else if (eat("return"))
        n = {"return", {expr()}, l};
      else {
        auto first = t;
        auto x = expr();
        if (eat("<<")) {
          n = {"expr", {Node("@append", {x, Node("#\"\""), expr()}, l)}, l};
        } else if ((first == "?" && x.op == "@tally" && (t == "+=" || t == "-=" || t == "=")) ||
            (first == "$" && x.op == "@lookup" && (t == "=" || t == "+="))) {
          auto update = take();
          auto current = x;
          x.op = first == "?" ? (update=="=" ? "@setCount" : "@bump") : "@put";
          x.a.push_back(expr());
          if (first == "$" && update == "+=")
            x.a.back() = Node("+", {current, x.a.back()}, l);
          if (update == "-=") x.a.back() = Node("u-", {x.a.back()}, l);
          n = {"expr", {x}, l};
        } else if (t == ":=" || t == "=" || t == "+=" || t == "-=") {
          auto op = take();
          n = {op, {x, expr()}, l};
        } else
          n = {"expr", {x}, l};
      }
      b.a.push_back(n);
    }
    return b;
  }
  Fn function() {
    Fn f;
    if (eat("test")) {
      need(t[0] == '"', "test name");
      f.test = take();
      f.body = block();
      f.io = true;
      return f;
    }
    f.async = eat("async");
    bool compact = eat("@");
    if (!compact)
      want("fn");
    // @[total,peak] { total+=x; peak=max(peak,x) }
    // Expand to the ordinary checked language before verification.
    if (compact && eat("[")) {
      int l = line;
      f.name = "solve";
      f.params = {{"s", "S"}};
      f.ret = "S";
      f.body = Node("block");
      Node fields("list");
      do {
        auto key = Node("$" + id());
        auto init = eat("=") ? expr() : Node("#0");
        f.body.a.emplace_back(":=", vector<Node>{key, init}, l);
        fields.a.push_back(key);
      } while (eat(","));
      want("]");
      if (eat("rows")) {
        want("(");
        auto sep = expr();
        want(")");
        need(sep.op.starts_with("#\""), "rows needs a literal separator");
        auto body = block();
        // Fixed names are reserved in this form. The normal checker rejects
        // shadowing. Blank physical lines are skipped, i remains zero-based.
        std::function<void(Node &)> expand = [&](Node &n) {
          for (auto &child : n.a)
            expand(child);
          if (n.op == "@cell" || n.op == "@num") {
            bool number = n.op == "@num";
            need(n.a.size() == (number ? 2u : 1u), "bad field access");
            Node text("@trim", {Node("@item", {Node("$cols"), n.a[0]})},
                      n.line);
            n = number ? Node("@nat", {text, n.a[1]}, n.line) : text;
          }
        };
        expand(body);
        body.a.insert(body.a.begin(),
                      Node(":=",
                           {Node("$cols"), Node("@split", {Node("$row"), sep}),
                            Node(""), Node("let")},
                           l));
        Node present("!=", {Node("@trim", {Node("$row")}), Node("#\"\"")});
        Node run("if", {present, body, Node("block")}, l);
        Node lines("@split", {Node("$s"), Node("#\"\\n\"")});
        f.body.a.emplace_back("each",
                              vector<Node>{Node("i"), Node("row"), lines,
                                           Node("inv"), Node("block", {run})},
                              l);
      } else {
        auto body = block();
        f.body.a.push_back({"each",
                            {Node("i"), Node("x"),
                             Node("@numbers", {Node("$s")}), Node("inv"), body},
                            l});
      }
      if (eat("->"))
        fields = expr();
      f.body.a.push_back({"expr", {Node("@pack", {fields})}, l});
      return f;
    }
    if (compact && (t == "{" || t == "=")) {
      f.name = "solve";
      f.params = {{"s", "S"}};
      f.ret = "S";
    } else {
      f.name = id();
      if (eat("(")) {
        if (!eat(")")) {
          do {
            auto v = id();
            if (compact && t != ":") {
              f.inferDomain = true;
              f.params.emplace_back(v, "I");
            } else {
              want(":");
              f.params.emplace_back(v, type());
            }
          } while (eat(","));
          want(")");
        }
      }
      if (eat("->") ||
          (compact &&
           (set<string>{"I", "S", "B", "U", "T", "D", "["}.count(t) ||
            recordNames.count(t))))
        f.ret = type();
      else if (f.inferDomain) f.ret = "I";
      if (eat("!")) {
        want("io");
        f.io = true;
      } else if (eat("effects")) {
        want("(");
        want("io");
        want(")");
        f.io = true;
      }
      while (eat("requires"))
        f.pre.push_back(expr());
      while (eat("ensures"))
        f.post.push_back(expr());
      if (eat("decreases"))
        f.rank = expr();
    }
    if (eat("="))
      f.body = {"block", {Node("expr", {expr()}, line)}, line};
    else
      f.body = block();
    return f;
  }
};
