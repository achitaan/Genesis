pub fn solve(s: &str) -> String {
    let mut counts = std::collections::HashMap::with_capacity((s.len() / 8).min(120000));
    let (mut best, mut frequency) = ("", 0);
    for word in s.split(' ') {
        let count = counts.entry(word).or_insert(0u32);
        *count += 1;
        if *count > frequency || (*count == frequency && word < best) {
            best = word;
            frequency = *count;
        }
    }
    format!("{best} {frequency}")
}
