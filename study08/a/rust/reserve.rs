pub fn solve(s: &str) -> String {
    let (mut balance, mut high, mut largest, mut day) = (0i64, 0i64, 0i64, 0usize);
    for (i, value) in s.split(' ').enumerate() {
        balance += value.parse::<i64>().unwrap();
        high = high.max(balance);
        let drawdown = high - balance;
        if drawdown > largest {
            largest = drawdown;
            day = i + 1;
        }
    }
    format!("{balance} {largest} {day}")
}
