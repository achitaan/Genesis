pub fn solve(s: &str) -> String {
    let (steps, seed) = s.split_once(' ').unwrap();
    let mut x = seed.parse::<u64>().unwrap();
    let (mut level, mut empty) = (0i32, 0u32);
    for _ in 0..steps.parse::<u32>().unwrap() {
        x = x * 48271 % 2147483647;
        level = (level + (x % 101) as i32 - 50).clamp(0, 500);
        empty += (level == 0) as u32;
    }
    format!("{level} {empty}")
}
