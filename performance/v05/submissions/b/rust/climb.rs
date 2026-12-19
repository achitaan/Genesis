pub fn solve(s: &str) -> String {
    let mut heights = s.split(' ').map(|v| v.parse::<i64>().unwrap());
    let mut previous = heights.next().unwrap();
    let (mut gain, mut largest, mut first) = (0i64, i64::MIN, 0);
    for (i, height) in heights.enumerate() {
        let change = height - previous;
        gain += change.max(0);
        if change > largest {
            largest = change;
            first = i;
        }
        previous = height;
    }
    format!("{gain} {largest} {first}")
}
