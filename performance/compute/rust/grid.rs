pub fn solve(input: &str) -> String {
    let mut args = input.split(' ').map(|s| s.parse::<u32>().unwrap());
    let width = args.next().unwrap() as usize;
    let height = args.next().unwrap();
    let seed = args.next().unwrap();
    let mut dp = vec![u32::MAX; width];
    dp[0] = 0;
    for r in 0..height {
        let mut left = u32::MAX;
        let mut value = r * 1237 + seed;
        let step = 3571 + r;
        for above in &mut dp {
            left = left.min(*above) + 1 + value % 1021;
            *above = left;
            value += step;
        }
    }
    dp[width - 1].to_string()
}
