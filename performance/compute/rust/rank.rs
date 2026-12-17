pub fn solve(input: &str) -> String {
    let (n, seed) = input.split_once(' ').unwrap();
    let n: usize = n.parse().unwrap();
    let mut x: u64 = seed.parse().unwrap();
    let mut numbers = Vec::with_capacity(n);
    for _ in 0..n {
        x = (x * 48271) % 2147483647;
        numbers.push(x as u32);
    }
    numbers.sort_unstable();
    let mut sum = 0u64;
    for (i, &value) in numbers.iter().enumerate() {
        sum = (sum + (i as u64 + 1) * value as u64) % 1000000007;
    }
    sum.to_string()
}
