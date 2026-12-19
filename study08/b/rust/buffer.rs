pub fn solve(s: &str) -> String {
    let (mut stock, mut waste, mut unmet) = (200i64, 0i64, 0i64);
    for word in s.split(' ') {
        stock += word.parse::<i64>().unwrap();
        waste += (stock - 1000).max(0);
        unmet += (-stock).max(0);
        stock = stock.clamp(0, 1000);
    }
    format!("{stock} {waste} {unmet}")
}
