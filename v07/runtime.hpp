#include <algorithm>
#include <iostream>
#include <vector>
#include <numeric>
#include <charconv>
#include <string>
#include <cstdint>
#include <cctype>
#include <cstdlib>
using std::max; using std::min; using std::to_string; using std::move; using std::cin; using std::cout; using std::ios; using std::errc; using std::string; using std::vector; using std::from_chars; using std::to_chars; using std::abs;
using I=int64_t;using B=bool;using S=string;using L=vector<I>;using U=void;
constexpr I LIMIT=9007199254740991LL;
bool space(char c){return c==32||(c>=9&&c<=13);}
I decimal(const S&s,I fallback){
I n=0;auto p=s.data(),e=p+s.size();while(p!=e&&space(*p))++p;
while(p!=e&&isspace((unsigned char)e[-1]))--e;
if(p!=e&&*p=='+'){++p;if(p!=e&&*p=='-')return fallback;}
auto [end,err]=from_chars(p,e,n);
return end==e&&err==errc{}&&n>=-LIMIT&&n<=LIMIT?n:fallback;
}

L numbers(const S&s){
L r;r.reserve(min<size_t>(s.size()/3+1,10000000));
auto p=s.data(),e=p+s.size();
while(p!=e){
while(p!=e&&space(*p))p++;
if(p==e)break;
bool neg=*p=='-';
p+=neg||*p=='+';
if(p==e||unsigned(*p-'0')>=10)return {};
unsigned n=0;
do{
n=n*10+unsigned(*p-'0');
if(n>100000000)return {};
p++;
}while(p!=e&&unsigned(*p-'0')<10);
if(r.size()==10000000||(p!=e&&!space(*p)))return {};
I mask=-I(neg);
r.push_back((I(n)^mask)-mask);
}
return r;
}
S pack(const L&xs){
S s;s.reserve(xs.size()*6);
char buf[16384];auto p=buf;
for(I n:xs){
if(p>buf+sizeof(buf)-32){s.append(buf,p-buf);p=buf;}
if(p!=buf||!s.empty())*p++=' ';
p=to_chars(p,p+24,n).ptr;
}
s.append(buf,p-buf);return s;
}
L prefix(L a){I n=0;for(auto&x:a)x=n+=x;return a;}
L diff(L a){if(a.empty())return a;for(size_t i=1;i<a.size();i++)a[i-1]=a[i]-a[i-1];a.pop_back();return a;}
L runs(const L&a){L r;for(size_t i=0;i<a.size();i++){if(!i||a[i]!=a[i-1])r.push_back(1);else r.back()++;}return r;}
L sortInts(L a){
if(a.size()>4096){
auto bounds=minmax_element(a.begin(),a.end());
I lo=*bounds.first,width=*bounds.second-lo+1;
if(width<=262144 && size_t(width)<=a.size()){
vector<size_t> count(width);for(I x:a)count[x-lo]++;
auto out=a.begin();for(I i=0;i<width;i++)out=fill_n(out,count[i],lo+i);
return a;}}
sort(a.begin(),a.end());return a;}
L reverse(L a){reverse(a.begin(),a.end());return a;}
I sum(const L&a){return accumulate(a.begin(),a.end(),I(0));}
I argmax(const L&a){return a.empty()?-1:max_element(a.begin(),a.end())-a.begin();}
I argmin(const L&a){return a.empty()?-1:min_element(a.begin(),a.end())-a.begin();}
template<class T>void gprint(const T&x){cout<<x<<'\n';}
void gprint(const L&x){gprint(pack(x));}
void gprint(B x){gprint(x?"true":"false");}
void gassert(bool b){if(!b)abort();}
