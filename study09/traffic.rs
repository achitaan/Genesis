// Independent baseline for the default-budget log report on printable ASCII fixtures.
use std::{collections::BTreeMap, env, fs};
#[derive(Default)]
struct Stats {
    ms: Vec<u64>,
    client: usize,
    server: usize,
}

fn parse(line: &str) -> Option<(&str, u32, u64)> {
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
    let log = fs::read_to_string(env::args().nth(1).unwrap()).unwrap();
    let mut routes = BTreeMap::<&str, Stats>::new();
    let mut rejected = Vec::new();
    let (mut requests, mut errors, mut breached) = (0, 0, 0);
    for (i, line) in log.lines().enumerate() {
        if line.trim().is_empty() { continue; }
        if let Some((key, code, delay)) = parse(line) {
            let row = routes.entry(key).or_default();
            row.ms.push(delay);
            row.client += usize::from((400..500).contains(&code));
            row.server += usize::from(code >= 500);
            errors += usize::from(code >= 500);
            requests += 1;
        } else {
            rejected.push(i + 1);
        }
    }
    let mut groups = [vec![],vec![],vec![]];
    for (route, mut row) in routes {
        row.ms.sort_unstable();
        let n = row.ms.len();
        let avg = row.ms.iter().sum::<u64>() / n as u64;
        let p95 = row.ms[(95*n-1)/100];
        let mut flags = vec![];
        if p95 > 250 { flags.push("p95Ms"); }
        if row.server*10000 > n*100 { flags.push("serverErrorBps"); }
        breached += usize::from(!flags.is_empty());
        groups[2-flags.len()].push(format!(
            r#"{{"route":{route:?},"requests":{n},"clientErrors":{},"serverErrors":{},"meanMs":{avg},"p95Ms":{p95},"maxMs":{},"breaches":{flags:?}}}"#,
            row.client,row.server,row.ms[n-1]));
    }
    println!(r#"{{"budget":{{"p95Ms":250,"serverErrorBps":100}},"requests":{requests},"serverErrors":{errors},"breachedRoutes":{breached},"rejectedLines":{rejected:?},"routes":[{}]}}"#,
        groups.concat().join(","));
}
