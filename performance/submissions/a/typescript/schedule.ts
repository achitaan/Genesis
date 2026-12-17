export function solve(input: string): string {
    const [n, seed] = input.split(" ").map(Number);
    let x = seed;
    let previousTotal = 0;
    let previousCount = 0;
    let total = 0;
    let count = 0;
    for (let i = 0; i < n; i++) {
        x = (x * 16807) % 2147483647;
        const takeTotal = previousTotal + x % 31;
        const takeCount = previousCount + 1;
        previousTotal = total;
        previousCount = count;
        if (takeTotal > total || (takeTotal === total && takeCount > count)) {
            total = takeTotal;
            count = takeCount;
        }
    }
    return `${total} ${count}`;
}
