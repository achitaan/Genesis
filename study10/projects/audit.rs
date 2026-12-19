// Independent streaming implementations. Only paths need UTF-8.
use std::{collections::HashMap,env,fs,io::{BufRead,BufReader}};
fn lines(path:&str,mut apply:impl FnMut(&[u8])){
    let mut input=BufReader::with_capacity(32768,fs::File::open(path).unwrap());
    let mut line=Vec::new();
    loop {
        line.clear();
        if input.read_until(b'\n',&mut line).unwrap()==0 {break}
        if line.last()==Some(&b'\n'){
            line.pop();
            if line.last()==Some(&b'\r'){line.pop();}
        }
        apply(&line);
    }
}
fn main(){
    let input=env::args().nth(1).unwrap();
    if cfg!(source){
        let(mut count,mut active,mut comments,mut imports,mut wide,mut notes,mut width)=(0u64,0u64,0u64,0u64,0u64,0u64,0);
        lines(&input,|path|{
            if path.is_empty(){return}
            count+=1;
            lines(std::str::from_utf8(path).unwrap(),|line|{
                let t=line.trim_ascii();
                if t.is_empty(){return}
                active+=1;
                comments+=t.starts_with(b"#") as u64;
                imports+=(t.starts_with(b"import ")||t.starts_with(b"from ")) as u64;
                wide+=(line.len()>100) as u64;
                notes+=(line.windows(4).any(|p|p==b"TODO")||line.windows(5).any(|p|p==b"FIXME")) as u64;
                width=width.max(line.len());
            });
        });
        println!("{count} {active} {comments} {imports} {wide} {notes} {width}");
    }else{
        let mut owners=HashMap::<String,[usize;3]>::new();
        lines(&input,|row|{
            let row=std::str::from_utf8(row).unwrap();
            if let Some((name,path))=row.split_once('\t'){
                if name.is_empty()||path.contains('\t'){return}
                if !owners.contains_key(name){owners.insert(name.into(),[0;3]);}
                let counts=owners.get_mut(name).unwrap();
                counts[0]+=path.starts_with("/etc/") as usize;
                counts[1]+=(path.starts_with("/usr/bin/")||path.starts_with("/usr/sbin/")) as usize;
                counts[2]+=path.contains(".so") as usize;
            }
        });
        let mut items:Vec<_>=owners.into_iter().collect();
        items.sort_unstable_by(|x,y|x.0.cmp(&y.0));
        let mut report=String::new();
        for (owner,[a,b,c]) in items {use std::fmt::Write;writeln!(report,"{owner}\t{a} {b} {c}").unwrap();}
        println!("{report}");
    }
}
