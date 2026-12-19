pub fn solve(s: &str) -> String {
    let mut counts = [0u32; 40001];
    let mut n = 0u32;
    for field in s.split(' ') {
        counts[(field.parse::<i32>().unwrap() + 20000) as usize] += 1;
        n += 1;
    }
    let ranks = [0, n / 2, 95 * (n - 1) / 100, n - 1];
    let mut values = [0; 4];
    let mut seen = 0;
    let mut k = 0;
    for (i, &count) in counts.iter().enumerate() {
        seen += count;
        while k < 4 && seen > ranks[k] {
            values[k] = i as i32 - 20000;
            k += 1;
        }
        if k == 4 {
            break;
        }
    }
    let [a, b, c, d] = values;
    format!("{a} {b} {c} {d}")
}
