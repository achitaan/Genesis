pub fn solve(s: &str) -> String {
    let (mut run, mut count, mut longest, mut total) = (0, 0, 0, 0);
    for word in s.split(' ') {
        if word.parse::<i32>().unwrap() > 250 {
            run += 1;
            total += 1;
            if run == 3 { count += 1; }
            longest = longest.max(run);
        } else {
            run = 0;
        }
    }
    format!("{count} {longest} {total}")
}
