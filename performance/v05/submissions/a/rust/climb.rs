pub fn solve(s: &str) -> String {
    let mut heights = s.split(' ').map(|v| v.parse::<i32>().unwrap());
    let mut prev = heights.next().unwrap();
    let (mut gain, mut best, mut index) = (0i64, i32::MIN, 0);
    for (i, height) in heights.enumerate() {
        let delta = height - prev;
        gain += delta.max(0) as i64;
        if delta > best {
            best = delta;
            index = i;
        }
        prev = height;
    }
    format!("{gain} {best} {index}")
}
