export function solve(input: string): string {
    const [n, seed] = input.split(" ").map(Number);
    let x = seed;
    let olderTotal = 0;
    let olderCount = 0;
    let total = 0;
    let count = 0;
    for (let i = 0; i < n; i++) {
        x = (x * 16807) % 2147483647;
        const takeTotal = olderTotal + (x % 31);
        const takeCount = olderCount + 1;
        olderTotal = total;
        olderCount = count;
        if (takeTotal > total || (takeTotal === total && takeCount > count)) {
            total = takeTotal;
            count = takeCount;
        }
    }
    return total + " " + count;
}
