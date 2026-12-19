pub fn solve(s: &str) -> String {
    use std::fmt::Write;
    let mut out = String::with_capacity(s.len() * 2);
    let mut sum = 0i64;
    for x in s.split_ascii_whitespace() {
        sum += x.parse::<i64>().unwrap();
        write!(out, "{sum} ").unwrap();
    }
    out.pop();
    out
}
