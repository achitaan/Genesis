pub fn solve(input: &str) -> String {
    let (count, seed) = input.split_once(' ').unwrap();
    let n = count.parse::<usize>().unwrap();
    let mut x = seed.parse::<i64>().unwrap();
    let mut previous = (0i64, 0usize);
    let mut best = previous;
    for _ in 0..n {
        x = (x * 16807) % 2147483647;
        let take = (previous.0 + x % 31, previous.1 + 1);
        previous = best;
        best = best.max(take);
    }
    format!("{} {}", best.0, best.1)
}
