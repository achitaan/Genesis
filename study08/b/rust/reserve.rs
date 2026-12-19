pub fn solve(s: &str) -> String {
    let (mut balance, mut high, mut draw, mut day) = (0i64, 0i64, 0i64, 0usize);
    for (i, word) in s.split(' ').enumerate() {
        balance += word.parse::<i64>().unwrap();
        high = high.max(balance);
        if high - balance > draw {
            draw = high - balance;
            day = i + 1;
        }
    }
    format!("{balance} {draw} {day}")
}
