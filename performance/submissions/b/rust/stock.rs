pub fn solve(input: &str) -> String {
    use std::collections::HashMap;
    use std::fmt::Write;

    let mut balances = HashMap::new();
    let mut rejections = 0usize;
    for line in input.lines() {
        let (key, quantity) = line.split_once(' ').unwrap();
        let change = quantity.parse::<i64>().unwrap();
        let balance = balances.entry(key).or_insert(0i64);
        if *balance + change < 0 {
            rejections += 1;
        } else {
            *balance += change;
        }
    }
    let mut entries: Vec<_> = balances.into_iter().collect();
    entries.sort_unstable_by_key(|&(key, _)| key);
    let mut output = rejections.to_string();
    for (key, value) in entries {
        write!(&mut output, " {key}={value}").unwrap();
    }
    output
}
