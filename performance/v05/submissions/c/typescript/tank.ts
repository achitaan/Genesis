export function solve(s: string): string {
    let [n, x] = s.split(" ").map(Number);
    let level = 0, empty = 0;
    for (let i = 0; i < n; i++) {
        x = (x * 48271) % 2147483647;
        level = Math.min(500, Math.max(0, level + x % 101 - 50));
        if (level === 0) empty++;
    }
    return level + " " + empty;
}
