pub fn solve(input: &str) -> String {
    let mut numbers = input.split_ascii_whitespace().map(|s| s.parse::<i64>().unwrap());
    let threshold = numbers.next().unwrap();
    let mut start = -1i64;
    let mut longest = 0usize;
    let mut run = 0usize;
    let mut excess = 0i64;
    for (i, value) in numbers.enumerate() {
        if value > threshold {
            excess += value - threshold;
            run += 1;
            if run > longest {
                longest = run;
                start = (i + 1 - run) as i64;
            }
        } else {
            run = 0;
        }
    }
    format!("{start} {longest} {excess}")
}
