pub fn solve(s: &str) -> String {
    let mut counts = std::collections::HashMap::new();
    let (mut best, mut frequency) = ("", 0usize);
    for word in s.split(' ') {
        let count = counts.entry(word).or_insert(0usize);
        *count += 1;
        if *count > frequency || (*count == frequency && word < best) {
            best = word;
            frequency = *count;
        }
    }
    format!("{best} {frequency}")
}
