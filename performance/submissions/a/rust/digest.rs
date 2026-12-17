pub fn solve(input: &str) -> String {
    let (n, seed) = input.split_once(' ').unwrap();
    let mut x = seed.parse::<u32>().unwrap();
    for _ in 0..n.parse::<usize>().unwrap() {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
    }
    x.to_string()
}
