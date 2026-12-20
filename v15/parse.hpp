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
                                    {"/", 6},  {"%", 6}};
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
      n = {op, {n, expr(prec.at(op) + (op != "=>"))}, l};
    }
    return n;
  }
  Node conditional(int l) {
    auto cond = expr();
    auto yes = block();
    Node no("block");
    if (eat("else")) {
      if (eat("if"))
        no.a.push_back(conditional(line));
      else
        no = block();
    }
    return {"if", {cond, yes, no}, l};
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
        n = {"while", {c, inv, r, block()}, l};
      } else if (eat("for")) {
        auto v = id();
        bool implicit = t == "in";
        if (implicit || eat(",")) {
          auto value = implicit ? v : id();
          if (implicit)
            v = ":index" + to_string(i);
          want("in");
          auto seq = expr();
          Node inv("inv");
          while (eat("invariant"))
            inv.a.push_back(expr());
          auto body = block();
          // rows is a binding form. The hidden line name cannot be spelled
          // by user code. Its index still counts blank lines.
          if (seq.op == "@rows" && seq.a.size() == 1) {
            auto raw = ":row" + to_string(i);
            seq = Node("@split", {seq.a[0], Node("#\"\\n\"")}, l);
            body.a.insert(body.a.begin(), Node(":=", {Node("$" + value),
              Node("@words", {Node("$" + raw)}, l), Node("T"), Node("let")}, l));
            value = raw;
          }
          b.a.push_back({"each", {Node(v), Node(value), seq, inv, body}, l});
          continue;
        }
        want(":");
        auto a = expr();
        want("..");
        auto z = expr();
        n = {"for", {Node(v), a, z, block()}, l};
      } else if (eat("return"))
        n = {"return", {expr()}, l};
      else {
        auto first = t;
        auto x = expr();
        if (eat("<<")) {
          n = {"expr", {Node("@append", {x, Node("#\"\""), expr()}, l)}, l};
        } else if ((first == "?" && x.op == "@tally" && (t == "+=" || t == "=")) ||
            (first == "$" && x.op == "@lookup" && t == "=")) {
          auto update = take();
          x.op = first == "?" ? (update=="=" ? "@setCount" : "@bump") : "@put";
          x.a.push_back(expr());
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
