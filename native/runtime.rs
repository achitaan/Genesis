// Dependency-free Genesis native runtime. No unsafe code or external crates.
use std::{borrow::Cow, collections::{HashMap,HashSet}, io::Write as _};
type S<'a> = Cow<'a,[u8]>;
const LIMIT:i64 = (1i64<<53)-1;
#[cold] #[inline(never)] fn trap(why:&str)->! { panic!("{}",why) }
#[inline(always)] fn checked(x:i64)->i64 {
    if x.unsigned_abs()>LIMIT as u64 {trap("E_INT_RANGE")} x
}
#[inline(always)] fn mul(a:i64,b:i64)->i64 {checked(a.checked_mul(b).unwrap_or_else(||trap("E_INT_RANGE")))}
#[inline(always)] fn div(a:i64,b:i64)->i64 {if b==0 {trap("E_INT_RANGE")} a/b}
#[inline(always)] fn rem(a:i64,b:i64)->i64 {if b==0 {trap("E_INT_RANGE")} a%b}
#[inline(always)] fn at<T>(xs:&[T],n:i64)->&T {xs.get(idx(n)).unwrap_or_else(||trap("E_BOUNDS"))}
#[inline(always)] fn set<T>(xs:&mut [T],n:i64,v:T) {*xs.get_mut(idx(n)).unwrap_or_else(||trap("E_BOUNDS"))=v}
fn rng(a:i64,b:i64)->std::ops::Range<i64> {
    if b-a>10_000_000 {trap("range too long")} a..b
}
fn bounds(n:usize,a:i64,b:i64)->std::ops::Range<usize> {
    let norm=|i:i64| if i<0 {(n as i64+i).max(0) as usize} else {i.min(n as i64) as usize};
    let start=norm(a);start..norm(b).max(start)
}

// Internal text is a sequence of UTF-16 units encoded in one to three bytes
// each. This keeps ASCII/ordinary UTF-8 borrowed and makes lexical byte order
// identical to UTF-16 order. Slices may contain lone surrogate units.
#[inline] fn lit(x:&'static [u8])->S<'static> {Cow::Borrowed(x)}
fn unit(out:&mut Vec<u8>,c:u16) {
    if c<128 {out.push(c as u8)}
    else if c<2048 {out.extend_from_slice(&[192|(c>>6) as u8,128|(c&63) as u8])}
    else {out.extend_from_slice(&[224|(c>>12) as u8,128|((c>>6)&63) as u8,128|(c&63) as u8])}
}
fn chr(i:i64)->S<'static>{
    let mut v=Vec::with_capacity(3);
    unit(&mut v,u16::try_from(i).unwrap_or_else(|_|trap("Invalid UTF-16 code unit"))); Cow::Owned(v)
}
#[inline] fn input(text:&str)->S<'_> {
    if text.is_ascii() || !text.as_bytes().iter().any(|&b|b>=240) {return Cow::Borrowed(text.as_bytes())}
    let mut v=Vec::with_capacity(text.len());for c in text.encode_utf16(){unit(&mut v,c)} Cow::Owned(v)
}
fn own<'a>(text:String)->S<'a>{
    if text.is_ascii() || !text.as_bytes().iter().any(|&b|b>=240){Cow::Owned(text.into_bytes())}
    else{Cow::Owned(input(&text).into_owned())}
}
fn units(bytes:&[u8])->impl Iterator<Item=u16>+'_ {
    let mut xs=bytes.iter().copied();
    std::iter::from_fn(move||{
        let first=xs.next()? as u16;
        let mut next=|| (xs.next().unwrap() & 63) as u16;
        Some(if first<128 {first} else if first<224 {((first&31)<<6)|next()}
             else {((first&15)<<12)|(next()<<6)|next()})
    })
}
fn decode(bytes:&[u8])->String {
    if let Ok(ok)=std::str::from_utf8(bytes){return ok.to_owned()}
    char::decode_utf16(units(bytes)).map(|r|r.unwrap_or(char::REPLACEMENT_CHARACTER)).collect()
}
fn output(s:S)->String{
    match s {
        Cow::Borrowed(b)=>decode(b),
        Cow::Owned(v)=>String::from_utf8(v).unwrap_or_else(|e|decode(e.as_bytes()))
    }
}
#[inline] fn slen(s:&[u8])->i64 {
    if s.is_ascii() {s.len() as i64}
    else {s.iter().filter(|&&x|x&192!=128).count() as i64}
}
#[inline] fn position(s:&[u8],i:usize)->usize{
    if i==0 {return 0}
    if s.is_ascii() {return i.min(s.len())}
    s.iter().enumerate().filter(|(_,x)|**x&192!=128).nth(i).map_or(s.len(),|(k,_)|k)
}
#[inline] fn sub<'a>(s:&S<'a>,range:std::ops::Range<usize>)->S<'a>{
    match s {Cow::Borrowed(x)=>Cow::Borrowed(&x[range]),Cow::Owned(x)=>Cow::Owned(x[range].to_vec())}
}
#[inline] fn slice<'a>(s:&S<'a>,a:i64,b:i64)->S<'a>{
    if s.is_ascii(){return sub(s,bounds(s.len(),a,b))}
    let r=bounds(slen(s) as usize,a,b);sub(s,position(s,r.start)..position(s,r.end))
}
#[inline] fn index<'a>(s:&S<'a>,i:i64)->S<'a>{
    if idx(i)>=s.len(){trap("E_BOUNDS")}
    if s.is_ascii(){return sub(s,i as usize..i as usize+1)}
    let p=position(s,i as usize);
    if p==s.len(){trap("E_BOUNDS")}
    sub(s,p..p+width(s[p]))
}
fn width(c:u8)->usize{if c<128{1}else if c<224{2}else{3}}
fn codepoints<'a>(s:&S<'a>)->Vec<S<'a>>{
    let mut parts=Vec::new();let mut i=0;
    while i<s.len(){
        let start=i;
        i+=width(s[i]);
        if s[start]==237 && (160..176).contains(&s[start+1]) && i<s.len() &&
           s[i]==237 && (176..192).contains(&s[i+1]){i+=3}
        parts.push(sub(s,start..i));
    } parts
}
fn find(hay:&[u8],needle:&[u8])->Option<usize>{
    match needle.len(){0=>Some(0),1=>hay.iter().position(|&c|c==needle[0]),n=>hay.windows(n).position(|w|w==needle)}
}
fn index_of(s:&[u8],n:&[u8])->i64{find(s,n).map_or(-1,|p|slen(&s[..p]))}
#[inline] fn split<'a>(s:&S<'a>,sep:&[u8])->Vec<S<'a>> {
    let mut out=Vec::with_capacity(4);
    if sep.len()==1 {
        let ch=sep[0];
        match s{
            Cow::Borrowed(src)=>out.extend(src.split(|&b|b==ch).map(Cow::Borrowed)),
            Cow::Owned(src)=>out.extend(src.split(|&b|b==ch).map(|p|Cow::Owned(p.to_vec())))
        }
    } else if sep.is_empty() {
        let mut i=0;
        while i<s.len(){let n=width(s[i]);out.push(sub(s,i..i+n));i+=n}
    } else {
        let mut i=0;
        while let Some(j)=find(&s[i..],sep){out.push(sub(s,i..i+j));i+=j+sep.len()}
        out.push(sub(s,i..s.len()))
    } out
}
// Stream single-byte splits, even when a loop exits before exhausting the input.
fn parts<'b,'a>(s:&'b S<'a>,c:u8)->impl Iterator<Item=S<'a>>+'b where 'a:'b{
    let mut start=0;
    s.split(move|&x|x==c).map(move|p|{
        let value=sub(s,start..start+p.len());start+=p.len()+1;value
    })
}
fn replace<'a>(s:&S<'a>,needle:&[u8],value:&[u8])->S<'a>{
    let mut i=0;
    if !needle.is_empty() && find(s,needle).is_none(){return s.clone()}
    let mut out=Vec::with_capacity(s.len());
    if needle.is_empty(){
        out.extend_from_slice(value);
        while i<s.len(){let n=width(s[i]);out.extend_from_slice(&s[i..i+n]);out.extend_from_slice(value);i+=n}
    }else{
        while let Some(j)=find(&s[i..],needle){
            out.extend_from_slice(&s[i..i+j]);out.extend_from_slice(value);i+=j+needle.len()
        }
        out.extend_from_slice(&s[i..])
    }
    Cow::Owned(out)
}
fn space(c:u16)->bool{matches!(c,9..=13|32|160|0x1680|0x2000..=0x200a|0x2028|0x2029|0x202f|0x205f|0x3000|0xfeff)}
#[inline] fn trimmed(s:&[u8])->std::ops::Range<usize>{
    let mut a=0;let mut b=s.len();
    while a<b && (s[a]<=32 || s[a]>=128) {
        if !space(units(&s[a..]).next().unwrap()){break} a+=width(s[a])
    }
    while a<b && (s[b-1]<=32 || s[b-1]>=128) {
        let mut p=b-1;while p>a && s[p]&192==128{p-=1}
        if !space(units(&s[p..]).next().unwrap()){break} b=p
    }a..b
}
fn case<'a>(s:&S<'a>,upper:bool)->S<'a>{
    if s.is_ascii(){
        if upper {Cow::Owned(s.to_ascii_uppercase())} else {Cow::Owned(s.to_ascii_lowercase())}
    }else{
        let mut v=vec![];
        let mut chunk=String::new();
        let flush=|chunk:&mut String,v:&mut Vec<u8>|{
            let mapped=if upper {chunk.to_uppercase()} else {chunk.to_lowercase()};
            for c in mapped.encode_utf16(){unit(v,c)}
            chunk.clear()
        };
        for cp in char::decode_utf16(units(s)){
            match cp{Ok(ch)=>chunk.push(ch), Err(err)=>{flush(&mut chunk,&mut v);unit(&mut v,err.unpaired_surrogate())}}
        }
        flush(&mut chunk,&mut v);Cow::Owned(v)
    }
}
#[inline] fn parse_int(s:&[u8])->Option<i64>{
    let s=&s[trimmed(s)];
    let neg=s.first()==Some(&b'-');
    let digits=if neg || s.first()==Some(&b'+'){&s[1..]}else{s};
    if digits.is_empty(){return None}
    let mut n=0i64;
    for &ch in digits{
        let d=ch.wrapping_sub(48); if d>9{return None}
        n=n*10+d as i64; if n>LIMIT{return None}
    }
    Some(if neg{-n}else{n})
}
fn join<'a>(xs:&[S],sep:&[u8])->S<'a>{
    let len=xs.iter().map(|x|x.len()).sum::<usize>()+sep.len()*xs.len().saturating_sub(1);
    let mut v=Vec::with_capacity(len);
    for (i,x) in xs.iter().enumerate(){if i>0{v.extend_from_slice(sep)}v.extend_from_slice(x)}
    Cow::Owned(v)
}
fn arg_list<'a>()->Vec<S<'a>>{
    let mut args=std::env::args().skip(1).peekable();
    if args.peek().map(|s|s.as_str())==Some("--"){args.next();}
    args.map(own).collect()
}
fn read<'a>(s:&[u8])->S<'a>{
    let bytes=std::fs::read(decode(s)).expect("readFile");
    own(String::from_utf8_lossy(&bytes).into_owned())
}
// Preserve insertion order without allocating a second copy of every key.
// Canonical array index keys precede ordinary property names.
#[derive(Clone,Debug)]
struct D<'a,T>{ data:HashMap<S<'a>,(usize,T)>, next:usize }
impl<'a,T> D<'a,T>{
    fn new()->Self{Self{data:HashMap::new(),next:0}}
    fn get(&self,k:&[u8])->Option<&T>{self.data.get(k).map(|p|&p.1)}
    fn put(&mut self,k:S<'a>,v:T) {
        use std::collections::hash_map::Entry;
        match self.data.entry(k){
            Entry::Occupied(mut e)=>e.get_mut().1=v,
            Entry::Vacant(e)=>{e.insert((self.next,v));self.next+=1;}
        }
    }
    fn keys(&self)->Vec<S<'a>>{
        let mut entries:Vec<_>=self.data.iter().collect();
        entries.sort_unstable_by_key(|(k,(idx,_))|{
            if !k.is_empty() && k.len()<=10 && (k.len()==1|| k[0]!=48) && k.iter().all(u8::is_ascii_digit) {
                if let Some(n @ 0..=4294967294)=parse_int(k){return (0,n as usize)}
            }
            (1,*idx)
        });
        entries.into_iter().map(|(k,_)|k.clone()).collect()
    }
}
impl<T:PartialEq> PartialEq for D<'_,T>{
    fn eq(&self,rhs:&Self)->bool{
        self.data.len()==rhs.data.len()&&self.data.iter().all(|(k,(_,v))|rhs.get(k)==Some(v))
    }
}
fn groups<'a,T:Clone>(xs:&[T],mut key:impl FnMut(T)->S<'a>)->D<'a,Vec<T>>{
    let mut out:D<Vec<T>>=D::new();
    for x in xs{
        let k=key(x.clone());
        if let Some((_,row))=out.data.get_mut(&k){row.push(x.clone())}
        else{out.put(k,vec![x.clone()])}
    }out
}
fn counts<'a,T:Clone>(xs:&[T],mut key:impl FnMut(T)->S<'a>)->D<'a,i64>{
    let mut out:D<i64>=D::new();
    for x in xs{
        let k=key(x.clone());
        if let Some((_,v))=out.data.get_mut(&k){*v+=1}else{out.put(k,1)}
    }out
}
fn unique<'a>(xs:&[S<'a>])->Vec<S<'a>>{
    let mut seen=HashSet::new();xs.iter().filter(|x|seen.insert(*x)).cloned().collect()
}
fn stable<T:Clone,K:Ord>(xs:&[T],mut func:impl FnMut(T)->K)->Vec<T>{
    let mut ordered:Vec<_>=xs.iter().map(|x|(func(x.clone()),x)).collect();
    ordered.sort_by(|a,b|a.0.cmp(&b.0));
    ordered.into_iter().map(|(_,x)|x.clone()).collect()
}
fn finite(n:f64)->f64{if n.is_finite(){n}else{trap("Expected a finite number")}}
fn as_int(n:f64)->i64{checked(finite(n) as i64)}
fn decimal(n:f64)->String{
    if n==0.0{return "0".into()}
    if n.abs()>=1e21 || n.abs()<1e-6{
        let txt=format!("{:e}",n);
        if !n.is_finite(){return if n.is_nan(){"NaN"}else if n<0.0{"-Infinity"}else{"Infinity"}.into()}
        if n.abs()>=1e21{return txt.replace("e","e+")}
        return txt
    }
    n.to_string()
}
fn quoted(v:&[u8])->String {
    let mut s=String::with_capacity(v.len()+2);s.push('"');
    for cp in char::decode_utf16(units(v)){
        match cp{
            Err(e)=>s.push_str(&format!("\\u{:04x}",e.unpaired_surrogate())),
            Ok('"')=>s.push_str("\\\""), Ok('\\')=>s.push_str("\\\\"),
            Ok('\n')=>s.push_str("\\n"),Ok('\r')=>s.push_str("\\r"),Ok('\t')=>s.push_str("\\t"),
            Ok('\x08')=>s.push_str("\\b"),Ok('\x0c')=>s.push_str("\\f"),
            Ok(ch) if ch<' '=>s.push_str(&format!("\\u{:04x}",ch as u32)),
            Ok(ch)=>s.push(ch)
        }
    }
    s.push('"');s
}
trait Json {
    fn json(&self)->String;
    fn text<'a>(&self)->S<'a>{own(self.json())}
}
impl Json for S<'_>{fn json(&self)->String{quoted(self)}}
impl Json for i64{fn json(&self)->String{self.to_string()}}
impl Json for f64{
    fn json(&self)->String{if self.is_finite(){decimal(*self)}else{"null".into()}}
    fn text<'a>(&self)->S<'a>{own(decimal(*self))}
}
impl Json for bool{fn json(&self)->String{self.to_string()}}
impl<T:Json> Json for Vec<T>{
    fn json(&self)->String{format!("[{}]",self.iter().map(Json::json).collect::<Vec<_>>().join(","))}
}
fn tagged(k:&str,v:Option<String>)->String{
    let suffix=v.map_or_else(String::new,|t|format!(",\"value\":{}",t));
    format!("{{\"tag\":\"{}\"{}}}",k,suffix)
}
impl<T:Json> Json for Option<T>{
    fn json(&self)->String{match self{None=>tagged("None",None),Some(v)=>tagged("Some",Some(v.json()))}}
}
impl<T:Json,E:Json> Json for Result<T,E>{
    fn json(&self)->String{match self{Ok(v)=>tagged("Ok",Some(v.json())),Err(e)=>tagged("Err",Some(e.json()))}}
}
impl<T:Json> Json for D<'_,T>{
    fn json(&self)->String{
        let parts:Vec<_>=self.keys().iter().map(|k|format!("{}:{}",k.json(),self.get(k).unwrap().json())).collect();
        format!("{{{}}}",parts.join(","))
    }
}
fn round_js(n:f64)->i64{
    let x=finite(n);let lo=x.floor();
    as_int(if x-lo>=0.5{lo+1.0}else{lo})
}
// Repeated independent fixed projections of a split can share this prefix.
#[inline(always)]
fn fields<'a,const N:usize>(s:&S<'a>,sep:u8)->[Option<S<'a>>;N]{
    let mut it=parts(s,sep);
    std::array::from_fn(|_|it.next())
}
#[inline]
fn append_case(out:&mut Vec<u8>,s:&S,upper:bool){
    if s.is_ascii(){
        let start=out.len();out.extend_from_slice(s);
        if upper {out[start..].make_ascii_uppercase()} else {out[start..].make_ascii_lowercase()}
    }else{out.extend_from_slice(&case(s,upper))}
}
fn last_fields<'a,const N:usize>(s:&S<'a>,sep:u8)->[Option<S<'a>>;N]{
    let mut iter=s.rsplit(|&b|b==sep);
    let mut end=s.len();
    std::array::from_fn(|_|{
        let part=iter.next()?;
        let start=end-part.len();let result=sub(s,start..end);
        end=start.saturating_sub(1);Some(result)
    })
}

// Retain one string and just the field boundaries for arbitrary reads.
// A trailing separator produces an empty final field as in the JS target.
struct FieldTable<'a>{source:S<'a>,end:Vec<usize>}
impl<'a> FieldTable<'a>{
    fn new(source:S<'a>,sep:u8)->Self{
        let mut end=Vec::with_capacity((source.len()/16).min(65536)+1);
        for (i,&b) in source.iter().enumerate(){if b==sep{end.push(i)}}
        end.push(source.len());
        FieldTable{source,end}
    }
    fn len(&self)->usize{self.end.len()}
    #[inline(always)]
    fn field(&self,n:i64)->S<'a>{
        let stop=*at(&self.end,n);
        let start=if n==0{0}else{self.end[n as usize-1]+1};
        sub(&self.source,start..stop)
    }
}

// End of an increasing fill loop including the final increment when active.
#[inline] fn checked_if_active(start:i64,last:i64,inclusive:bool)->i64{
    if inclusive && start<=last {checked(last+1)} else {last}
}
fn sorted_ints(mut data:Vec<i64>)->Vec<i64>{
    if let Some((lo,counts))=dense_counts(&data){
        let mut index=0;
        for (offset,count) in counts.into_iter().enumerate(){
            data[index..index+count].fill(lo+offset as i64);
            index+=count;
        }
        return data
    }
    // Prefer narrow working storage on large nonnegative integer columns.
    // All other ranges sort directly in their original representation.
    if data.len()>=16384 && data.iter().all(|&n| (n as u64)<=u32::MAX as u64){
        let mut keys:Vec<u32>=data.iter().map(|&n|n as u32).collect();
        keys.sort_unstable();
        for (value,key) in data.iter_mut().zip(keys){*value=i64::from(key)}
    }else{data.sort_unstable()}
    data
}

#[inline] fn idx(n:i64)->usize {usize::try_from(n).unwrap_or_else(|_|trap("E_BOUNDS"))}
#[inline] fn byte(n:i64)->u8 {u8::try_from(n).unwrap_or_else(|_|trap("E_BYTE"))}
fn size(n:i64)->usize {if !(0..=10_000_000).contains(&n){trap("E_SIZE")}n as usize}
#[derive(Debug,Clone,PartialEq)]
struct Buf(Vec<u8>);
impl Buf{fn len(&self)->usize{self.0.len()}}
impl Json for Buf{fn json(&self)->String{
    format!("[{}]",self.0.iter().map(u8::to_string).collect::<Vec<_>>().join(","))
}}
fn hex<'a>(xs:&[u8])->S<'a>{
    const CHARS:&[u8]=b"0123456789abcdef";
    let mut out=Vec::with_capacity(xs.len()*2);
    for &x in xs{out.push(CHARS[(x>>4) as usize]);out.push(CHARS[(x&15) as usize]);}
    Cow::Owned(out)
}


// ASCII field boundaries never bisect a UTF-16 unit in our internal encoding.
#[inline(always)] fn ascii_separator(b:u8)->bool {b==32 || b.wrapping_sub(9)<5}
fn visit_words<'a>(s:&S<'a>,mut visit:impl FnMut(S<'a>)){
    let mut start=0;
    for (i,&b) in s.iter().enumerate(){
        if ascii_separator(b){
            if i>start{visit(sub(s,start..i))}
            start=i+1;
        }
    }
    if start<s.len(){visit(sub(s,start..s.len()))}
}
fn words<'a>(s:&S<'a>)->Vec<S<'a>>{
    let mut out=Vec::new();
    visit_words(s,|word|out.push(word));
    out
}
fn word_counts<'a>(s:&S<'a>)->D<'a,i64>{
    let mut out=D::new();
    out.data.reserve((s.len()/32).min(4096));
    visit_words(s,|word|{
        let slot=out.data.entry(word).or_insert_with(||{
            let i=out.next;
            out.next+=1;
            (i,0)
        });
        slot.1+=1;
    });
    out
}
// Short decimal fields fit i64 by construction. Unroll the common
// path with one length test. No unchecked reads, including the sign
// and terminating delimiter. Rare wide fields use the checked path.
#[inline(always)]
fn short_decimal(s:&[u8])->Option<(i64,usize)>{
    let neg=s[0]==b'-';
    let offset=(neg || s[0]==b'+') as usize;
    let bytes=s.get(offset..offset+9)?;
    let first=bytes[0].wrapping_sub(b'0');
    if first>9{return None}
    let mut n=i64::from(first);
    macro_rules! digit {
        ($i:literal) => {{
            let c=bytes[$i];
            let d=c.wrapping_sub(b'0');
            if d>9{
                if !ascii_separator(c){trap("Expected decimal integer")}
                return Some((if neg{-n}else{n},offset+$i+1))
            }
            n=n*10+i64::from(d);
        }}
    }
    digit!(1);digit!(2);digit!(3);digit!(4);
    digit!(5);digit!(6);digit!(7);
    if !ascii_separator(bytes[8]){return None}
    Some((if neg{-n}else{n},offset+9))
}
fn integers(mut s:&[u8])->Vec<i64>{
    let mut out=Vec::with_capacity((s.len()/4).min(1<<20));
    while let Some((&b,tail))=s.split_first(){
        if let Some((n,used))=short_decimal(s){
            out.push(n);
            s=&s[used..];
            continue
        }
        if ascii_separator(b){s=tail;continue}
        if b==b'-'||b==b'+'{s=tail}
        let mut n=0i64;
        let before=s.len();
        while let Some((&c,rest))=s.split_first(){
            let d=c.wrapping_sub(b'0');
            if d>9{if !ascii_separator(c){trap("Expected decimal integer")}break}
            n=n*10+i64::from(d);
            if n>LIMIT{trap("E_INT_RANGE")}
            s=rest;
        }
        if before==s.len(){trap("Expected decimal integer")}
        out.push(if b==b'-'{-n}else{n});
    }
    out
}
// Reuse a fresh numeric column after parsing all fields. Preserve error
// ordering by completing the parse before starting arithmetic.
fn scan_owned(mut xs:Vec<i64>,differences:bool)->Vec<i64>{
    if differences {
        for i in 1..xs.len(){xs[i-1]=checked(xs[i]-xs[i-1])}
        xs.pop();
    }else{
        let mut acc=0;
        for x in &mut xs{acc=checked(acc+*x);*x=acc}
    }
    xs
}
fn pack<'a>(xs:&[i64])->S<'a>{
    let mut out=Vec::with_capacity(xs.len()*4);
    for (i,x) in xs.iter().enumerate(){
        if i>0{out.push(b' ')}
        write!(out,"{}",x).unwrap();
    }
    Cow::Owned(out)
}
fn prefix(xs:&[i64])->Vec<i64>{
    let mut n=0;
    xs.iter().map(|x|{n=checked(n+x);n}).collect()
}
fn runs(xs:&[i64])->Vec<i64>{
    xs.chunk_by(|x,y|x==y).map(|row|row.len() as i64).collect()
}
fn extreme(xs:&[i64],largest:bool)->i64{
    let Some(&first)=xs.first() else{return -1};
    let (mut best,mut pos)=(first,0);
    for (i,&x) in xs.iter().enumerate().skip(1){
        if if largest{x>best}else{x<best}{best=x;pos=i}
    }
    pos as i64
}
// Restrict the histogram to dense domains and at most 2 MiB of counters.
// The difference of two safe integers fits i64, even across zero.
fn dense_counts(xs:&[i64])->Option<(i64,Vec<usize>)>{
    if xs.len()<4096{return None}
    let lo=*xs.iter().min()?;
    let hi=*xs.iter().max()?;
    let width=hi-lo+1;
    if width>xs.len().min(262144) as i64{return None}
    let mut counts=vec![0;width as usize];
    for &x in xs{counts[(x-lo) as usize]+=1}
    Some((lo,counts))
}
fn nth(mut xs:Vec<i64>,k:i64)->i64{
    let i=idx(k);
    if i>=xs.len(){trap("E_BOUNDS")}
    if let Some((lo,counts))=dense_counts(&xs){
        let mut total=0;
        for (offset,count) in counts.into_iter().enumerate(){
            total+=count;
            if total>i{return lo+offset as i64}
        }
    }
    *xs.select_nth_unstable(i).1
}
#[inline(always)] fn fold_rem<const K:u32>(x:i64)->i64{
    let m=(1i64<<K)-1;
    if x<0{return x%m}
    let v=(x&m)+(x>>K);
    if v>=m{v-m}else{v}
}
