pub fn solve(s: &str) -> String {
    let (mut balance, mut low, mut first) = (0i64, i64::MAX, 0);
    for (i, field) in s.split(' ').enumerate() {
        balance += field.parse::<i64>().unwrap();
        if balance < low {
            low = balance;
            first = i;
        }
    }
    format!("{balance} {low} {first}")
}
