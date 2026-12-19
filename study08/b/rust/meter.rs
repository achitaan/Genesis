pub fn solve(s: &str) -> String {
    let (mut cents, mut fees, mut peak, mut above) = (0i64, 0, 0i64, false);
    for word in s.split(' ') {
        let x = word.parse::<i64>().unwrap().clamp(0, 10000);
        peak = peak.max(x);
        cents += 2 * x.min(100) + 3 * (x - 100).clamp(0, 400) + 5 * (x - 500).max(0);
        if x > 500 && !above {
            fees += 1;
            cents += 17;
        }
        above = x > 500;
    }
    format!("{cents} {fees} {peak}")
}
