export function solve(s: string): string {
    let [n, x] = s.split(" ").map(Number);
    let level = 0, empty = 0;
    for (let i = 0; i < n; i++) {
        x = (x * 48271) % 2147483647;
        level += x % 101 - 50;
        if (level <= 0) {
            level = 0;
            empty++;
        } else if (level > 500) {
            level = 500;
        }
    }
    return `${level} ${empty}`;
}
