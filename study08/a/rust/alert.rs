pub fn solve(s: &str) -> String {
    let (mut runs, mut longest, mut total, mut streak) = (0, 0, 0, 0);
    for value in s.split(' ') {
        if value.parse::<i32>().unwrap() > 250 {
            total += 1;
            streak += 1;
            longest = longest.max(streak);
            if streak == 3 {
                runs += 1;
            }
        } else {
            streak = 0;
        }
    }
    format!("{runs} {longest} {total}")
}
