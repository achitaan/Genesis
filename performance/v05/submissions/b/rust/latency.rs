pub fn solve(s: &str) -> String {
    let mut counts = vec![0usize; 40001];
    let mut n = 0usize;
    for field in s.split(' ') {
        counts[(field.parse::<i32>().unwrap() + 20000) as usize] += 1;
        n += 1;
    }
    let ranks = [0, n / 2, 95 * (n - 1) / 100, n - 1];
    let mut values = [0; 4];
    let (mut total, mut next) = (0, 0);
    for (i, count) in counts.into_iter().enumerate() {
        total += count;
        while next < 4 && ranks[next] < total {
            values[next] = i as i32 - 20000;
            next += 1;
        }
        if next == 4 {
            break;
        }
    }
    let [a, b, c, d] = values;
    format!("{a} {b} {c} {d}")
}
