// Independent baseline for the default-budget log report on printable ASCII fixtures.
use std::{collections::HashMap, env, fs, io::BufRead};
#[derive(Default)]
struct Stats {
    ms: Vec<u32>,
    client: usize,
    server: usize,
}

fn parse(line: &str) -> Option<(&str, u32, u32)> {
    let mut fields = line.split('\t');
    let route = fields.next()?.trim();
    let code = fields.next()?;
    let ms = fields.next()?;
    if route.is_empty() || fields.next().is_some() || code.len() != 3
        || !code.bytes().chain(ms.bytes()).all(|b| b.is_ascii_digit()) {
        return None;
    }
    let code = code.parse().ok()?;
    let ms = ms.parse().ok()?;
    ((100..600).contains(&code) && ms <= 86400000).then_some((route, code, ms))
}

fn main() {
    let mut log=std::io::BufReader::with_capacity(32768,fs::File::open(env::args().nth(1).unwrap()).unwrap());
    let mut routes = HashMap::<String, Stats>::new();
    let mut rejected = Vec::new();
    let (mut requests, mut errors, mut breached) = (0, 0, 0);
    let mut line=String::new();
    let mut i=0;
    loop{
        line.clear();
        if log.read_line(&mut line).unwrap()==0{break;}
        let line=line.trim_end_matches(['\r','\n']);
        i+=1;
        if line.trim().is_empty() { continue; }
        if let Some((key, code, delay)) = parse(line) {
            let row=if let Some(r)=routes.get_mut(key){r}else{routes.entry(key.to_owned()).or_default()};
            row.ms.push(delay);
            row.client += usize::from((400..500).contains(&code));
            row.server += usize::from(code >= 500);
            errors += usize::from(code >= 500);
            requests += 1;
        } else {
            rejected.push(i);
        }
    }
    let mut groups = [vec![],vec![],vec![]];
    let mut routes:Vec<_>=routes.into_iter().collect();
    routes.sort_unstable_by(|a,b|a.0.cmp(&b.0));
    for (route, mut row) in routes {
        let n = row.ms.len();
        let avg = row.ms.iter().map(|&x|x as u64).sum::<u64>() / n as u64;
        let peak=*row.ms.iter().max().unwrap();
        let p95 = *row.ms.select_nth_unstable((95*n-1)/100).1;
        let mut flags = vec![];
        if p95 > 250 { flags.push("p95Ms"); }
        if row.server*10000 > n*100 { flags.push("serverErrorBps"); }
        breached += usize::from(!flags.is_empty());
        groups[2-flags.len()].push(format!(
            r#"{{"route":{route:?},"requests":{n},"clientErrors":{},"serverErrors":{},"meanMs":{avg},"p95Ms":{p95},"maxMs":{},"breaches":{flags:?}}}"#,
            row.client,row.server,peak));
    }
    println!(r#"{{"budget":{{"p95Ms":250,"serverErrorBps":100}},"requests":{requests},"serverErrors":{errors},"breachedRoutes":{breached},"rejectedLines":{rejected:?},"routes":[{}]}}"#,
        groups.concat().join(","));
}
