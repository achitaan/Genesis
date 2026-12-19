pub fn solve(s: &str) -> String {
    let (mut stock, mut discarded, mut unmet) = (200i64, 0i64, 0i64);
    for value in s.split(' ') {
        let next = stock + value.parse::<i64>().unwrap();
        stock = next.clamp(0, 1000);
        discarded += (next - stock).max(0);
        unmet += (stock - next).max(0);
    }
    format!("{stock} {discarded} {unmet}")
}
