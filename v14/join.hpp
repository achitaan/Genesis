// Included in IR. A shared index is legal only when three fresh tables
// have one lockstep write site, and all other uses are value reads.
// No alias, key enumeration, user overload or observable intermediate write.
struct Joint {
  const Node *count, *first, *second, *loop;
  string name;
};
vector<Joint> joints;
map<const Node *, pair<string, int>> probes;
set<const Node *> skip;
bool plain(const Node &x) {
  if (x.op.starts_with("$") || x.op.starts_with("#")) return true;
  return (x.op == "@item" || x.op == "index") &&
         x.a[0].op.starts_with("$") && x.a[1].op.starts_with("#");
}
void planJoins(const Fn &f) {
  rowHandles.clear();
  joints.clear();
  probes.clear();
  skip.clear();
  for (auto name : {"bump","put","lookup","tally","table","item"})
    if (v.fns.count(name)) return;
  set<string> fresh;
  function<void(const Node &, const Node *)> scan =
      [&](const Node &b, const Node *loop) {
    if (b.op == "each") loop = &b;
    for (auto &child : b.a) scan(child, loop);
    if (!loop || b.op != "block") return;
    for (size_t i = 0; i + 2 < b.a.size(); ++i) {
      auto st = &b.a[i];
      if (st[0].op != "expr" || st[1].op != "expr" || st[2].op != "expr")
        continue;
      auto &c = st[0].a[0], &x = st[1].a[0], &y = st[2].a[0];
      if (c.op != "@bump" || x.op != "@put" || y.op != "@put" ||
          !c.a[1].op.starts_with("$") || c.a[1].op != x.a[1].op ||
          c.a[1].op != y.a[1].op || !plain(c.a[2]) ||
          !plain(x.a[2]) || !plain(y.a[2])) continue;
      string names[] = {c.a[0].op, x.a[0].op, y.a[0].op};
      if (set<string>(names, names+3).size() != 3) continue;
      map<const Node *, pair<string, int>> reads;
      bool ok = true;
      for (int j = 0; j < 3; ++j) {
        int uses = 2; // declaration and unique write
        function<void(const Node &)> visit = [&](const Node &n) {
          if (n.op == (j ? "@lookup" : "@tally") && n.a[0].op == names[j]) {
            reads[&n] = {names[0].substr(1), j};
            ++uses;
          }
          for (auto &a : n.a) visit(a);
        };
        visit(f.body);
        if (!fresh.count(names[j]) || refs(f.body, names[j]) != uses)
          ok = false;
      }
      if (!ok) continue;
      probes.insert(reads.begin(), reads.end());
      joints.push_back({&c, &x, &y, loop, names[0].substr(1)});
      skip.insert(st+1);
      skip.insert(st+2);
    }
  };
  for (auto &n : f.body.a) {
    if (n.op == ":=" && n.a[1].op == "@table") fresh.insert(n.a[0].op);
    scan(n, nullptr);
  }
}
// Composite keys that are only probed against the same unchanged index
// can be resolved once. Never keep a row address across a possible resize.
map<const Node *, string> rowHandles;
bool composite(const Scope &e, const Node &b, const Node &n,
               vector<const Node *> &uses, string &table) {
  auto &init = n.a[1];
  if (joints.empty() || init.op != "+" || n.a.size() < 4 ||
      n.a[3].op != "let" || !plain(init.a[0]) || !plain(init.a[1]))
    return false;
  auto &key = n.a[0].op;

  bool written = false, valid = true;
  function<void(const Node &)> scan = [&](const Node &x) {
    if (probes.count(&x) && x.a[1].op == key) {
      auto &t = probes.at(&x).first;
      if (table.size() && table != t) valid = false;
      table = t;
      uses.push_back(&x);
    }
    for (auto &a : x.a) scan(a);
  };
  scan(b);
  if (!valid || uses.empty() || !e.count(table) ||
      refs(b,key) != 1 + int(uses.size())) return false;
  function<void(const Node &)> check = [&](const Node &x) {
    if (x.op == "@bump" && x.a[0].op == "$"+table) written = true;
    for (auto &a : x.a) check(a);
  };
  check(b);
  return !written;
}
// Lower a pure projection of whitespace fields into a joint index.
// An optional index guard may skip header rows. The row must have no
// extra effects and every selected field must have a constant position.
bool ingest(const Scope &e, const Node &n, const string &xs) {
  if (v.fns.count("words") || v.fns.count("len")) return false;
  for (auto &j : joints) {
    if (j.loop != &n) continue;
    auto &body = n.a[4].a;
    if (body.size()!=2 || body[0].op!=":=" || body[0].a[1].op!="@words" ||
        body[0].a[1].a[0].op != "$"+n.a[1].op || body[1].op!="if" ||
        !body[1].a[2].a.empty()) continue;
    auto &fields = body[0].a[0].op;
    auto cond = &body[1].a[0];
    string start = "0";
    if (cond->op=="&&") {
      auto &gate = cond->a[0];
      if (gate.op!=">=" || gate.a[0].op!="$"+n.a[0].op ||
          !gate.a[1].op.starts_with("#")) continue;
      start = to_string(stoll(gate.a[1].op.substr(1)));
      cond = &cond->a[1];
    }
    if (cond->op!=">" || cond->a[0].op!="@len" ||
        cond->a[0].a[0].op!=fields || cond->a[1].op!="#0") continue;
    auto &write = body[1].a[1].a;
    if (write.size()!=4 || write[0].op!=":=" || write[0].a[1].op!="+" ||
        write[0].a[0].op!=j.count->a[1].op || write[1].op!="expr" ||
        &write[1].a[0]!=j.count || !j.count->a[2].op.starts_with("#")) continue;
    auto &key = write[0].a[1].a;
    unsigned layout = 0, shift = 0;
    for (auto z : {&key[0], &key[1], &j.first->a[2], &j.second->a[2]}) {
      if ((z->op!="index" && z->op!="@item") || z->a[0].op!=fields ||
          !z->a[1].op.starts_with("#")) break;
      auto index = stoll(z->a[1].op.substr(1));
      if (index<0 || index>=8) break;
      layout |= unsigned(index)<<shift;
      shift += 4;
    }
    if (shift!=16) continue;
    call("ingest", {load(e.at(j.name).x), xs, start, to_string(layout),
                    to_string(stoll(j.count->a[2].op.substr(1)))});
    return true;
  }
  return false;
}
