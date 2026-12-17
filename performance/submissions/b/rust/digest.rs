pub fn solve(input: &str) -> String {
    let (count, seed) = input.split_once(' ').unwrap();
    let n = count.parse::<usize>().unwrap();
    let mut x = seed.parse::<u32>().unwrap();
    for _ in 0..n {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
    }
    x.to_string()
}
