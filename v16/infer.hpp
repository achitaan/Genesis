#pragma once
#include "parse.hpp"

// Resolve local declarations before loop analysis. Sibling branches and loop
// bodies get separate copies. An assignment can never rebind a fixed name.
// A bare empty literal has no element type. Use a later assignment of
// a known token sequence as context, ignoring nested explicit declarations.
inline bool expectsTokens(const Node &scope, const string &name,
                          const map<string,Fn> &functions) {
  for (auto &st : scope.a) {
    if (st.op==":=" && st.a[0].op==name) return false;
    if (st.op=="=" && st.a[0].op==name) {
      auto &rhs=st.a[1].op;
      static const set<string> tokenOps = {"@words","@window","@split","@keys",
                                          "@sortedKeys","@lines","@lex"};
      if (tokenOps.contains(rhs) && !functions.count(rhs.substr(1))) return true;
    }
    for (auto &child : st.a)
      if (child.op=="block" && expectsTokens(child,name,functions)) return true;
  }
  return false;
}
inline void resolveLocals(Node &block, set<string> names, const map<string,Fn> &functions) {
  for (auto &st : block.a) {
    auto &a = st.a;
    if (st.op == "=" && a[0].op.starts_with("$") &&
        !names.contains(a[0].op.substr(1))) {
      if (a[1].op=="list" && a[1].a.empty() && !functions.count("words") &&
          expectsTokens(block,a[0].op,functions))
        a[1]=Node("@words",{Node("#\"\"")},st.line);
      st.op = ":=";
    }
    if (st.op == ":=") names.insert(a[0].op.substr(1));
    if (st.op == "if") {
      resolveLocals(a[1], names,functions);
      resolveLocals(a[2], names,functions);
    } else if (st.op == "each") {
      auto local = names;
      local.insert(a[0].op);
      local.insert(a[1].op);
      resolveLocals(a[4], local,functions);
    } else if (st.op == "while" || st.op == "for") {
      auto local = names;
      if (st.op == "for") local.insert(a[0].op);
      resolveLocals(a[3], local,functions);
    }
  }
}

// emit is syntactic sugar for a private append-only output table. Its
// arguments are evaluated once, left to right, before writing the line.
inline bool expandLines(Node &block) {
  bool found = false;
  for (auto &st : block.a) {
    auto &a = st.a;
    if (st.op == "expr" && a[0].op == "@emit") {
      int line = st.line;
      Node result;
      for (auto &x : a[0].a) {
        Node field("@text", {move(x)}, line);
        if (result.op.empty()) result = move(field);
        else result = Node("+", {Node("+", {move(result), Node("#\" \"")}, line),
                                 move(field)}, line);
      }
      Node eol("#\"\\n\"");
      if (result.op.empty()) result = eol;
      else result = Node("+", {move(result), eol}, line);
      a[0] = Node("@append", {Node("$:output"), Node("#\"\""), move(result)}, line);
      found = true;
    } else if (st.op == "if") {
      found |= expandLines(a[1]);
      found |= expandLines(a[2]);
    } else if (st.op == "each" || st.op == "while" || st.op == "for")
      found |= expandLines(a.back());
  }
  return found;
}

// Conservative magnitude for a compact, integer-only helper. This is a
// proposal generator, never proof evidence. The ordinary checker proves
// the entire body under the proposed contract and proves each call.
using Magnitude = unsigned long long;
constexpr Magnitude ceilingI = 9007199254740991ULL;
inline Magnitude magnitude(const Node &n, Magnitude input,
                           const map<string,Fn> &fns, int depth=0) {
  if (n.op.starts_with("$")) return input;
  if (n.op.starts_with("#")) {
    auto digits = n.op.substr(1);
    if (digits.empty() || digits.find_first_not_of("0123456789") != string::npos)
      return ceilingI+1;
    Magnitude value = 0;
    for (char c : digits) {
      value = value*10 + c-'0';
      if (value>ceilingI) return ceilingI+1;
    }
    return value;
  }
  Magnitude x[3] = {};
  if (n.a.size()>3) return ceilingI+1;
  for (size_t i=0; i<n.a.size(); ++i) {
    x[i]=magnitude(n.a[i],input,fns,depth);
    if (x[i]>ceilingI) return ceilingI+1;
  }
  // Look through a compact helper. Its domain follows the same rule, so the
  // largest argument is a fair proposal for every parameter.
  if (n.op.starts_with("@") && fns.count(n.op.substr(1))) {
    auto &f=fns.at(n.op.substr(1));
    if (!f.inferDomain || depth>7 || f.body.a.size()!=1 || f.body.a[0].op!="expr")
      return ceilingI+1;
    return magnitude(f.body.a[0].a[0],max({x[0],x[1],x[2]}),fns,depth+1);
  }
  if (n.op=="+" || n.op=="-") return x[0]+x[1];
  if (n.op=="*")
    return x[0] && x[1]>ceilingI/x[0] ? ceilingI+1 : x[0]*x[1];
  if (n.op=="u-" || n.op=="@abs") return x[0];
  if (n.op=="@max" || n.op=="@min") return max(x[0],x[1]);
  if (n.op=="@ceilMulDiv" || n.op=="@satMul" || n.op=="@satAdd")
    return ceilingI;
  return ceilingI+1;
}
// min, max and satAdd accept more than two arguments unless overloaded.
inline void foldCalls(Node &n, const map<string,Fn> &fns) {
  for (auto &child : n.a) foldCalls(child,fns);
  if ((n.op=="@min" || n.op=="@max" || n.op=="@satAdd") && n.a.size()>2 &&
      !fns.count(n.op.substr(1))) {
    auto rest=move(n.a);
    Node all=move(rest[0]);
    for (size_t i=1; i<rest.size(); ++i)
      all=Node(n.op,{move(all),move(rest[i])},n.line);
    n=move(all);
  }
}
// A table written through $, ? or << needs no declaration. It lives for the
// whole function. A name that is only read is still rejected as unknown.
inline void declareTables(Fn &f, const map<string,Fn> &fns) {
  if (fns.count("table")) return;
  set<string> bound, written;
  vector<string> order;
  for (auto &[p,t] : f.params) bound.insert(p);
  function<void(const Node &)> scan=[&](const Node &n) {
    if ((n.op==":=" || n.op=="=") && n.a[0].op.starts_with("$"))
      bound.insert(n.a[0].op.substr(1));
    if (n.op=="for" || n.op=="each") bound.insert(n.a[0].op);
    if (n.op=="each") bound.insert(n.a[1].op);
    static const set<string> writes={"@bump","@put","@setCount","@append",
                                     "@advance","@collect"};
    if (writes.contains(n.op) && !fns.count(n.op.substr(1)) && !n.a.empty() &&
        n.a[0].op.starts_with("$")) {
      auto key=n.a[0].op.substr(1);
      if (written.insert(key).second) order.push_back(key);
    }
    for (auto &child : n.a) scan(child);
  };
  scan(f.body);
  vector<Node> code;
  for (auto &key : order)
    if (!bound.contains(key))
      code.push_back(Node(":=",{Node("$"+key),Node("@table",{},f.body.line),
                               Node("D"),Node("let")},f.body.line));
  f.body.a.insert(f.body.a.begin(),code.begin(),code.end());
}
inline void prepareFunctions(map<string,Fn> &fns, vector<string> &notes) {
  for (auto &[name,f] : fns) {
    foldCalls(f.body,fns);
    foldCalls(f.rank,fns);
    for (auto &x : f.pre) foldCalls(x,fns);
    for (auto &x : f.post) foldCalls(x,fns);
    declareTables(f,fns);
    set<string> names;
    for (auto &[p,t] : f.params) names.insert(p);
    if (name=="solve" && !fns.count("emit") && expandLines(f.body)) {
      for (auto helper : {"table","append","text","built"})
        need(!fns.count(helper), "emit conflicts with overload " + string(helper));
      auto &body=f.body.a;
      body.insert(body.begin(), Node(":=", {Node("$:output"),Node("@table"),
                                           Node("D"),Node("let")}));
      body.emplace_back("expr",vector<Node>{Node("@built",{Node("$:output"),Node("#\"\"")})});
    }
    resolveLocals(f.body,names,fns);
    if (!f.inferDomain || !f.pre.empty() || !f.post.empty() ||
        !f.rank.op.empty() || f.body.a.size()!=1 || f.body.a[0].op!="expr" ||
        f.ret!="I" || f.io || f.async) continue;
    auto &expr=f.body.a[0].a[0];
    Magnitude low=0, high=ceilingI;
    if (magnitude(expr,high,fns)<=ceilingI || magnitude(expr,0,fns)>ceilingI) continue;
    while (low<high) {
      auto mid=(high+low+1)/2;
      if (magnitude(expr,mid,fns)<=ceilingI) low=mid;
      else high=mid-1;
    }
    for (auto &[p,t] : f.params) {
      if (t!="I") continue;
      Node var("$"+p), bound("#"+to_string(low));
      f.pre.emplace_back("&&",vector<Node>{Node(">=",{var,Node("u-",{bound})}),
                                           Node("<=",{var,bound})});
      notes.push_back(name+" requires -"+to_string(low)+" <= "+p+" <= "+to_string(low));
    }
  }
}
