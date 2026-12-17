pub fn solve(input: &str) -> String {
    let n: usize = input.parse().unwrap();
    let mut prime = vec![1u8; n + 1];
    let mut p = 2;
    while p * p <= n {
        if prime[p] != 0 {
            for k in (p * p..=n).step_by(p) {
                prime[k] = 0;
            }
        }
        p += 1;
    }
    let mut count = 0u64;
    let mut sum = 0u64;
    for (i, &flag) in prime.iter().enumerate().skip(2) {
        count += flag as u64;
        sum += i as u64 * flag as u64;
    }
    format!("{count} {sum}")
}
