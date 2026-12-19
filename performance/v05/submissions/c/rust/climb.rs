pub fn solve(s: &str) -> String {
    let mut heights = s.split(' ').map(|v| v.parse::<i32>().unwrap());
    let mut previous = heights.next().unwrap();
    let (mut ascent, mut largest, mut index) = (0i64, i32::MIN, 0);
    for (i, height) in heights.enumerate() {
        let delta = height - previous;
        previous = height;
        ascent += delta.max(0) as i64;
        if delta > largest {
            largest = delta;
            index = i;
        }
    }
    format!("{ascent} {largest} {index}")
}
