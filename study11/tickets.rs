// Synchronous loopback comparison for tickets.gen. The fixture uses bounded
// ASCII, a healthy database, and Content-Length requests without pipelining.
use std::{env,ffi::{c_char,c_int,c_void,CStr,CString},io::{BufRead,BufReader,Read,Write},
          net::{TcpListener,TcpStream},ptr::null_mut};
#[cfg(warehouse)]
mod filters;
type P = *mut c_void;
#[link(name="libsqlite3.so.0",kind="dylib",modifiers="+verbatim")]
extern "C" {
    fn sqlite3_open_v2(path:*const c_char, db:*mut P, flags:c_int, vfs:*const c_char)->c_int;
    fn sqlite3_prepare_v2(db:P,sql:*const c_char,n:c_int,s:*mut P,tail:*mut *const c_char)->c_int;
    fn sqlite3_bind_text(s:P,i:c_int,text:*const c_char,n:c_int,drop:Option<unsafe extern "C" fn(P)>)->c_int;
    fn sqlite3_step(s:P)->c_int;
    fn sqlite3_column_text(s:P,i:c_int)->*const u8;
    fn sqlite3_reset(s:P)->c_int;
    fn sqlite3_clear_bindings(s:P)->c_int;

}
fn query(path:&CStr, title:Option<&str>) -> Vec<u8> {
    #[cfg(warehouse)]
    let sql=if title.is_some(){
        c"INSERT INTO imports(summary) VALUES(?) RETURNING json_quote(summary)"
    } else {
        c"SELECT json_group_array(json_object('id',id,'summary',summary)) FROM (SELECT id,summary FROM imports ORDER BY id)"
    };
    #[cfg(not(warehouse))]
    let sql=if title.is_some() {
        c"INSERT INTO tickets(title) VALUES(?) RETURNING json_quote(title)"
    } else {
        c"SELECT json_group_array(json_object('id',id,'title',title)) FROM (SELECT id,title FROM tickets ORDER BY id)"
    };
    // Bound title and path outlive the statement. Copy SQLite's transient
    // column before stepping to completion and releasing all bindings.
    unsafe {
        let mut db=null_mut();
        // One path per server process, sequential connection ownership.
        thread_local! {
            static DB:std::cell::Cell<P>=const { std::cell::Cell::new(null_mut()) };
            static PLANS:std::cell::Cell<[P;2]>=const { std::cell::Cell::new([null_mut();2]) };
        }
        if DB.get().is_null(){
            assert_eq!(sqlite3_open_v2(path.as_ptr(),&mut db,2|4|0x8000,std::ptr::null()),0);
            DB.set(db);
        }else{db=DB.get();}
        let slot=usize::from(title.is_some());
        let mut plans=PLANS.get();
        if plans[slot].is_null(){
            assert_eq!(sqlite3_prepare_v2(db,sql.as_ptr(),-1,&mut plans[slot],null_mut()),0);
            PLANS.set(plans);
        }
        let stmt=plans[slot];
        if let Some(t)=title {
            assert_eq!(sqlite3_bind_text(stmt,1,t.as_ptr().cast(),t.len() as i32,None),0);
        }
        assert_eq!(sqlite3_step(stmt),100);
        let p=sqlite3_column_text(stmt,0);
        assert!(!p.is_null());
        let result=CStr::from_ptr(p.cast()).to_bytes().to_vec();
        assert_eq!(sqlite3_step(stmt),101);
        assert_eq!(sqlite3_reset(stmt),0);
        assert_eq!(sqlite3_clear_bindings(stmt),0);

        result
    }
}
fn handle(socket:TcpStream,db:&CStr)->std::io::Result<()>{
    let mut stream=BufReader::new(socket);
    let mut request=String::new();
    if stream.read_line(&mut request)?==0 {return Ok(())}
    let mut line=String::new();
    let mut n=0;
    loop {
        line.clear();
        if stream.read_line(&mut line)?==0 || line=="\r\n" {break}
        if let Some((k,v))=line.split_once(':'){
            if k.eq_ignore_ascii_case("content-length"){n=v.trim().parse().unwrap_or(0)}
        }
    }
    if n>1000000{return Ok(())}
    let mut data=vec![0;n];
    stream.read_exact(&mut data)?;
    let text=std::str::from_utf8(&data).unwrap_or("");
    #[cfg(not(warehouse))]
    let title=text.trim();
    let mut req=request.split_ascii_whitespace();
    #[cfg(warehouse)]
    let (status,body)=match (req.next(),req.next()){
        (Some("GET"),Some("/imports"))=>(200,query(db,None)),
        (Some("POST"),Some("/imports"))=>(201,query(db,Some(&filters::solve(text)))),
        _=>(404,b"null".to_vec())
    };
    #[cfg(not(warehouse))]
    let (status,body)=match (req.next(),req.next()) {
        (Some("GET"),Some("/tickets"))=>(200,query(db,None)),
        (Some("POST"),Some("/tickets")) if !title.is_empty()&&title.len()<=100=>(201,query(db,Some(title))),
        (Some("POST"),Some("/tickets"))=>(422,b"null".to_vec()),
        _=>(404,b"null".to_vec())
    };
    let mut reply=format!("HTTP/1.1 {status} Response\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: {}\r\n\r\n",body.len()).into_bytes();
    reply.extend(body);
    stream.get_mut().write_all(&reply)
}
fn main(){
    let port=env::args().nth(1).unwrap().parse::<u16>().unwrap();
    let db=CString::new(env::args().nth(2).unwrap()).unwrap();
    for socket in TcpListener::bind(("127.0.0.1",port)).unwrap().incoming().flatten(){
        let _=handle(socket,&db);
    }
}
