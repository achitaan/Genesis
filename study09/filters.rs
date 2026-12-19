// Standard-library streaming reductions. Compile separately with --cfg invoices.
#[cfg(invoices)]
pub fn solve(data: &str) -> String {
    fn number(token: &str) -> Option<u64> {
        let s = token.trim();
        if !s.bytes().all(|b| b.is_ascii_digit()) { return None; }
        s.parse().ok().filter(|&n| n <= 9999)
    }
    let (mut accepted,mut rejected,mut count,mut total) = (0,0,0u64,0u64);
    for line in data.split('\n') {
        if line.trim().is_empty() { continue; }
        let mut fields = line.split(',');
        let name = fields.next().unwrap().trim();
        let q = fields.next().and_then(number);
        let price = fields.next().and_then(number);
        if let (Some(q),Some(p),None) = (q,price,fields.next()) {
            if !name.is_empty() && q > 0 {
                accepted += 1;
                count += q;
                total += q * p;
                continue;
            }
        }
        rejected += 1;
    }
    format!("{accepted} {rejected} {count} {total}")
}
#[cfg(not(invoices))]
pub fn solve(data: &str) -> String {
    let (mut queue, mut peak, mut high) = (0i64,0,0);
    for word in data.split(' ') {
        queue = (queue + word.parse::<i64>().unwrap() - 20).max(0);
        peak = peak.max(queue);
        high += i64::from(queue > 1000);
    }
    format!("{queue} {peak} {high}")
}
#[cfg(not(warehouse))]
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    print!("{}",solve(&text));
}
