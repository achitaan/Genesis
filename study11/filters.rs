#[cfg(invoices)]
#[derive(Default)]
struct Ledger {accepted:u64,rejected:u64,units:u64,revenue:u64}
#[cfg(invoices)]
impl Ledger {
    #[inline]
    fn accept(&mut self,line:&[u8]){
        fn number(s:&[u8])->Option<u64>{
            let mut x=0;
            let s=s.trim_ascii();
            if s.is_empty(){return None}
            for &c in s {
                let d=c.wrapping_sub(b'0');
                if d>9 {return None}
                x=x*10+d as u64;
                if x>9999{return None}
            }
            Some(x)
        }
        let line=line.trim_ascii();
        if line.is_empty(){return}
        let mut fields=line.split(|&b|b==b',');
        let account=fields.next().unwrap().trim_ascii();
        let q=fields.next().and_then(number);
        let p=fields.next().and_then(number);
        if let (Some(q),Some(p),None)=(q,p,fields.next()){
            if q>0 && !account.is_empty(){
                self.accepted+=1;
                self.units+=q;
                self.revenue+=q*p;
                return
            }
        }
        self.rejected+=1;
    }
    fn output(&self)->String{
        format!("{} {} {} {}",self.accepted,self.rejected,self.units,self.revenue)
    }
}
#[cfg(warehouse)]
pub fn solve(data:&str)->String{
    let mut ledger=Ledger::default();
    for line in data.as_bytes().split(|&b|b==b'\n'){ledger.accept(line);}
    ledger.output()
}
#[cfg(all(invoices,not(warehouse)))]
fn main(){
    use std::io::{self,BufRead};
    let mut stdin=io::stdin().lock();
    let mut line=Vec::with_capacity(128);
    let mut ledger=Ledger::default();
    while stdin.read_until(b'\n',&mut line).unwrap()!=0 {
        ledger.accept(&line);
        line.clear();
    }
    print!("{}",ledger.output());
}
#[cfg(load)]
fn main(){
    use std::io::{self,Read};
    let mut stdin=io::stdin().lock();
    let mut buf=[0u8;16384];
    let (mut queue,mut peak,mut high)=(0i64,0,0);
    let (mut x,mut sign,mut has)=(0i64,1i64,false);
    loop{
        let n=stdin.read(&mut buf).unwrap();
        if n==0{break}
        for &c in &buf[..n]{
            if c.is_ascii_digit(){x=x*10+(c-b'0') as i64;has=true;}
            else if c==b'-'{sign= -1}
            else if has {
                queue=(queue+sign*x-20).max(0);
                peak=peak.max(queue);high+=i64::from(queue>1000);
                x=0;sign=1;has=false;
            }
        }
    }
    if has {queue=(queue+sign*x-20).max(0);peak=peak.max(queue);high+=i64::from(queue>1000);}
    print!("{queue} {peak} {high}");
}
