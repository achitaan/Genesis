pub fn solve(input: &str) -> String {
    let (n, seed) = input.split_once(' ').unwrap();
    let mut x = seed.parse::<i64>().unwrap();
    let mut previous = (0i64, 0i32);
    let mut best = previous;
    for _ in 0..n.parse::<usize>().unwrap() {
        x = (x * 16807) % 2147483647;
        let take = (previous.0 + x % 31, previous.1 + 1);
        previous = best;
        best = best.max(take);
    }
    format!("{} {}", best.0, best.1)
}
