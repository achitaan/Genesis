// One synchronous exchange buffer per instance. The JS caller receives an
// offset only after allocation, and refreshes its memory view after each call.
// There are no pointer dereferences or imported host functions in the module.
use std::cell::RefCell;
thread_local! {
    static PORT:RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};
    static FAILURE:RefCell<String>=const{RefCell::new(String::new())};
}
#[no_mangle] pub extern "C" fn prepare(n:usize)->usize {
    PORT.with(|it|{
        let mut v=it.borrow_mut();v.resize(n,0);v.as_mut_ptr() as usize
    })
}
#[no_mangle] pub extern "C" fn output_len()->usize{PORT.with(|p|p.borrow().len())}
#[no_mangle] pub extern "C" fn begin() {
    std::panic::set_hook(Box::new(|info|{
        FAILURE.with(|it|*it.borrow_mut()=format!("{}",info));
    }));
}
#[no_mangle] pub extern "C" fn error_ptr()->usize{FAILURE.with(|s|s.borrow().as_ptr() as usize)}
#[no_mangle] pub extern "C" fn error_len()->usize{FAILURE.with(|s|s.borrow().len())}

trait Wire:Sized{
    fn read_from(r:&mut &[u8])->Self;
    fn send(&self,w:&mut Vec<u8>);
}
fn next<'i>(r:&mut &'i [u8],n:usize)->&'i [u8]{
    let (head,tail)=r.split_at(n);*r=tail;head
}
fn read_n(r:&mut &[u8])->usize{u32::from_le_bytes(next(r,4).try_into().unwrap()) as usize}
fn write_n(n:usize,w:&mut Vec<u8>){w.extend_from_slice(&(n as u32).to_le_bytes());}
impl Wire for (){
    fn read_from(_:&mut &[u8])->Self{} fn send(&self,_:&mut Vec<u8>){}
}
impl Wire for bool{
    fn read_from(r:&mut &[u8])->Self{next(r,1)[0]!=0}
    fn send(&self,w:&mut Vec<u8>){w.push(*self as u8)}
}
impl Wire for f64{
    fn read_from(r:&mut &[u8])->Self{f64::from_le_bytes(next(r,8).try_into().unwrap())}
    fn send(&self,w:&mut Vec<u8>){w.extend_from_slice(&self.to_le_bytes())}
}
impl Wire for i64{
    fn read_from(r:&mut &[u8])->Self{as_int(f64::read_from(r))}
    fn send(&self,w:&mut Vec<u8>){(*self as f64).send(w)}
}
impl Wire for Buf{
    fn read_from(r:&mut &[u8])->Self{let n=read_n(r);Buf(next(r,n).to_vec())}
    fn send(&self,w:&mut Vec<u8>){write_n(self.len(),w);w.extend_from_slice(&self.0)}
}
impl Wire for S<'_>{
    fn read_from(r:&mut &[u8])->Self{
        let n=read_n(r);
        let mut text=Vec::with_capacity(n);
        for pair in next(r,n.checked_mul(2).unwrap()).chunks_exact(2){
            unit(&mut text,u16::from_le_bytes([pair[0],pair[1]]));
        }
        Cow::Owned(text)
    }
    fn send(&self,w:&mut Vec<u8>){
        write_n(slen(self) as usize,w);
        for ch in units(self){w.extend_from_slice(&ch.to_le_bytes())}
    }
}
impl<T:Wire> Wire for Vec<T>{
    fn read_from(r:&mut &[u8])->Self{(0..read_n(r)).map(|_|T::read_from(r)).collect()}
    fn send(&self,w:&mut Vec<u8>){write_n(self.len(),w);for x in self{x.send(w)}}
}
impl<T:Wire> Wire for D<'_,T>{
    fn read_from(r:&mut &[u8])->Self{
        let mut dict=D::new();for _ in 0..read_n(r){dict.put(S::read_from(r),T::read_from(r))}dict
    }
    fn send(&self,w:&mut Vec<u8>){
        write_n(self.data.len(),w);
        for k in self.keys(){k.send(w);self.get(&k).unwrap().send(w)}
    }
}
impl<T:Wire> Wire for Option<T>{
    fn read_from(r:&mut &[u8])->Self{if read_n(r)==0{None}else{Some(T::read_from(r))}}
    fn send(&self,w:&mut Vec<u8>){if let Some(x)=self{write_n(1,w);x.send(w)}else{write_n(0,w)}}
}
impl<T:Wire,E:Wire> Wire for Result<T,E>{
    fn read_from(r:&mut &[u8])->Self{if read_n(r)==0{Ok(T::read_from(r))}else{Err(E::read_from(r))}}
    fn send(&self,w:&mut Vec<u8>){match self{
        Ok(x)=>{write_n(0,w);x.send(w)},Err(e)=>{write_n(1,w);e.send(w)}
    }}
}
fn exchange(f:impl FnOnce(&mut &[u8],&mut Vec<u8>))->usize{
    PORT.with(|it|{
        let mut p=it.borrow_mut();
        let mut output=Vec::new();let mut reader=p.as_slice();
        f(&mut reader,&mut output);
        assert!(reader.is_empty(),"E_PACKET");
        *p=output;
        p.as_ptr() as usize
    })
}
