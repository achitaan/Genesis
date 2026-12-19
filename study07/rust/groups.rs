pub fn solve(s: &str) -> String {
    use std::fmt::Write;
    let mut values = s.split_ascii_whitespace().map(|x| x.parse::<i32>().unwrap());
    let mut prev = values.next().unwrap();
    let mut len = 1usize;
    let mut out = String::with_capacity(s.len());
    for x in values {
        if x == prev {
            len += 1;
        } else {
            write!(out, "{len} ").unwrap();
            prev = x;
            len = 1;
        }
    }
    write!(out, "{len}").unwrap();
    out
}
