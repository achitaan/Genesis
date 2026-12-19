export function solve(s: string): string {
    const heights = s.split(" ");
    let previous = Number(heights[0]);
    let gain = 0, largest = -Infinity, first = 0;
    for (let i = 1; i < heights.length; i++) {
        const current = Number(heights[i]);
        const change = current - previous;
        if (change > 0) gain += change;
        if (change > largest) {
            largest = change;
            first = i - 1;
        }
        previous = current;
    }
    return [gain, largest, first].join(" ");
}
