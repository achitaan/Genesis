pub fn solve(input: &str) -> String {
    let mut values = input.split(' ').map(|s| s.parse::<i32>().unwrap());
    let threshold = values.next().unwrap();
    let mut start = -1;
    let mut best = 0;
    let mut run = 0;
    let mut sum = 0;
    for (i, value) in values.enumerate() {
        if value > threshold {
            sum += value - threshold;
            run += 1;
            if run > best {
                best = run;
                start = i as i32 + 1 - run;
            }
        } else {
            run = 0;
        }
    }
    format!("{start} {best} {sum}")
}
