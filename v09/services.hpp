// Text, data collections and explicit host boundaries.
#include <sys/wait.h>
#include <unistd.h>
#include <zlib.h>
static S trimText(const S &s) {
  auto i = s.find_first_not_of(" \t\n\r\f\v");
  if (i == S::npos)
    return "";
  return s.substr(i, s.find_last_not_of(" \t\n\r\f\v") - i + 1);
}
static S jsonString(View s) {
  S out = "\"";
  for (unsigned char c : s) {
    if (c == '"' || c == '\\')
      out += '\\';
    if (c < 32) {
      char b[8];
      snprintf(b, sizeof b, "\\u%04x", c);
      out += b;
    } else
      out += c;
  }
  return out + '"';
}
static I sat(__int128 x) {
  return x > LIMIT ? LIMIT : x < -LIMIT ? -LIMIT : I(x);
}
static S codec(View text, bool zip) {
  if (text.size() > 32000000)
    return "";
  z_stream z{};
  int ok = zip ? deflateInit2(&z, 6, Z_DEFLATED, 31, 8, Z_DEFAULT_STRATEGY)
               : inflateInit2(&z, 31);
  if (ok != Z_OK)
    return "";
  z.next_in = (Bytef *)text.data();
  z.avail_in = text.size();
  S out;
  unsigned char buf[16384];
  do {
    z.next_out = buf;
    z.avail_out = sizeof buf;
    ok = zip ? deflate(&z, Z_FINISH) : inflate(&z, Z_NO_FLUSH);
    out.append((char *)buf, sizeof buf - z.avail_out);
  } while (ok == Z_OK && out.size() <= 32000000);
  if (zip)
    deflateEnd(&z);
  else
    inflateEnd(&z);
  return ok == Z_STREAM_END ? out : "";
}
extern "C" {
I rt_arg(I i) { return keep(S(i >= 0 && i < argc_ ? argv_[i] : "")); }
I rt_arguments() {
  S s;
  for (int i = 0; i < argc_; i++) {
    if (i)
      s += ' ';
    s += argv_[i];
  }
  return keep(move(s));
}
I rt_argc() { return argc_; }
I rt_exists(I p) {
  error_code ec;
  return filesystem::exists(S(str(p)), ec);
}
I rt_lenS(I s) { return min<I>(LIMIT, str(s).size()); }
I rt_lenT(I s) { return tokens(s).size(); }
// Token snapshots are immutable. The deque owns the vector and its
// element addresses until the request (or process) ends.
I rt_word(I p, I i) { return I(&tokens(p)[i]); }
I rt_item(I p, I i) {
  auto &t = tokens(p);
  static const View empty="";
  return i >= 0 && size_t(i) < t.size() ? borrow(t[i]) : I(&empty);
}
I rt_trim(I p) {
  auto &s = str(p);
  if (s.empty() || (!space(s.front()) && !space(s.back())))
    return p;
  auto v=s;while(!v.empty()&&space(v.front()))v.remove_prefix(1);while(!v.empty()&&space(v.back()))v.remove_suffix(1);return borrow(v);
}
I rt_digits(I p) {
  auto &s = str(p);
  return !s.empty() && all_of(s.begin(), s.end(),
                              [](char ch) { return unsigned(ch - '0') < 10; });
}
I rt_contains(I p, I q) { return str(p).find(str(q)) != S::npos; }
I rt_startsWith(I p, I q) { return str(p).starts_with(str(q)); }
I rt_upper(I p) {
  S s(str(p));
  for (char &c : s)
    c = toupper((unsigned char)c);
  return keep(move(s));
}
I rt_quote(I p) { return keep(jsonString(str(p))); }
I rt_slice(I p, I i, I j) {
  auto &s = str(p);
  i = clamp<I>(i, 0, s.size());
  return borrow(s.substr(i, max<I>(0, j - i)));
}
I rt_replace(I p, I a, I b) {
  auto &u = str(a);
  if (u.empty() || str(p).find(u) == S::npos)
    return p;
  S s(str(p));
  auto &w = str(b);
  if (!u.empty()) {
    size_t i = 0;
    while ((i = s.find(u, i)) != S::npos) {
      s.replace(i, u.size(), w);
      i += w.size();
    }
  }
  return keep(move(s));
}
I rt_split(I p,I sep) {
  View s=str(p),delim=str(sep);
  T out;
  if(delim.empty()){
    out.reserve(s.size());
    for(size_t i=0;i<s.size();i++)out.push_back(s.substr(i,1));
  }else{
    if(delim.size()==1)out.reserve(1+count(s.begin(),s.end(),delim.front()));
    do{
      size_t b=delim.size()==1?s.find(delim.front()):s.find(delim);
      out.push_back(s.substr(0,b));
      if(b==View::npos)break;
      s.remove_prefix(b+delim.size());
    }while(true);
  }
  return keep(move(out));
}
// A short-lived split with a non-escaping span descriptor. Item returns
// a stable copy of the selected descriptor, even if the caller retains it.
struct LocalFields { Fields range; View items[7]; };
static_assert(sizeof(LocalFields)<=128 && alignof(LocalFields)<=8);
I rt_splitLocal(I storage,I p,I sep){
 auto slot=new(reinterpret_cast<void*>(storage))LocalFields;
 View s=str(p),delim=str(sep);
 if(delim.size()!=1)return rt_split(p,sep);
 size_t n=0;
 for(;;){
   if(n==size(slot->items))return rt_split(p,sep);
   size_t pos=s.find(delim.front());
   slot->items[n++]=s.substr(0,pos);
   if(pos==View::npos)break;
   s.remove_prefix(pos+1);
 }
 slot->range=Fields(slot->items,n);
 return I(&slot->range);
}
static I tokenize(View text,bool syntax){
 T out;
 for(size_t i=0;i<text.size();){
   if(space(text[i])){++i;continue;}
   auto start=i++;
   if(!(syntax&&(text[start]=='('||text[start]==')')))
     while(i<text.size()&&!space(text[i])&&!(syntax&&(text[i]=='('||text[i]==')')))++i;
   out.push_back(text.substr(start,i-start));
 }
 return keep(move(out));
}
I rt_words(I p){return tokenize(str(p),false);}
I rt_lex(I p){return tokenize(str(p),true);}
I rt_nat(I p,I hi) {
 auto s=str(p); if(s.empty()||hi<0)return -1;
 I n=0;
 for(char ch:s){unsigned d=unsigned(ch-'0');if(d>=10)return -1;
 n=n*10+d;if(n>hi)return -1;}
 return n;
}
I rt_bounded(I p, I lo, I hi, I d) {
  auto n = decimal(str(p), d);
  return n >= lo && n <= hi ? n : d;
}
I rt_table() {
  maps.emplace_back();
  return I(&maps.back());
}
I rt_has(I p,I k){return dict(p).rows.contains(str(k));}
I rt_put(I p,I k,I v){dict(p).ensure(str(k)).value=str(v);return 0;}
I rt_lookup(I p,I k){
 auto& d=dict(p).rows;
 auto it=d.find(str(k));
 return borrow(it==d.end()?View(""):it->second.value);
}
I rt_keys(I p){return keep(dict(p).keys);}
I rt_sortedKeys(I p){auto t=dict(p).keys;sort(t.begin(),t.end());return keep(move(t));}
I rt_collect(I p,I k,I v){dict(p).ensure(str(k)).values.push_back(v);return 0;}
I rt_column(I p,I k){
 auto&d=dict(p).rows;auto it=d.find(str(k));
 return keep(it==d.end()?L{}:it->second.values);
}
I rt_getInt(I p, I i, I d) {
  return i >= 0 && size_t(i) < vec(p).size() ? vec(p)[i] : d;
}
I rt_and32(I a, I b) { return uint32_t(a) & uint32_t(b); }
I rt_mul32(I a, I b) { return uint32_t(a) * uint32_t(b); }
I rt_xor32(I a, I b) { return uint32_t(a) ^ uint32_t(b); }
I rt_hex32(I x) {
  char s[9];
  snprintf(s, sizeof s, "%08x", uint32_t(x));
  return keep(S(s));
}
I rt_satAdd(I a, I b) { return sat(__int128(a) + b); }
I rt_satMul(I a, I b) { return sat(__int128(a) * b); }
I rt_gzip(I p) { return keep(codec(str(p), true)); }
I rt_gunzip(I p) { return keep(codec(str(p), false)); }
I rt_numberList(I p, I lo, I hi) {
  L out;
  for (auto &s : tokens(p)) {
    I n = decimal(s, LIMIT + 1);
    if (n < lo || n > hi)
      return keep(L{});
    out.push_back(n);
  }
  return keep(move(out));
}
I rt_csv(I p) {
  auto s = pack(vec(p));
  replace(s.begin(), s.end(), ' ', ',');
  return keep(move(s));
}
// Fixed interop demonstration. Data is passed as argv, never as Python source.
I rt_medianText(I p) {
  int pipefd[2];
  if (pipe(pipefd))
    return keep(S{});
  pid_t child = fork();
  if (child == 0) {
    close(pipefd[0]);
    dup2(pipefd[1], 1);
    close(pipefd[1]);
    execlp("python3", "python3", "-I", "-c",
           "import "
           "statistics,sys;print(statistics.median(map(int,sys.argv[1].split(',"
           "'))))",
           S(str(p)).c_str(), nullptr);
    _exit(127);
  }
  close(pipefd[1]);
  char buf[128];
  auto n = read(pipefd[0], buf, sizeof(buf));
  close(pipefd[0]);
  int status;
  if (child < 0 || waitpid(child, &status, 0) != child || status || n < 0)
    return keep(S{});
  return keep(trimText(S(buf, n)));
}
}
#include "http.hpp"
