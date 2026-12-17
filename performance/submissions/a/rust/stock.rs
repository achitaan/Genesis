pub fn solve(input: &str) -> String {
    use std::collections::HashMap;
    use std::fmt::Write;

    let mut balances = HashMap::new();
    let mut rejected = 0;
    for line in input.split('\n') {
        let (key, change) = line.split_once(' ').unwrap();
        let balance = balances.entry(key).or_insert(0i32);
        let next = *balance + change.parse::<i32>().unwrap();
        if next < 0 {
            rejected += 1;
        } else {
            *balance = next;
        }
    }
    let mut entries: Vec<_> = balances.into_iter().collect();
    entries.sort_unstable();
    let mut output = rejected.to_string();
    for (key, balance) in entries {
        write!(output, " {key}={balance}").unwrap();
    }
    output
}
