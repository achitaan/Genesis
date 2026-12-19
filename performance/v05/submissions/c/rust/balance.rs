pub fn solve(s: &str) -> String {
    let (mut balance, mut minimum, mut index) = (0i64, i64::MAX, 0);
    for (i, field) in s.split(' ').enumerate() {
        balance += field.parse::<i64>().unwrap();
        if balance < minimum {
            minimum = balance;
            index = i;
        }
    }
    format!("{balance} {minimum} {index}")
}
