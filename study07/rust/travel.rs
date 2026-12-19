pub fn solve(s: &str) -> String {
    use std::fmt::Write;
    let mut values = s.split_ascii_whitespace().map(|x| x.parse::<i32>().unwrap());
    let mut prev = values.next().unwrap();
    let mut out = String::with_capacity(s.len());
    for x in values {
        write!(out, "{} ", x - prev).unwrap();
        prev = x;
    }
    out.pop();
    out
}
