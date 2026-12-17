export function solve(input: string): string {
    const [n, seed] = input.split(" ").map(Number);
    let x = seed;
    for (let i = 0; i < n; i++) {
        x ^= x << 13;
        x ^= x >>> 17;
        x ^= x << 5;
    }
    return String(x >>> 0);
}
