pub fn solve(s: &str) -> String {
    let mut counts = std::collections::HashMap::new();
    let (mut best, mut freq) = ("", 0u32);
    for word in s.split(' ') {
        let count = counts.entry(word).or_insert(0u32);
        *count += 1;
        if *count > freq || (*count == freq && word < best) {
            best = word;
            freq = *count;
        }
    }
    format!("{best} {freq}")
}
