pub fn solve(s: &str) -> String {
    let mut sum = 0i64;
    let mut count = 0usize;
    for x in s.split_ascii_whitespace() {
        sum += x.parse::<i64>().unwrap();
        count += 1;
    }
    format!("{sum} {count}")
}
