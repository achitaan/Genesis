pub fn solve(s: &str) -> String {
    let mut counts = vec![0usize; 20001];
    for x in s.split_ascii_whitespace() {
        counts[(x.parse::<i32>().unwrap() + 10000) as usize] += 1;
    }
    let mut out = String::with_capacity(s.len());
    for (i, n) in counts.into_iter().enumerate() {
        if n == 0 { continue; }
        let value = (i as i32 - 10000).to_string();
        for _ in 0..n {
            out.push_str(&value);
            out.push(' ');
        }
    }
    out.pop();
    out
}
